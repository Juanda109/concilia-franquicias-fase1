"""Ciclo del agente con la Responses API de OpenAI. Mismos eventos que el de Claude."""
from __future__ import annotations

import json
import logging
import os
from typing import Iterator

from app.agente import herramientas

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


def ciclo(cliente, modelo: str, instrucciones: str, mensajes: list[dict], usuario: str,
          max_vueltas: int) -> Iterator[dict]:
    items = _entrada(mensajes)
    usadas: list[str] = []
    entrada = salida = 0
    hubo_texto = False
    final = {"tipo": "error", "mensaje": "La pregunta requirió demasiadas consultas. Divídela en partes."}
    for _ in range(max_vueltas):
        r = None
        separar = hubo_texto
        # store=False: OpenAI no guarda la conversacion para consultarla despues.
        with cliente.responses.create(model=modelo, instructions=instrucciones, input=items,
                                      tools=_definiciones(), max_output_tokens=16000,
                                      store=False, stream=True) as stream:
            for ev in stream:
                if ev.type == "response.output_text.delta":
                    yield {"tipo": "texto", "texto": f"\n\n{ev.delta}" if separar else ev.delta}
                    separar, hubo_texto = False, True
                elif ev.type in ("response.completed", "response.incomplete", "response.failed"):
                    r = ev.response
        if r is None or r.status == "failed":
            logger.error("Agente IA: respuesta fallida (%s)", getattr(getattr(r, "error", None), "code", None))
            final = {"tipo": "error", "mensaje": "El servicio de IA no pudo responder. Intenta de nuevo."}
            break
        if r.usage:
            entrada += r.usage.input_tokens
            salida += r.usage.output_tokens
        if r.status == "incomplete":
            filtrada = getattr(r.incomplete_details, "reason", None) == "content_filter"
            final = {"tipo": "error", "mensaje": (
                "El modelo no puede responder esa pregunta. Intenta formularla distinto." if filtrada else
                "La respuesta quedó incompleta por su longitud. Pide algo más específico.")}
            break
        llamadas = [b for b in r.output if b.type == "function_call"]
        if not llamadas:
            rechazo = any(p.type == "refusal" for b in r.output if b.type == "message" for p in b.content)
            final = ({"tipo": "error", "mensaje": "El modelo no puede responder esa pregunta. "
                                                  "Intenta formularla distinto."} if rechazo else {"tipo": "fin"})
            break
        # Se reenvia sin ids ni razonamiento: con store=False el servicio no los puede buscar.
        texto = "".join(p.text for b in r.output if b.type == "message" for p in b.content
                        if p.type == "output_text")
        if texto:
            items.append({"role": "assistant", "content": texto})
        items += [{"type": "function_call", "call_id": b.call_id, "name": b.name, "arguments": b.arguments}
                  for b in llamadas]
        for b in llamadas:
            usadas.append(b.name)
            yield {"tipo": "estado", "texto": f"{herramientas.HERRAMIENTAS[b.name][2]}…"
                   if b.name in herramientas.HERRAMIENTAS else "Consultando…"}
            items.append({"type": "function_call_output", "call_id": b.call_id,
                          "output": _ejecutar(b.name, b.arguments)})
    logger.info("Agente IA: usuario=%s herramientas=%s tokens_entrada=%d tokens_salida=%d",
                usuario, ",".join(usadas) or "-", entrada, salida)
    yield final
