"""Chat del Agente IA. Queda bajo /api/v1: lo protege el middleware de sesion."""
import json
import queue
import threading
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from psycopg.errors import UndefinedTable
from pydantic import BaseModel, Field

from app.agente import motor
from app.repositories import agente_consumo
from app.repositories.database import connection

router = APIRouter(prefix="/api/v1/agente")

LATIDO_SEGUNDOS = 10  # el Route de OpenShift corta una conexion callada a los 30 s
MAX_SIMULTANEAS = 4   # por pod: cada conversacion ocupa un hilo y una consulta a la base
_cupos = threading.BoundedSemaphore(MAX_SIMULTANEAS)


class Mensaje(BaseModel):
    rol: Literal["usuario", "agente"]
    texto: str = Field(min_length=1, max_length=20_000)


class Conversacion(BaseModel):
    mensajes: list[Mensaje] = Field(min_length=1, max_length=40)
    fechaContable: date | None = None


@router.get("/estado")
def estado():
    return {"configurado": motor.configurado()}


@router.get("/consumo")
def consumo(dias: int = Query(default=30, ge=1, le=90)):
    """Tokens gastados por el agente en los ultimos dias. No identifica usuarios."""
    try:
        with connection() as c:
            return agente_consumo.resumen(c, dias)
    except UndefinedTable:
        raise HTTPException(503, "CONSUMO_SIN_TABLA") from None


@router.post("/chat")
def chat(conversacion: Conversacion, request: Request):
    """Responde NDJSON: un evento JSON por linea (texto, estado, latido, fin, error)."""
    ultimo = conversacion.mensajes[-1]
    if ultimo.rol != "usuario":
        raise HTTPException(422, "ULTIMO_MENSAJE_NO_ES_DEL_USUARIO")
    if len(ultimo.texto) > 4000:
        raise HTTPException(422, "PREGUNTA_DEMASIADO_LARGA")
    if not motor.configurado():
        raise HTTPException(503, "AGENTE_NO_CONFIGURADO")
    usuario = request.state.usuario.get("sub") or "desconocido"
    mensajes = motor.preparar_mensajes(
        [m.model_dump() for m in conversacion.mensajes],
        conversacion.fechaContable.isoformat() if conversacion.fechaContable else None)
    if not _cupos.acquire(blocking=False):
        raise HTTPException(429, "AGENTE_OCUPADO")

    eventos: queue.Queue = queue.Queue()
    cancelado = threading.Event()

    def trabajar():
        try:
            for evento in motor.conversar(mensajes, usuario):
                eventos.put(evento)
                if cancelado.is_set():
                    break
        finally:
            _cupos.release()
            eventos.put(None)

    threading.Thread(target=trabajar, daemon=True).start()

    def emitir():
        try:
            while True:
                try:
                    evento = eventos.get(timeout=LATIDO_SEGUNDOS)
                except queue.Empty:
                    evento = {"tipo": "latido"}
                if evento is None:
                    return
                yield json.dumps(evento, ensure_ascii=False) + "\n"
        finally:
            cancelado.set()  # el usuario cerro o detuvo: no se gastan mas consultas

    return StreamingResponse(emitir(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
