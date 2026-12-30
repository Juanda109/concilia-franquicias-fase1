"""Procesamiento en segundo plano de un archivo cargado.

MinIO es solo el paso intermedio entre el backend y co-api-parseo: el archivo
original se sube, parseo lo descarga y persiste sus registros en PostgreSQL, y
al terminar (Procesado o Error) el objeto se borra del bucket. La trazabilidad
del archivo queda en la base (nombre, SHA-256, version del parser, registros y
errores), no en MinIO.
"""

import logging

from fastapi import HTTPException

from app.clients import minio_client
from app.clients.parseo_client import parsear
from app.repositories.archivo import ArchivoRepository as ArchivoRepo
from app.repositories.database import connection

logger = logging.getLogger(__name__)


def borrar_de_minio(minio_key: str) -> None:
    """Borra el objeto sin interrumpir al llamador si MinIO falla.

    remove_object no falla si la llave no existe (un rechazo al subir nunca
    crea el objeto); lo que puede fallar es la conexion, y eso no debe tumbar
    el procesamiento ni el borrado del registro. Queda en el log para no perder
    de vista objetos huerfanos. Sin saltos de linea: el nombre del archivo lo
    da el usuario y no debe poder fabricar lineas falsas en el log."""
    try:
        minio_client.eliminar(minio_key)
    except Exception:
        logger.warning("No se pudo eliminar %s de MinIO",
                       minio_key.replace('\r', '').replace('\n', ''), exc_info=True)


def procesar_en_segundo_plano(id_archivo: int, tipo_insumo: str, minio_key: str, correlation_id: str) -> None:
    """El parseo puede tardar minutos en archivos grandes (inserta registro a
    registro); parseo va marcando ESTADO_PROCESAMIENTO/REGISTROS_PROCESADOS por
    su cuenta a medida que avanza (ver ParseoOrchestrator), y el front hace
    polling de GET /api/v1/jornadas/{idJornada} en vez de esperar esta llamada.
    Hay que cubrir dos casos en que parseo no deja la fila en un estado final:
    (1) ni siquiera llega a tocarla (no alcanzable, tipo no soportado) -> aca
    llega como HTTPException; (2) responde 200 pero con un error interno que
    ocurrio DESPUES de marcar "Procesando" y ANTES de la actualizacion final
    (ver orchestrator.py) -> el cuerpo trae estadoProcesamiento="Error" pero
    la fila se queda en "Procesando" si no se revisa esto explicitamente.

    Al final, en todos los casos, el archivo se borra de MinIO. Es seguro aun
    si el backend agota su timeout con parseo todavia trabajando: parseo
    descarga el archivo a un temporal al empezar y procesa esa copia."""
    try:
        resultado = parsear(id_archivo, tipo_insumo, minio_key, correlation_id)
        if resultado.get('estadoProcesamiento') == 'Error':
            errores = resultado.get('errores', [])
            motivo = '; '.join(e.get('mensaje', '') for e in errores) or 'Error de procesamiento'
            with connection() as c:
                if errores and all(e.get('codigo') == 'ERROR_PROCESAMIENTO' for e in errores):
                    # Excepcion interna: parseo responde un mensaje generico y, si
                    # alcanzo a marcar la fila, ya dejo ahi el motivo detallado; no
                    # se pisa, solo se cierra la fila si quedo en "Procesando".
                    ArchivoRepo(c).marcar_error_si_en_curso(id_archivo, motivo)
                else:
                    ArchivoRepo(c).update_state(id_archivo, 'ESTADO_PROCESAMIENTO', 'Error', motivo)
    except HTTPException as exc:
        with connection() as c:
            ArchivoRepo(c).update_state(id_archivo, 'ESTADO_PROCESAMIENTO', 'Error', str(exc.detail))
    finally:
        borrar_de_minio(minio_key)
