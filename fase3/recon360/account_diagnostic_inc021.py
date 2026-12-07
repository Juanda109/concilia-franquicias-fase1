"""Diagnostico de cuenta con evidencias acreditadas."""

from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation


HOST = frozenset({"HA22", "HA26", "HA32"})


@dataclass(frozen=True)
class AccountEvidence:
    journey_id: int
    franchise: str
    account: str
    franchise_value: str | None
    host_source: str | None
    host_value: str | None
    host_mapping_authorized: bool = False
    reconciliation_rule_authorized: bool = False
    conditions_verified: bool = False
    source_reference: str | None = None


def _money(value):
    if value is None or isinstance(value, bool):
        return None

    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Importe invalido") from None

    if not number.is_finite():
        raise ValueError("Importe no finito")

    return number


def diagnose_account(evidence: AccountEvidence) -> dict:
    if type(evidence.journey_id) is not int or evidence.journey_id <= 0:
        raise ValueError("Jornada invalida")

    if not evidence.franchise or not evidence.account:
        raise ValueError("Identidad de cuenta incompleta")

    if evidence.host_source is not None and evidence.host_source not in HOST:
        raise ValueError("Fuente Host no reconocida")

    franchise = _money(evidence.franchise_value)
    host = _money(evidence.host_value)

    mapping = evidence.host_mapping_authorized is True
    rule = evidence.reconciliation_rule_authorized is True
    conditions = evidence.conditions_verified is True

    comparable = (
        mapping
        and evidence.host_source in HOST
        and franchise is not None
        and host is not None
    )

    difference = franchise - host if comparable else None

    reconciled = (
        comparable
        and difference == 0
        and rule
        and conditions
        and bool(evidence.source_reference)
    )

    if reconciled:
        status = "CONCILIADO_VALIDADO"
        explanation = (
            "Importes equivalentes y condiciones "
            "funcionales acreditadas."
        )
    elif not comparable:
        status = "PENDIENTE_HOMOLOGACION"
        explanation = (
            "No se dispone de correspondencia Host "
            "autorizada y operandos comparables."
        )
    elif difference != 0:
        status = "DIFERENCIA_MONETARIA"
        explanation = (
            "Existe diferencia entre los importes "
            "comparables de franquicia y Host."
        )
    else:
        status = "COINCIDENCIA_PENDIENTE_VALIDACION"
        explanation = (
            "Los importes coinciden, pero faltan "
            "condiciones para certificar conciliacion."
        )

    return {
        "journey_id": evidence.journey_id,
        "franchise": evidence.franchise,
        "account": evidence.account,
        "host_source": evidence.host_source,
        "franchise_value": (
            str(franchise) if franchise is not None else None
        ),
        "host_value": str(host) if host is not None else None,
        "difference": (
            str(difference) if difference is not None else None
        ),
        "status": status,
        "explanation": explanation,
        "evidence": asdict(evidence),
        "certified": bool(reconciled),
        "ai_generated": False,
    }
