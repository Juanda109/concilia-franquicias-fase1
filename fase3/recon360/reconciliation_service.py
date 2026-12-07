"""F3-INC005: diagnostico autorizado, sin certificacion."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .read_adapter import ConciliaReadAdapter
from .host_adapter import ConciliaHostReadAdapter


HOST_TYPES = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class DiagnosticRecord:
    journey_id: int
    source_type: str
    file_id: int
    file_version: int
    source_line: int
    fields: dict[str, Any]
    status: str = "SIN_EVALUAR"
    certified: bool = False


class ReconciliationService:

    def __init__(
        self,
        source_adapter=None,
        host_adapter=None,
    ):
        self.source_adapter = (
            source_adapter or ConciliaReadAdapter()
        )
        self.host_adapter = (
            host_adapter or ConciliaHostReadAdapter()
        )

    def diagnose_file(
        self,
        journey_id: int,
        source_type: str,
        file_id: int,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[DiagnosticRecord]:

        if source_type in HOST_TYPES:
            records = self.host_adapter.read_host_normalized(
                journey_id=journey_id,
                source_type=source_type,
                file_id=file_id,
                limit=limit,
                offset=offset,
            )

            return [
                DiagnosticRecord(
                    journey_id=r.journey_id,
                    source_type=r.source_type,
                    file_id=r.file_id,
                    file_version=r.file_version,
                    source_line=r.source_line,
                    fields={
                        "account": r.account,
                        "debit": r.debit,
                        "credit": r.credit,
                        "balance": r.balance,
                        "normalized_value": r.normalized_value,
                        "accounting_date": r.accounting_date,
                        "correlation_id": r.correlation_id,
                    },
                )
                for r in records
            ]

        records = self.source_adapter.read_authorized(
            journey_id=journey_id,
            source_type=source_type,
            file_id=file_id,
            limit=limit,
            offset=offset,
        )

        return [
            DiagnosticRecord(
                journey_id=r.journey_id,
                source_type=r.source_type,
                file_id=r.file_id,
                file_version=r.version,
                source_line=r.source_line,
                fields=dict(r.fields),
            )
            for r in records
        ]
