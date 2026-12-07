"""F3-INC013: cobertura CANT sin calculos ni certificacion."""

from dataclasses import dataclass
from typing import Sequence

from .reconciliation_service import DiagnosticRecord
from .monetary_resolution_inc012 import resolve


REQUIRED = {
    "F2-016-02": ("04", "CREDITO"),
    "F2-016-05": ("08", "CREDITO"),
    "F2-016-06": ("08", "DEBITO"),
}


@dataclass(frozen=True)
class CoverageResult:
    rule_id: str
    journey_id: int
    file_id: int
    file_version: int
    required_tx: str
    required_type: str
    matching_records: int
    matching_details: tuple[int, ...]
    coverage_status: str
    monetary_status: str
    executable: bool = False
    certified: bool = False


def _tx(value):
    if type(value) is not str:
        raise ValueError("TX debe ser texto")

    value = value.strip()

    if len(value) != 2 or not value.isascii() or not value.isdigit():
        raise ValueError("TX invalida")

    return value


def _type(value):
    if type(value) is not str:
        raise ValueError("Tipo invalido")

    value = value.strip().upper()

    if value not in ("CREDITO", "DEBITO"):
        raise ValueError("Tipo no reconocido")

    return value


def evaluate_coverage(
    records: Sequence[DiagnosticRecord],
    *,
    journey_id: int,
    file_id: int,
    file_version: int,
) -> list[CoverageResult]:

    if type(journey_id) is not int or journey_id <= 0:
        raise ValueError("Jornada invalida")

    if type(file_id) is not int or file_id <= 0:
        raise ValueError("Archivo invalido")

    if type(file_version) is not int or file_version <= 0:
        raise ValueError("Version invalida")

    resolutions = {r.rule_id: r for r in resolve()}

    if set(resolutions) != set(REQUIRED):
        raise ValueError("Inventario de reglas inconsistente")

    selected = []
    identities = set()

    for record in records:
        if record.source_type != "CANT":
            raise ValueError("Fuente diferente de CANT")

        if (
            record.journey_id != journey_id
            or record.file_id != file_id
            or record.file_version != file_version
        ):
            raise ValueError("Origen de registro inconsistente")

        if record.certified:
            raise PermissionError("Registro certificado inesperado")

        if type(record.source_line) is not int or record.source_line <= 0:
            raise ValueError("Linea invalida")

        detail = record.fields.get("id_canje_detalle")

        if type(detail) is not int or detail <= 0:
            raise ValueError("Identificador fisico invalido")

        identity = (
            journey_id,
            file_id,
            file_version,
            detail,
        )

        if identity in identities:
            raise ValueError("Detalle CANT duplicado")

        identities.add(identity)

        selected.append((
            detail,
            _tx(record.fields.get("tx")),
            _type(record.fields.get("tipo")),
        ))

    results = []

    for rule_id, (tx, movement_type) in REQUIRED.items():
        resolution = resolutions[rule_id]

        if resolution.executable or resolution.certified:
            raise PermissionError("Resolucion monetaria habilitada")

        matches = tuple(
            detail
            for detail, actual_tx, actual_type in selected
            if actual_tx == tx and actual_type == movement_type
        )

        status = (
            "MUESTRA_TRANSACCIONAL_COMPATIBLE"
            if matches
            else "SIN_MUESTRA_TRANSACCIONAL_COMPATIBLE"
        )

        results.append(CoverageResult(
            rule_id=rule_id,
            journey_id=journey_id,
            file_id=file_id,
            file_version=file_version,
            required_tx=tx,
            required_type=movement_type,
            matching_records=len(matches),
            matching_details=matches,
            coverage_status=status,
            monetary_status=resolution.status,
        ))

    return results
