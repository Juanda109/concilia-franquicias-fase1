"""F3-INC012: resolucion tecnica de brechas monetarias."""

from dataclasses import dataclass

from .monetary_operand_contract import build_contracts


@dataclass(frozen=True)
class MonetaryResolution:
    rule_id: str
    formula_cell: str
    source_field: str | None
    source_unit: str
    host_account_candidate: str
    formula_account: str
    status: str
    executable: bool = False
    certified: bool = False


EXPECTED = {
    "F2-016-02": (
        "G58", "B", "CANTIDAD",
        "CONFLICTO_UNIDAD_OPERANDO", None,
    ),
    "F2-016-05": (
        "G60", "C", "IMPORTE_INTERCAMBIO_CANDIDATO",
        "PENDIENTE_HOMOLOGACION_MONETARIA", "vl_interc",
    ),
    "F2-016-06": (
        "G69", "C", "IMPORTE_INTERCAMBIO_CANDIDATO",
        "CONFLICTO_CUENTA_HOST", "vl_interc",
    ),
}


def resolve():
    contracts = build_contracts()

    if len(contracts) != len(EXPECTED):
        raise ValueError("Inventario monetario inesperado")

    results = []

    for contract in contracts:
        expected = EXPECTED.get(contract.rule_id)

        if expected is None:
            raise ValueError("Regla no reconocida")

        cell, column, unit, status, field = expected

        if (
            contract.formula_cell != cell
            or contract.totals_column != column
            or contract.totals_unit != unit
            or contract.status != status
        ):
            raise ValueError(
                f"Contrato monetario alterado: {contract.rule_id}"
            )

        if contract.operationally_authorized or contract.certified:
            raise PermissionError("Autorizacion inesperada")

        if any((
            contract.host_field is not None,
            contract.franchise_field is not None,
            contract.sign_factor is not None,
            contract.tolerance is not None,
        )):
            raise ValueError("Operandos ejecutables no autorizados")

        if contract.rule_id == "F2-016-06":
            if contract.host_account_candidate == contract.formula_account:
                raise ValueError("Conflicto de cuenta desaparecido")

        results.append(MonetaryResolution(
            rule_id=contract.rule_id,
            formula_cell=cell,
            source_field=field,
            source_unit=unit,
            host_account_candidate=contract.host_account_candidate,
            formula_account=contract.formula_account,
            status=status,
        ))

    return results
