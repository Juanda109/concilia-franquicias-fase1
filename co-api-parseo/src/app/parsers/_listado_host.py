"""Lectura comun de los listados Host de texto (spool de impresora) PMPD1322 y
PMRD8000, con las mismas validaciones de entrada que el resto de parsers:
ARCHIVO_VACIO si no hay contenido (los listados de incidencias PMPD1322 lo
toman antes como dia sin incidencias, ver pmpd1322._sin_incidencias) y
HEADER_INVALIDO si el archivo no es un
listado de texto (ej. se cargo un Excel o un PDF en el insumo equivocado).
Los NUL se convierten en espacios antes de leer: Postgres no acepta NUL en
columnas de texto y nunca deben llegar a los resultados ni a los errores."""
from pathlib import Path

from app.ingestion.result import IngestionResult, RecordError

# Firmas de formatos binarios que llegan por error a un insumo de texto.
_FIRMAS_BINARIAS = {
    b"PK\x03\x04": "un Excel/ZIP (.xlsx)",
    b"\xd0\xcf\x11\xe0": "un Excel antiguo (.xls)",
    b"%PDF": "un PDF",
}


def leer_texto(source: Path, result: IngestionResult, nombre_listado: str) -> list[str] | None:
    """Devuelve las lineas del listado (sin CR/LF) o None si el archivo no es
    valido; en ese caso deja un unico error en `result`, como hacen los demas
    parsers cuando el encabezado no coincide."""
    datos = source.read_bytes()
    if not datos.strip():
        result.errors.append(RecordError(None, None, "ARCHIVO_VACIO", "El archivo no tiene contenido"))
        return None
    for firma, que_es in _FIRMAS_BINARIAS.items():
        if datos.startswith(firma):
            result.errors.append(RecordError(1, None, "HEADER_INVALIDO",
                                             f"Encabezado {nombre_listado} no coincide: el archivo es {que_es}, "
                                             f"no un listado de texto Host"))
            return None
    # El spool real de produccion (ej. COBP...MRLS7801.F261130.TXT) rellena con
    # NUL las lineas vacias del formulario: se tratan como espacios, igual que
    # el "Host batch". Un binario que no sea listado igual falla despues en la
    # validacion del encabezado de cada parser (HEADER_INVALIDO).
    datos = datos.replace(b"\x00", b" ")
    if not datos.strip():
        result.errors.append(RecordError(None, None, "ARCHIVO_VACIO", "El archivo no tiene contenido"))
        return None
    texto = datos.decode("latin-1")
    return texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
