"""F3-INC008: clasificacion funcional Host, sin matching monetario."""

from dataclasses import dataclass
from typing import Mapping

from app.services.fase2.homologacion_franquicias import (
    cargar_homologaciones,
)
from .reconciliation_service import DiagnosticRecord


HOST_TYPES = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class HomologationDiagnostic:
    journey_id: int
    file_id: int
    file_version: int
    source_type: str
    source_line: int
    account: str | None
    franchise: str | None
    reconciliation_process: str | None
    evidence: str | None
    status: str
    certified: bool = False


def classify_host(
    records: list[DiagnosticRecord],
    homologations: Mapping | None = None,
) -> list[HomologationDiagnostic]:

    if homologations is None:
        homologations = cargar_homologaciones()

    results = []

    for record in records:
        if record.source_type not in HOST_TYPES:
            continue

        account = record.fields.get("account")

        if not isinstance(account, str) or not account.strip():
            account = None
        else:
            account = account.strip()

        entry = homologations.get(account) if account else None

        if entry is None:
            status = "SIN_HOMOLOGACION"
            franchise = None
            process = None
            evidence = None
        else:
            status = "HOMOLOGACION_DOCUMENTADA"
            franchise = entry["franquicia_relacionada"]
            process = entry["proceso_cuadre"]
            evidence = entry["evidencia"]

        results.append(
            HomologationDiagnostic(
                journey_id=record.journey_id,
                file_id=record.file_id,
                file_version=record.file_version,
                source_type=record.source_type,
                source_line=record.source_line,
                account=account,
                franchise=franchise,
                reconciliation_process=process,
                evidence=evidence,
                status=status,
            )
        )

    return results
