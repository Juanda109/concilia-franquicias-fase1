"""F3-INC011: validacion de contratos monetarios diagnosticos."""

from dataclasses import replace

import pytest

from recon360.monetary_operand_contract import (
    build_contracts,
    MonetaryOperandContract,
)


def contracts():
    return {
        c.rule_id: c for c in build_contracts()
    }


def test_tres_contratos():
    assert len(build_contracts()) == 3


def test_g58_es_cantidad():
    item = contracts()["F2-016-02"]

    assert item.formula_cell == "G58"
    assert item.totals_column == "B"
    assert item.totals_unit == "CANTIDAD"
    assert item.status == "CONFLICTO_UNIDAD_OPERANDO"


def test_g60_importe_pendiente():
    item = contracts()["F2-016-05"]

    assert item.formula_cell == "G60"
    assert item.totals_column == "C"
    assert item.status == "PENDIENTE_HOMOLOGACION_MONETARIA"


def test_g69_conflicto_cuenta():
    item = contracts()["F2-016-06"]

    assert item.formula_cell == "G69"
    assert item.host_account_candidate == "299095302"
    assert item.formula_account == "299095301"
    assert item.status == "CONFLICTO_CUENTA_HOST"


def test_ningun_contrato_autorizado():
    assert all(
        not c.operationally_authorized
        for c in build_contracts()
    )


def test_ningun_contrato_certificado():
    assert all(
        not c.certified
        for c in build_contracts()
    )


def test_operandos_no_inventados():
    for item in build_contracts():
        assert item.host_field is None
        assert item.franchise_field is None
        assert item.sign_factor is None
        assert item.tolerance is None


def test_todas_las_reglas_son_cant():
    assert all(
        c.source == "CANT"
        for c in build_contracts()
    )


def test_identificadores_unicos():
    result = build_contracts()

    assert len({c.rule_id for c in result}) == len(result)


def test_contrato_inmutable():
    item = build_contracts()[0]

    with pytest.raises(AttributeError):
        item.status = "APROBADA"


def test_rechaza_cuenta_g58_modificada(monkeypatch, tmp_path):
    import json
    import recon360.monetary_operand_contract as module

    datos = json.loads(
        module.CATALOG.read_text(encoding="utf-8-sig")
    )

    regla = next(
        r for r in datos["reglas"]
        if r["fila"] == 58
    )

    regla["cuenta"] = "999999999"

    temporal = tmp_path / "catalogo.json"
    temporal.write_text(json.dumps(datos), encoding="utf-8")

    monkeypatch.setattr(module, "CATALOG", temporal)

    with pytest.raises(ValueError, match="Cuenta de formula"):
        module.build_contracts()


def test_rechaza_formula_g60_modificada(monkeypatch, tmp_path):
    import json
    import recon360.monetary_operand_contract as module

    datos = json.loads(
        module.CATALOG.read_text(encoding="utf-8-sig")
    )

    regla = next(
        r for r in datos["reglas"]
        if r["fila"] == 60
    )

    regla["formula_G"] = "=FORMULA_NO_RECONOCIDA"

    temporal = tmp_path / "catalogo.json"
    temporal.write_text(json.dumps(datos), encoding="utf-8")

    monkeypatch.setattr(module, "CATALOG", temporal)

    with pytest.raises(ValueError, match="Formula no reconocida"):
        module.build_contracts()


def test_rechaza_fila_g69_duplicada(monkeypatch, tmp_path):
    import json
    from copy import deepcopy
    import recon360.monetary_operand_contract as module

    datos = json.loads(
        module.CATALOG.read_text(encoding="utf-8-sig")
    )

    regla = next(
        r for r in datos["reglas"]
        if r["fila"] == 69
    )

    datos["reglas"].append(deepcopy(regla))

    temporal = tmp_path / "catalogo.json"
    temporal.write_text(json.dumps(datos), encoding="utf-8")

    monkeypatch.setattr(module, "CATALOG", temporal)

    with pytest.raises(ValueError, match="ambigua"):
        module.build_contracts()
