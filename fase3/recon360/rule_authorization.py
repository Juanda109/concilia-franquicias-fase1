"""F3-INC004B: contrato documental de reglas, sin autorizacion operativa."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from typing import Optional

HOST = frozenset(("HA22", "HA26", "HA32"))
CANJE = frozenset(("CAET", "CANT"))

HOST_FIELDS = frozenset((
    "valor_debe", "valor_haber",
    "valor_normalizado", "valor_saldo",
))

CANJE_FIELDS = frozenset((
    "vl_total", "vl_interc",
    "comision_op_exitosas",
    "tii_recibida_emisor_visa_op_rever_ventas",
))

STATES = frozenset(("PROPUESTA", "APROBADA", "INACTIVA"))


@dataclass(frozen=True)
class RuleContract:
    rule_id: str
    version: int
    status: str
    host_source: str
    franchise_source: str
    host_account: str
    franchise_account: str
    host_field: str
    franchise_field: str
    sign_factor: Decimal
    tolerance: Decimal
    currency: Optional[str]
    nature: Optional[str]
    effective_from: date
    effective_to: Optional[date] = None
    approved_by: Optional[str] = None
    approval_evidence: Optional[str] = None


@dataclass(frozen=True)
class RuleVerification:
    rule_id: str
    version: int
    status: str
    content_hash: str
    matches_reference: bool
    operationally_authorized: bool = False


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_rule(rule: RuleContract) -> None:
    if not isinstance(rule, RuleContract):
        raise ValueError("Contrato de regla invalido")

    if not _text(rule.rule_id):
        raise ValueError("Identificador requerido")

    if type(rule.version) is not int or rule.version <= 0:
        raise ValueError("Version invalida")

    if rule.status not in STATES:
        raise ValueError("Estado invalido")

    if rule.host_source not in HOST:
        raise ValueError("Fuente Host invalida")

    if rule.franchise_source not in CANJE:
        raise ValueError("Fuente franquicia invalida")

    if not _text(rule.host_account):
        raise ValueError("Cuenta Host requerida")

    if not _text(rule.franchise_account):
        raise ValueError("Cuenta franquicia requerida")

    if rule.host_field not in HOST_FIELDS:
        raise ValueError("Campo Host invalido")

    if rule.franchise_field not in CANJE_FIELDS:
        raise ValueError("Campo franquicia invalido")

    for name, value in (
        ("sign_factor", rule.sign_factor),
        ("tolerance", rule.tolerance),
    ):
        if type(value) is not Decimal or not value.is_finite():
            raise ValueError(f"{name}: Decimal finito requerido")

    if rule.sign_factor not in (Decimal("1"), Decimal("-1")):
        raise ValueError("Factor de signo invalido")

    if rule.tolerance < 0:
        raise ValueError("Tolerancia negativa")

    if type(rule.effective_from) is not date:
        raise ValueError("Fecha inicial invalida")

    if rule.effective_to is not None:
        if type(rule.effective_to) is not date:
            raise ValueError("Fecha final invalida")
        if rule.effective_to < rule.effective_from:
            raise ValueError("Vigencia invertida")

    if rule.status == "APROBADA":
        for name in (
            "approved_by", "approval_evidence",
            "currency", "nature",
        ):
            if not _text(getattr(rule, name)):
                raise ValueError(f"Aprobacion incompleta: {name}")


def canonical_rule(rule: RuleContract) -> dict:
    validate_rule(rule)

    return {
        "rule_id": rule.rule_id,
        "version": rule.version,
        "status": rule.status,
        "host_source": rule.host_source,
        "franchise_source": rule.franchise_source,
        "host_account": rule.host_account,
        "franchise_account": rule.franchise_account,
        "host_field": rule.host_field,
        "franchise_field": rule.franchise_field,
        "sign_factor": str(rule.sign_factor),
        "tolerance": str(rule.tolerance),
        "currency": rule.currency,
        "nature": rule.nature,
        "effective_from": rule.effective_from.isoformat(),
        "effective_to": (
            rule.effective_to.isoformat()
            if rule.effective_to is not None else None
        ),
        "approved_by": rule.approved_by,
        "approval_evidence": rule.approval_evidence,
    }


def rule_hash(rule: RuleContract) -> str:
    payload = json.dumps(
        canonical_rule(rule),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def validate_catalog(rules) -> None:
    if not isinstance(rules, (list, tuple)):
        raise ValueError("Catalogo invalido")

    seen = set()

    for rule in rules:
        validate_rule(rule)
        identity = (rule.rule_id, rule.version)

        if identity in seen:
            raise ValueError("Regla y version duplicadas")

        seen.add(identity)


def verify_reference(
    rule: RuleContract,
    reference: RuleContract,
    evaluation_date: date,
) -> RuleVerification:
    """Compara contratos; no acredita el origen de la referencia."""

    validate_rule(rule)
    validate_rule(reference)

    if type(evaluation_date) is not date:
        raise ValueError("Fecha de evaluacion invalida")

    if (
        rule.rule_id != reference.rule_id
        or rule.version != reference.version
    ):
        raise ValueError("Identidad o version no coincidente")

    digest = rule_hash(rule)
    matches = digest == rule_hash(reference)

    if not matches:
        status = "CONTENIDO_DIFERENTE"
    elif rule.status != "APROBADA":
        status = "NO_APROBADA"
    elif evaluation_date < rule.effective_from:
        status = "NO_VIGENTE"
    elif (
        rule.effective_to is not None
        and evaluation_date > rule.effective_to
    ):
        status = "VENCIDA"
    else:
        status = "REFERENCIA_COINCIDENTE_NO_AUTORIZADA"

    return RuleVerification(
        rule_id=rule.rule_id,
        version=rule.version,
        status=status,
        content_hash=digest,
        matches_reference=matches,
        operationally_authorized=False,
    )
