"""F3-INC007: candidatos diagnosticos, sin matching certificado."""

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .reconciliation_service import DiagnosticRecord


HOST_TYPES = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class Candidate:
    journey_id: int
    host_file_id: int
    franchise_file_id: int
    host_line: int
    franchise_line: int
    host_source: str
    franchise_source: str
    criterion: str
    status: str = "CANDIDATO_DIAGNOSTICO"
    certified: bool = False


def _account(record: DiagnosticRecord) -> str | None:
    if record.source_type in HOST_TYPES:
        value = record.fields.get("account")
    elif record.source_type in ("CAET", "CANT", "DEPO"):
        value = record.fields.get("cuenta")
    else:
        return None

    if not isinstance(value, str):
        return None

    value = value.strip()
    return value or None


def _date(record: DiagnosticRecord) -> date | None:
    if record.source_type in HOST_TYPES:
        value = record.fields.get("accounting_date")
    else:
        value = record.fields.get("fecha_contable")

    if type(value) is date:
        return value

    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None

    return None


def identify_candidates(
    records: Sequence[DiagnosticRecord],
) -> list[Candidate]:

    hosts = [
        r for r in records
        if r.source_type in HOST_TYPES
    ]

    franchises = [
        r for r in records
        if r.source_type not in HOST_TYPES
    ]

    candidates = []

    for host in hosts:
        for franchise in franchises:

            if host.journey_id != franchise.journey_id:
                continue

            account = _account(host)
            franchise_account = _account(franchise)

            if not account or account != franchise_account:
                continue

            accounting_date = _date(host)

            if (
                accounting_date is None
                or accounting_date != _date(franchise)
            ):
                continue

            candidates.append(
                Candidate(
                    journey_id=host.journey_id,
                    host_file_id=host.file_id,
                    franchise_file_id=franchise.file_id,
                    host_line=host.source_line,
                    franchise_line=franchise.source_line,
                    host_source=host.source_type,
                    franchise_source=franchise.source_type,
                    criterion="MISMA_CUENTA_Y_FECHA",
                )
            )

    return candidates
