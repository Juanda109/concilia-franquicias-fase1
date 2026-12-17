"""Ciclo del agente: conversa con el modelo y ejecuta las herramientas que pida.

AGENTE_PROVEEDOR elige el servicio: anthropic (por defecto) u openai (motor_openai)."""
from __future__ import annotations

import importlib
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from app.agente import herramientas, motor_openai
from app.agente.enmascarar import enmascarar
from app.repositories.agente_consumo import Consumo, registrar

logger = logging.getLogger(__name__)

PROVEEDOR = (os.getenv("AGENTE_PROVEEDOR") or "anthropic").strip().lower()
# Con openai no hay modelo por defecto: hay que indicarlo.
MODELO = os.getenv("AGENTE_MODELO") or ("claude-opus-5-5" if PROVEEDOR == "anthropic" else "")
MAX_VUELTAS = 12
_INSTRUCCIONES = Path(__file__).with_name("instrucciones.md").read_text(encoding="utf-8")
_BOGOTA = timezone(timedelta(hours=-5))


def configurado() -> bool:
    if PROVEEDOR == "openai":
        return bool(os.getenv("OPENAI_API_KEY") and MODELO)
    return PROVEEDOR == "anthropic" and bool(os.getenv("ANTHROPIC_API_KEY"))


def _cliente():
    # Aqui, y no arriba, para que el backend arranque aunque falte el paquete.
    import anthropic

    return anthropic.Anthropic(timeout=120.0)


def preparar_mensajes(mensajes: list[dict], fecha_pantalla: str | None) -> list[dict]:
    """[{rol, texto}] del navegador -> formato del modelo. La fecha va en el ultimo
    mensaje, no en las instrucciones, para no invalidar el cache de estas."""
    salida = [{"role": "user" if m["rol"] == "usuario" else "assistant", "content": enmascarar(m["texto"])}
              for m in mensajes]
    while salida[0]["role"] != "user":
        salida.pop(0)
    contexto = f"Hoy es {datetime.now(_BOGOTA).date().isoformat()}."
    contexto += (f" Jornada abierta en pantalla: {fecha_pantalla}." if fecha_pantalla
                 else " No hay jornada abierta en pantalla.")
    salida[-1] = {"role": "user", "content": [{"type": "text", "text": f"<contexto>{contexto}</contexto>"},
                                              {"type": "text", "text": salida[-1]["content"]}]}
    return salida


def conversar(mensajes: list[dict], usuario: str) -> Iterator[dict]:
    """Eventos {tipo: texto|estado|fin|error}; el ultimo siempre es fin o error."""
    consumo = Consumo()
    try:
        if PROVEEDOR == "openai":
            yield from motor_openai.ciclo(motor_openai.cliente_openai(), MODELO, _INSTRUCCIONES, mensajes,
                                          consumo, MAX_VUELTAS)
        else:
            yield from _ciclo(_cliente(), mensajes, consumo)
    except Exception as exc:
        yield {"tipo": "error", "mensaje": _mensaje_error(exc)}
    finally:
        # Tambien si el usuario detiene la respuesta: lo ya gastado cuenta.
        registrar(consumo, usuario, PROVEEDOR, MODELO)


def _mensaje_error(exc: Exception) -> str:
    # Sin el texto de la excepcion: puede repetir datos de la conversacion.
    logger.error("Agente IA: %s (estado %s, codigo %s, solicitud %s)", type(exc).__name__,
                 getattr(exc, "status_code", None), getattr(exc, "code", None), getattr(exc, "request_id", None))
    try:
        # Los dos paquetes usan los mismos nombres de excepcion.
        sdk = importlib.import_module("openai" if PROVEEDOR == "openai" else "anthropic")
    except ImportError:
        return "El Agente IA no está instalado en este ambiente."
    if isinstance(exc, (sdk.AuthenticationError, sdk.PermissionDeniedError)):
        return "El servicio de IA rechazó la credencial configurada. Avisa al administrador."
    if isinstance(exc, sdk.NotFoundError):
        return "El modelo configurado no existe o la credencial no tiene acceso a él. Avisa al administrador."
    if isinstance(exc, sdk.RateLimitError):
        if getattr(exc, "code", None) == "insufficient_quota":
            return "La cuenta del servicio de IA no tiene saldo disponible. Avisa al administrador."
        return "El servicio de IA está ocupado. Intenta de nuevo en un minuto."
    if isinstance(exc, sdk.APIStatusError):
        return "El servicio de IA no pudo responder. Intenta de nuevo."
    if isinstance(exc, sdk.APIConnectionError):
        return "No hay conexión con el servicio de IA."
    return "Ocurrió un error al responder. Intenta de nuevo."


def _ciclo(cliente, mensajes: list[dict], consumo: Consumo) -> Iterator[dict]:
    mensajes = list(mensajes)
    hubo_texto = False
    final = {"tipo": "error", "mensaje": "La pregunta requirió demasiadas consultas. Divídela en partes."}
    for _ in range(MAX_VUELTAS):
        with cliente.beta.messages.stream(
            model=MODELO,
            max_tokens=16000,
            system=_INSTRUCCIONES,
            tools=herramientas.definiciones(),
            messages=mensajes,
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            # Si un clasificador rechaza por error la pregunta, otro modelo la responde.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            separar = hubo_texto
            for trozo in stream.text_stream:
                yield {"tipo": "texto", "texto": f"\n\n{trozo}" if separar else trozo}
                separar, hubo_texto = False, True
            r = stream.get_final_message()
        u = r.usage
        cache = u.cache_read_input_tokens or 0
        consumo.sumar(u.input_tokens + cache + (u.cache_creation_input_tokens or 0), cache, u.output_tokens)
        if r.stop_reason != "tool_use":
            final = {"refusal": {"tipo": "error", "mensaje": "El modelo no puede responder esa pregunta. "
                                                             "Intenta formularla distinto."},
                     "max_tokens": {"tipo": "error", "mensaje": "La respuesta quedó incompleta por su longitud. "
                                                                "Pide algo más específico."},
                     }.get(r.stop_reason, {"tipo": "fin"})
            break
        # Completo, con sus bloques de razonamiento: el modelo los necesita para continuar.
        mensajes.append({"role": "assistant", "content": r.content})
        resultados = []
        for b in r.content:
            if b.type != "tool_use":
                continue
            consumo.herramientas.append(b.name)
            yield {"tipo": "estado", "texto": f"{herramientas.HERRAMIENTAS[b.name][2]}…"
                   if b.name in herramientas.HERRAMIENTAS else "Consultando…"}
            texto, es_error = herramientas.ejecutar(b.name, dict(b.input))
            resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": texto, "is_error": es_error})
        mensajes.append({"role": "user", "content": resultados})
    yield final
