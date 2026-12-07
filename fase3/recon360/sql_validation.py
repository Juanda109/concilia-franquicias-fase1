"""F3-INC004B.4A: preparacion estatica de DDL. No ejecuta SQL."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re


SCHEMA = "recon360_validation"

OBJECTS = frozenset((
    "recon_regla",
    "recon_regla_version",
    "recon_regla_aprobacion",
    "recon_regla_autorizacion",
    "recon_regla_auditoria",
    "recon_bloquear_historial_f3",
    "recon_validar_autorizacion_f3",
))

TABLES = frozenset((
    "recon_regla",
    "recon_regla_version",
    "recon_regla_aprobacion",
    "recon_regla_autorizacion",
    "recon_regla_auditoria",
))

DDL_PATH = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "001_reglas_autorizacion.sql"
)


@dataclass(frozen=True)
class PreparedDDL:
    source_hash: str
    prepared_hash: str
    schema: str
    sql: str


def _read_source() -> str:
    return DDL_PATH.read_text(encoding="utf-8-sig")


def _validate_source(source: str) -> None:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("DDL vacio")

    if not source.lstrip().startswith(
        "-- F3-INC004B.2"
    ):
        raise ValueError("Cabecera DDL inesperada")

    references = set(re.findall(
        r"\bpublic\.([a-zA-Z_][a-zA-Z_0-9]*)",
        source,
    ))

    if references != OBJECTS:
        raise ValueError(
            "Referencias SQL fuera del inventario permitido"
        )

    tables = set(re.findall(
        r"CREATE\s+TABLE\s+public\.([a-zA-Z_]\w*)",
        source,
        re.IGNORECASE,
    ))

    if tables != TABLES:
        raise ValueError("Inventario de tablas incorrecto")

    if len(re.findall(
        r"\bCREATE\s+TABLE\b", source, re.IGNORECASE
    )) != 5:
        raise ValueError("Cantidad de tablas incorrecta")

    if len(re.findall(
        r"\bCREATE\s+FUNCTION\b", source, re.IGNORECASE
    )) != 2:
        raise ValueError("Cantidad de funciones incorrecta")

    if len(re.findall(
        r"\bCREATE\s+TRIGGER\b", source, re.IGNORECASE
    )) != 4:
        raise ValueError("Cantidad de triggers incorrecta")

    if not re.search(
        r"(?m)^\s*BEGIN;\s*$", source
    ):
        raise ValueError("BEGIN no encontrado")

    if not re.search(
        r"(?m)^\s*COMMIT;\s*$", source
    ):
        raise ValueError("COMMIT no encontrado")

    forbidden = (
        r"\bDROP\s+(TABLE|SCHEMA|DATABASE)\b",
        r"\bTRUNCATE\s+TABLE\b",
        r"\bALTER\s+ROLE\b",
        r"\bCREATE\s+EXTENSION\b",
        r"\bSECURITY\s+DEFINER\b",
        r"\bdblink\s*\(",
    )

    for pattern in forbidden:
        if re.search(pattern, source, re.IGNORECASE):
            raise ValueError("Operacion SQL no permitida")


def prepare_ddl(source: str | None = None) -> PreparedDDL:
    if source is None:
        source = _read_source()

    _validate_source(source)

    original_hash = sha256(
        source.encode("utf-8")
    ).hexdigest()

    prepared = re.sub(
        r"(?m)^\s*BEGIN;\s*$",
        "",
        source,
        count=1,
    )

    prepared = re.sub(
        r"(?m)^\s*COMMIT;\s*$",
        "",
        prepared,
        count=1,
    )

    prepared = prepared.replace(
        "public.recon_", SCHEMA + ".recon_"
    )

    # Verificar que las referencias al esquema original
    # hayan desaparecido tambien dentro de cadenas SQL.
    if "public.recon_" in prepared:
        raise ValueError(
            "Referencias al esquema original sin transformar"
        )

    # El DDL preparado no debe contener limites
    # transaccionales externos.
    if re.search(
        r"(?m)^\s*(BEGIN|COMMIT|ROLLBACK)\s*;",
        prepared,
        re.IGNORECASE,
    ):
        raise ValueError(
            "Control transaccional externo inesperado"
        )

    prepared_hash = sha256(
        prepared.encode("utf-8")
    ).hexdigest()

    return PreparedDDL(
        source_hash=original_hash,
        prepared_hash=prepared_hash,
        schema=SCHEMA,
        sql=prepared,
    )
