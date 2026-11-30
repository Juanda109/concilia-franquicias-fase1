"""Lectura comun de los listados Host de texto (spool de impresora) PMPD1322 y
PMRD8000, con las mismas validaciones de entrada que el resto de parsers:
ARCHIVO_VACIO si no hay contenido y HEADER_INVALIDO si el archivo no es un
listado de texto (ej. se cargo un Excel, un PDF o un binario en el insumo
equivocado). Nunca se copia contenido binario a los errores: Postgres no acepta
NUL en columnas de texto."""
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
    if b"\x00" in datos:
        result.errors.append(RecordError(1, None, "HEADER_INVALIDO",
                                         f"Encabezado {nombre_listado} no coincide: el archivo no es un listado de texto Host"))
        return None
    texto = datos.decode("latin-1")
    return texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
