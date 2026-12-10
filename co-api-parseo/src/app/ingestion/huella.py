"""Huella del archivo procesado y validacion de la fecha del contenido.

Tomado del "Host batch" (rama feature/fase1-host-batch-consolidacion), pero
sobre CON_ARCHIVO_CARGA y para todos los insumos: el archivo original sigue en
MinIO (nunca en la base), aqui solo se guarda su SHA-256 y la version del
parser que lo proceso.
"""
import hashlib
from datetime import date, timedelta
from pathlib import Path

from app.ingestion.result import IngestionResult, RecordError


def sha256_archivo(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def version_parser(parser) -> str:
    return f"{parser.tipo_insumo}:{getattr(parser, 'version', '1')}"


def fecha_jornada(minio_key: str) -> str | None:
    """La llave en MinIO es <fecha_contable>/<TIPO>/<id>_<nombre> (back)."""
    try:
        return date.fromisoformat(minio_key.split("/", 1)[0]).isoformat()
    except ValueError:
        return None


def validar_fecha_contenido(parser, result: IngestionResult, minio_key: str) -> None:
    """Si el parser declara la fecha de su contenido (control FECHA_CONTENIDO)
    y el desfase con la jornada (atributo desfase_contenido), la fecha debe
    ser la de la jornada menos ese desfase. Mismo codigo que la validacion
    del nombre al cargar."""
    desfase = getattr(parser, "desfase_contenido", None)
    if desfase is None:
        return
    fecha = next((c["obtenido"] for c in result.controls if c.get("codigo") == "FECHA_CONTENIDO"), None)
    jornada = fecha_jornada(minio_key)
    if not fecha or not jornada:
        return
    esperada = (date.fromisoformat(jornada) - timedelta(days=desfase)).isoformat()
    if fecha != esperada:
        result.errors.append(RecordError(
            None, "FECHA_CONTENIDO", "FECHA_NO_COINCIDE_CON_ARCHIVO",
            f"El contenido del archivo corresponde a {fecha}, no a {esperada} (jornada {jornada})", fecha))
        result.records.clear()
        result.reportes.clear()


def diagnostico_duplicado(duplicado) -> RecordError | None:
    """duplicado: (id_archivo, fecha_contable) de otra carga procesada del
    mismo insumo con el mismo SHA-256, o None. No bloquea: queda la traza."""
    if not duplicado:
        return None
    id_archivo, fecha = duplicado
    return RecordError(None, None, "ARCHIVO_DUPLICADO",
                       f"El mismo contenido ya se proceso en la jornada {fecha} (archivo {id_archivo})",
                       str(id_archivo))
