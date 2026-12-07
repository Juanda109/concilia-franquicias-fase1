"""F3-INC011: contrato monetario diagnostico, sin ejecucion."""

from dataclasses import dataclass
from pathlib import Path
import json

from .f2_rule_reference_adapter import load_references


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalogo_credibanco_inc44.json"

EXPECTED = {
    "F2-016-02": (
        58, "G58", "299095302",
        "CONFLICTO_UNIDAD_OPERANDO",
    ),
    "F2-016-05": (
        60, "G60", "299095302",
        "PENDIENTE_HOMOLOGACION_MONETARIA",
    ),
    "F2-016-06": (
        69, "G69", "299095301",
        "CONFLICTO_CUENTA_HOST",
    ),
}


@dataclass(frozen=True)
class MonetaryOperandContract:
    rule_id: str
    source: str
    tx: str
    movement_type: str
    host_account_candidate: str
    formula_account: str
    formula_cell: str
    totals_column: str
    totals_unit: str
    host_field: str | None
    franchise_field: str | None
    sign_factor: str | None
    tolerance: str | None
    status: str
    operationally_authorized: bool = False
    certified: bool = False


def build_contracts():
    references = {
        r.rule_id: r for r in load_references()
    }

    catalog = json.loads(
        CATALOG.read_text(encoding="utf-8-sig")
    )

    rows = catalog["reglas"]
    result = []

    for rule_id, expected in EXPECTED.items():
        row_number, cell, account, status = expected
        matches = [
            r for r in rows
            if r.get("fila") == row_number
        ]

        if len(matches) != 1:
            raise ValueError(
                f"Fila de formula ambigua: {row_number}"
            )

        row = matches[0]
        if row["cuenta"] != account:
            raise ValueError(
                f"Cuenta de formula modificada: {rule_id}"
            )

        formula = row.get("formula_G")
        if not isinstance(formula, str):
            raise ValueError("Formula G ausente")

        if "$A:$B,2,0" in formula:
            column = "B"
            unit = "CANTIDAD"
        elif "$A:$C,3,0" in formula:
            column = "C"
            unit = "IMPORTE_INTERCAMBIO_CANDIDATO"
        else:
            raise ValueError(
                f"Formula no reconocida: {rule_id}"
            )

        ref = references[rule_id]

        if ref.host_account is None:
            raise ValueError("Cuenta Host candidata ausente")

        if ref.operationally_authorized:
            raise PermissionError("Regla autorizada inesperadamente")

        if rule_id == "F2-016-06":
            if ref.host_account == account:
                raise ValueError(
                    "Conflicto de cuenta esperado no encontrado"
                )
        elif ref.host_account != account:
            raise ValueError(
                "Cuenta Host incompatible"
            )

        result.append(
            MonetaryOperandContract(
                rule_id=rule_id,
                source=ref.source,
                tx=ref.tx,
                movement_type=ref.movement_type,
                host_account_candidate=ref.host_account,
                formula_account=account,
                formula_cell=cell,
                totals_column=column,
                totals_unit=unit,
                host_field=None,
                franchise_field=None,
                sign_factor=None,
                tolerance=None,
                status=status,
            )
        )

    return result
