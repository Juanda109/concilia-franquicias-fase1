"""F3-INC009: matriz funcional diagnostica, sin matching monetario."""

from dataclasses import dataclass
from typing import Mapping, Sequence

from .reconciliation_service import DiagnosticRecord
from .f2_homologation_adapter import classify_host


@dataclass(frozen=True)
class FunctionalMapping:
    journey_id: int
    host_file_id: int
    host_file_version: int
    host_source: str
    host_line: int
    host_account: str | None
    documented_franchise: str | None
    reconciliation_process: str | None
    functional_evidence: str | None
    related_source: str | None
    monetary_field: str | None
    rule_id: str | None
    status: str
    certified: bool = False


def build_functional_mapping(
    records: Sequence[DiagnosticRecord],
    homologations: Mapping | None = None,
) -> list[FunctionalMapping]:

    classified = classify_host(
        list(records),
        homologations=homologations,
    )

    result = []

    for item in classified:

        if item.status == "HOMOLOGACION_DOCUMENTADA":
            status = "PENDIENTE_MAPEO_FUNCIONAL"
        else:
            status = "SIN_HOMOLOGACION"

        result.append(
            FunctionalMapping(
                journey_id=item.journey_id,
                host_file_id=item.file_id,
                host_file_version=item.file_version,
                host_source=item.source_type,
                host_line=item.source_line,
                host_account=item.account,
                documented_franchise=item.franchise,
                reconciliation_process=item.reconciliation_process,
                functional_evidence=item.evidence,
                related_source=None,
                monetary_field=None,
                rule_id=None,
                status=status,
            )
        )

    return result
