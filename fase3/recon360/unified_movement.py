from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import json

from .normalizer import NormalizedSourceRecord
from .host_adapter import HostNormalizedRecord


@dataclass(frozen=True)
class UnifiedMovement:
    movement_id: str
    journey_id: int
    file_id: int
    file_version: int
    source_type: str
    source_line: int
    concept: str
    amount: Decimal | None
    accounting_date: date
    currency: str | None
    nature: str | None
    account: str | None
    reference: str | None
    correlation_id: str | None
    eligible_for_matching: bool = False


def movement_id(
    journey_id: int,
    file_id: int,
    file_version: int,
    source_type: str,
    source_line: int,
    concept: str,
) -> str:
    identity = [
        journey_id,
        file_id,
        file_version,
        source_type,
        source_line,
        concept,
    ]

    raw = json.dumps(
        identity,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")

    return hashlib.sha256(raw).hexdigest()


def _build(
    *,
    journey_id,
    file_id,
    file_version,
    source_type,
    source_line,
    concept,
    amount,
    accounting_date,
    currency=None,
    nature=None,
    account=None,
    reference=None,
    correlation_id=None,
):
    if amount is not None:
        if type(amount) is not Decimal or not amount.is_finite():
            raise ValueError("Importe no valido")

    return UnifiedMovement(
        movement_id=movement_id(
            journey_id,
            file_id,
            file_version,
            source_type,
            source_line,
            concept,
        ),
        journey_id=journey_id,
        file_id=file_id,
        file_version=file_version,
        source_type=source_type,
        source_line=source_line,
        concept=concept,
        amount=amount,
        accounting_date=accounting_date,
        currency=currency,
        nature=nature,
        account=account,
        reference=reference,
        correlation_id=correlation_id,
        eligible_for_matching=False,
    )


def from_canje(
    record: NormalizedSourceRecord,
) -> tuple[UnifiedMovement, ...]:

    if record.source_type not in ("CAET", "CANT"):
        raise ValueError("Fuente no corresponde a canje")

    return tuple(
        _build(
            journey_id=record.journey_id,
            file_id=record.file_id,
            file_version=record.file_version,
            source_type=record.source_type,
            source_line=record.source_line,
            concept=amount.concept,
            amount=amount.value,
            accounting_date=record.accounting_date,
            currency=amount.currency,
            nature=amount.nature,
            account=record.account,
        )
        for amount in record.amounts
    )


def from_host(
    record: HostNormalizedRecord,
) -> tuple[UnifiedMovement, ...]:

    if record.source_type not in ("HA22", "HA26", "HA32"):
        raise ValueError("Fuente no corresponde a Host")

    concepts = (
        ("valor_debe", record.debit),
        ("valor_haber", record.credit),
        ("valor_saldo", record.balance),
        ("valor_normalizado", record.normalized_value),
    )

    return tuple(
        _build(
            journey_id=record.journey_id,
            file_id=record.file_id,
            file_version=record.file_version,
            source_type=record.source_type,
            source_line=record.source_line,
            concept=concept,
            amount=value,
            accounting_date=record.accounting_date,
            account=record.account,
            reference=record.reference,
            correlation_id=record.correlation_id,
        )
        for concept, value in concepts
        if value is not None
    )
