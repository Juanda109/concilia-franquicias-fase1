"""Ciclo del agente con la Responses API de OpenAI. Mismos eventos que el de Claude."""
from __future__ import annotations

import json
import logging
import os
from typing import Iterator

from app.agente import herramientas
from app.repositories.agente_consumo import Consumo

logger = logging.getLogger(__name__)


def cliente_openai():
    import openai

    # base_url explicita: docker compose entrega la variable vacia si no se define.
    return openai.OpenAI(base_url=os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1", timeout=120.0)


def _definiciones() -> list[dict]:
    # strict=False: los esquemas tienen campos opcionales, que el modo estricto no admite.
    return [{"type": "function", "name": d["name"], "description": d["description"],
             "parameters": d["input_schema"], "strict": False} for d in herramientas.definiciones()]


def _entrada(mensajes: list[dict]) -> list[dict]:
    return [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str)
             else "\n".join(b["text"] for b in m["content"])} for m in mensajes]


def _ejecutar(nombre: str, argumentos: str) -> str:
    try:
        entrada = json.loads(argumentos or "{}")
    except json.JSONDecodeError:
        return "Error: los parametros no son JSON valido."
    texto, es_error = herramientas.ejecutar(nombre, entrada)
    return f"Error: {texto}" if es_error else texto


_EVENTOS_FINALES = ("response.completed", "response.incomplete", "response.failed")
_NO_PUEDE = "El modelo no puede responder esa pregunta. Intenta formularla distinto."


def _turno(cliente, modelo: str, instrucciones: str, items: list[dict], separar: bool):
    """Emite el texto del turno a medida que llega; devuelve (respuesta, hubo_texto)."""
    respuesta, hubo_texto = None, False
    # store=False: OpenAI no guarda la conversacion para consultarla despues.
    with cliente.responses.create(model=modelo, instructions=instrucciones, input=items,
                                  tools=_definiciones(), max_output_tokens=16000,
                                  store=False, stream=True) as stream:
        for ev in stream:
            if ev.type == "response.output_text.delta":
                yield {"tipo": "texto", "texto": f"\n\n{ev.delta}" if separar else ev.delta}
                separar, hubo_texto = False, True
            elif ev.type in _EVENTOS_FINALES:
                respuesta = ev.response
    return respuesta, hubo_texto


def _sumar_consumo(r, consumo: Consumo) -> None:
    if r is not None and r.usage:
        detalle = getattr(r.usage, "input_tokens_details", None)
        consumo.sumar(r.usage.input_tokens, getattr(detalle, "cached_tokens", None) or 0, r.usage.output_tokens)


def _partes_mensaje(r):
    return (p for b in r.output if b.type == "message" for p in b.content)


def _cierre(r) -> dict | None:
    """El evento final si el turno termina la conversacion; None si hay herramientas que ejecutar."""
    if r is None or r.status == "failed":
        logger.error("Agente IA: respuesta fallida (%s)", getattr(getattr(r, "error", None), "code", None))
        return {"tipo": "error", "mensaje": "El servicio de IA no pudo responder. Intenta de nuevo."}
    if r.status == "incomplete":
        if getattr(r.incomplete_details, "reason", None) == "content_filter":
            return {"tipo": "error", "mensaje": _NO_PUEDE}
        return {"tipo": "error", "mensaje": "La respuesta quedó incompleta por su longitud. Pide algo más específico."}
    if any(b.type == "function_call" for b in r.output):
        return None
    if any(p.type == "refusal" for p in _partes_mensaje(r)):
        return {"tipo": "error", "mensaje": _NO_PUEDE}
    return {"tipo": "fin"}


def _ejecutar_llamadas(r, items: list[dict], consumo: Consumo) -> Iterator[dict]:
    # Se reenvia sin ids ni razonamiento: con store=False el servicio no los puede buscar.
    llamadas = [b for b in r.output if b.type == "function_call"]
    texto = "".join(p.text for p in _partes_mensaje(r) if p.type == "output_text")
    if texto:
        items.append({"role": "assistant", "content": texto})
    items += [{"type": "function_call", "call_id": b.call_id, "name": b.name, "arguments": b.arguments}
              for b in llamadas]
    for b in llamadas:
        consumo.herramientas.append(b.name)
        etiqueta = f"{herramientas.HERRAMIENTAS[b.name][2]}…" if b.name in herramientas.HERRAMIENTAS else "Consultando…"
        yield {"tipo": "estado", "texto": etiqueta}
        items.append({"type": "function_call_output", "call_id": b.call_id,
                      "output": _ejecutar(b.name, b.arguments)})


def ciclo(cliente, modelo: str, instrucciones: str, mensajes: list[dict], consumo: Consumo,
          max_vueltas: int) -> Iterator[dict]:
    items = _entrada(mensajes)
    hubo_texto = False
    final = {"tipo": "error", "mensaje": "La pregunta requirió demasiadas consultas. Divídela en partes."}
    for _ in range(max_vueltas):
        r, emitio = yield from _turno(cliente, modelo, instrucciones, items, hubo_texto)
        hubo_texto = hubo_texto or emitio
        _sumar_consumo(r, consumo)
        cierre = _cierre(r)
        if cierre is not None:
            final = cierre
            break
        yield from _ejecutar_llamadas(r, items, consumo)
    yield final
