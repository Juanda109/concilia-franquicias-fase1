"""F3-INC012: pruebas del diagnostico monetario."""

from dataclasses import replace

import pytest

import recon360.monetary_resolution_inc012 as module


def contracts():
    return {r.rule_id: r for r in module.resolve()}


def test_tres_resoluciones():
    assert len(module.resolve()) == 3


def test_g58_cantidad_no_monetaria():
    r = contracts()["F2-016-02"]

    assert r.formula_cell == "G58"
    assert r.source_field is None
    assert r.source_unit == "CANTIDAD"
    assert r.status == "CONFLICTO_UNIDAD_OPERANDO"


def test_g60_origen_intercambio():
    r = contracts()["F2-016-05"]

    assert r.source_field == "vl_interc"
    assert r.status == "PENDIENTE_HOMOLOGACION_MONETARIA"


def test_g69_conflicto_cuenta():
    r = contracts()["F2-016-06"]

    assert r.host_account_candidate == "299095302"
    assert r.formula_account == "299095301"
    assert r.status == "CONFLICTO_CUENTA_HOST"


def test_nunca_ejecuta():
    assert all(not r.executable for r in module.resolve())


def test_nunca_certifica():
    assert all(not r.certified for r in module.resolve())


def test_rechaza_autorizacion_inesperada(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(r, operationally_authorized=True)
        if r.rule_id == "F2-016-02" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(PermissionError):
        module.resolve()


def test_rechaza_operando_host_inventado(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(r, host_field="normalized_value")
        if r.rule_id == "F2-016-05" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(ValueError, match="Operandos"):
        module.resolve()


def test_rechaza_cambio_unidad_g58(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(r, totals_unit="IMPORTE")
        if r.rule_id == "F2-016-02" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(ValueError, match="alterado"):
        module.resolve()


def test_rechaza_desaparicion_conflicto_g69(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(r, host_account_candidate="299095301")
        if r.rule_id == "F2-016-06" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(ValueError, match="Conflicto"):
        module.resolve()
