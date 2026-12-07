"""F3-INC015: decisiones funcionales documentadas, no aprobadas."""

from dataclasses import dataclass

from .monetary_operand_contract import build_contracts
from .monetary_resolution_inc012 import resolve


DECISIONS = {
    "F2-016-02": (
        "G58",
        "CONSERVAR_CANTIDAD_ORIGINAL",
        "CONFLICTO_UNIDAD_OPERANDO",
        "VALIDAR_OPERANDO_MONETARIO",
    ),
    "F2-016-05": (
        "G60",
        "CONSERVAR_ORIGEN_VL_INTERC",
        "PENDIENTE_HOMOLOGACION_MONETARIA",
        "VALIDAR_EQUIVALENCIA_HOST",
    ),
    "F2-016-06": (
        "G69",
        "CONSERVAR_CONFLICTO_CUENTA",
        "CONFLICTO_CUENTA_HOST",
        "VALIDAR_CUENTA_CONTABLE",
    ),
}


@dataclass(frozen=True)
class FunctionalDecision:
    rule_id: str
    formula_cell: str
    decision: str
    blocking_status: str
    pending_validation: str
    host_account_candidate: str
    formula_account: str
    source_field: str | None
    approved: bool = False
    executable: bool = False
    certified: bool = False


def build_decisions():
    contracts = {
        c.rule_id: c for c in build_contracts()
    }

    resolutions = {
        r.rule_id: r for r in resolve()
    }

    if (
        set(contracts) != set(DECISIONS)
        or set(resolutions) != set(DECISIONS)
    ):
        raise ValueError("Inventario funcional inconsistente")

    result = []

    for rule_id, expected in DECISIONS.items():
        cell, decision, status, pending = expected

        contract = contracts[rule_id]
        resolution = resolutions[rule_id]

        if (
            contract.formula_cell != cell
            or resolution.formula_cell != cell
            or contract.status != status
            or resolution.status != status
        ):
            raise ValueError("Estado funcional inconsistente")

        if (
            contract.operationally_authorized
            or contract.certified
            or resolution.executable
            or resolution.certified
        ):
            raise PermissionError("Autorizacion no acreditada")

        if (
            contract.host_account_candidate
            != resolution.host_account_candidate
            or contract.formula_account
            != resolution.formula_account
        ):
            raise ValueError("Cuentas inconsistentes")

        result.append(FunctionalDecision(
            rule_id=rule_id,
            formula_cell=cell,
            decision=decision,
            blocking_status=status,
            pending_validation=pending,
            host_account_candidate=contract.host_account_candidate,
            formula_account=contract.formula_account,
            source_field=resolution.source_field,
        ))

    return result
