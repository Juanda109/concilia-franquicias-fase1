import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from decimal import Decimal, InvalidOperation
import httpx
from .config import settings, ConfigurationError
from .policy import SYSTEM_PROMPT

class LLMUnavailable(RuntimeError): pass

DIRECT_DEV_BASE_URL = "https://genai-agentepqrs-work-llm-openai.openai.azure.com/openai/v1/"
DIRECT_DEV_MODELS = {"agentepqrs-llm-live-test-gpt56-terra", "agentepqrs-llm-live-test-gpt55"}


def llm_ready() -> bool:
    if settings.provider_mode == "mock_local":
        return settings.app_env == "local"
    if settings.provider_mode == "azure_direct_dev":
        return (settings.app_env == "local" and bool(settings.api_key) and settings.model in DIRECT_DEV_MODELS)
    try:
        _endpoint()
        _pricing()
        return True
    except (LLMUnavailable, ConfigurationError):
        return False


def _audit_dev_usage(usage: dict) -> None:
    """Persist token metrics only; never record prompts, answers, or credentials."""
    if settings.provider_mode != "azure_direct_dev":
        return
    root = Path(os.getenv("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ConciliaAgent"
    root.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "azure_direct_dev",
        "model": settings.model,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "cost_usd": usage.get("cost_usd"),
        "cost_status": usage.get("cost_status"),
    }
    with (root / "llm_usage_dev.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

def _pricing() -> dict | None:
    if not settings.pricing_registry:
        if settings.provider_mode == "azure_direct_dev" and settings.app_env == "local":
            return None
        raise LLMUnavailable("Registro de tarifas no configurado; llamada detenida")
    try:
        with open(settings.pricing_registry, encoding="utf-8") as f: data=json.load(f)
        item=data[settings.model]
        if item.get("status")!="approved" or item.get("currency")!="USD": raise ValueError()
        for key in ("input_usd_per_1m_tokens","output_usd_per_1m_tokens"):
            rate=Decimal(str(item[key]))
            if not rate.is_finite() or rate < 0: raise ValueError()
        if not item.get("source"): raise ValueError()
        if date.fromisoformat(item["effective_from"]) > date.today(): raise ValueError()
        if date.fromisoformat(item["expires_on"]) < date.today(): raise ValueError()
        return item
    except Exception as e:
        raise LLMUnavailable("Modelo sin tarifa USD aprobada en el registro") from e

def calculate_cost_usd(usage: dict, pricing: dict) -> str:
    if "prompt_tokens" not in usage or "completion_tokens" not in usage:
        raise ValueError("The proxy must return prompt and completion token counts")
    prompt=Decimal(str(usage["prompt_tokens"]))
    completion=Decimal(str(usage["completion_tokens"]))
    in_rate=Decimal(str(pricing["input_usd_per_1m_tokens"]))
    out_rate=Decimal(str(pricing["output_usd_per_1m_tokens"]))
    if not all(x.is_finite() and x >= 0 for x in (prompt,completion,in_rate,out_rate)):
        raise ValueError("Token usage and rates must be finite and non-negative")
    return format((prompt*in_rate+completion*out_rate)/Decimal("1000000"),"f")

def _endpoint() -> str:
    if not settings.api_key or not settings.model:
        raise LLMUnavailable("Secreto o modelo no configurado")
    if settings.provider_mode == "azure_direct_dev":
        if settings.app_env != "local":
            raise ConfigurationError("El modo directo solo está permitido en APP_ENV=local")
        if settings.model not in DIRECT_DEV_MODELS:
            raise ConfigurationError("Modelo fuera de la allowlist DEV/QA del correo")
        return DIRECT_DEV_BASE_URL.rstrip("/") + "/chat/completions"
    if settings.provider_mode != "proxy":
        raise ConfigurationError("LLM_PROVIDER_MODE debe ser proxy o azure_direct_dev")
    if not settings.proxy_url or not settings.completions_path:
        raise LLMUnavailable("Proxy y ruta no configurados")
    p=urlparse(settings.proxy_url)
    if p.scheme!="https" or not p.hostname or p.hostname.lower() not in settings.approved_proxy_hosts:
        raise ConfigurationError("El proxy debe usar HTTPS y un host aprobado explícitamente")
    if p.hostname.lower().endswith(".openai.azure.com") or p.hostname.lower().endswith(".cognitiveservices.azure.com"):
        raise ConfigurationError("No se permite conexión directa al endpoint del proveedor")
    path=settings.completions_path
    if not path.startswith("/") or path.startswith("//") or ".." in path or "://" in path:
        raise ConfigurationError("LLM_CHAT_COMPLETIONS_PATH debe ser una ruta relativa aprobada")
    return settings.proxy_url.rstrip("/") + path

async def complete(messages: list[dict], tools: list[dict]) -> tuple[dict,dict]:
    pricing=_pricing()
    url=_endpoint()
    payload={"model":settings.model,"messages":[{"role":"system","content":SYSTEM_PROMPT},*messages],"tools":tools,"tool_choice":"auto","temperature":0}
    try:
        async with httpx.AsyncClient(timeout=settings.timeout_seconds) as client:
            response=await client.post(url,json=payload,headers={"Authorization":"Bearer "+settings.api_key,"Content-Type":"application/json"})
    except httpx.TimeoutException:
        raise LLMUnavailable("Tiempo de espera agotado al conectar con DEV/QA; no se recibió respuesta del modelo") from None
    except httpx.RequestError as exc:
        raise LLMUnavailable("Fallo de conexión con DEV/QA ("+type(exc).__name__+"); verifica conectividad desde esta máquina") from None
    if response.status_code >= 400:
        code=response.status_code
        if code in (401,403):
            reason="Azure rechazó autenticación o permisos; confirma vigencia de la clave y acceso DEV/QA"
        elif code == 404:
            reason="No encontró el endpoint o deployment; confirma que el modelo elegido esté habilitado en este recurso"
        elif code == 400:
            reason="Rechazó el formato o alguna capacidad de la solicitud; revisar compatibilidad del modelo"
        elif code == 429:
            reason="Límite o cuota temporal del recurso DEV/QA"
        else:
            reason="Error devuelto por el servicio DEV/QA"
        raise LLMUnavailable(f"Proveedor DEV/QA respondió HTTP {code}: {reason}")
    try:
        data=response.json()
    except ValueError:
        raise LLMUnavailable("DEV/QA devolvió una respuesta que no es JSON válido") from None
    usage=data.get("usage",{})
    required_metrics = ("prompt_tokens", "completion_tokens", "total_tokens")
    if any(usage.get(key) is None for key in required_metrics):
        raise LLMUnavailable("El proveedor no devolvió métricas completas de tokens; respuesta no registrada")
    try:
        if pricing is None:
            usage["cost_usd"] = None
            usage["cost_status"] = "unknown_tariff_not_configured"
        else:
            usage["cost_usd"] = calculate_cost_usd(usage,pricing)
            usage["cost_status"]="calculated_from_approved_registry"
    except (InvalidOperation, KeyError, TypeError, ValueError):
        raise LLMUnavailable("Registro de tarifas aprobado no tiene campos numéricos válidos")
    _audit_dev_usage(usage)
    return data,usage
