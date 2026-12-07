"""F3-INC015: pruebas de decisiones funcionales."""

from dataclasses import replace

import pytest

import recon360.functional_decisions_inc015 as module


def decisions():
    return {d.rule_id: d for d in module.build_decisions()}


def test_tres_decisiones():
    assert len(module.build_decisions()) == 3


def test_g58_conserva_cantidad():
    d = decisions()["F2-016-02"]

    assert d.formula_cell == "G58"
    assert d.decision == "CONSERVAR_CANTIDAD_ORIGINAL"
    assert d.blocking_status == "CONFLICTO_UNIDAD_OPERANDO"
    assert d.source_field is None


def test_g60_conserva_origen():
    d = decisions()["F2-016-05"]

    assert d.formula_cell == "G60"
    assert d.source_field == "vl_interc"
    assert d.pending_validation == "VALIDAR_EQUIVALENCIA_HOST"


def test_g69_conserva_conflicto():
    d = decisions()["F2-016-06"]

    assert d.formula_account == "299095301"
    assert d.host_account_candidate == "299095302"
    assert d.pending_validation == "VALIDAR_CUENTA_CONTABLE"


def test_sin_autorizacion():
    assert all(
        not d.approved and not d.executable and not d.certified
        for d in module.build_decisions()
    )


def test_rechaza_autorizacion_inesperada(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(c, operationally_authorized=True)
        if c.rule_id == "F2-016-02" else c
        for c in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(PermissionError):
        module.build_decisions()


def test_rechaza_cambio_estado(monkeypatch):
    originales = module.build_contracts()
    alterados = [
        replace(c, status="APROBADA")
        if c.rule_id == "F2-016-05" else c
        for c in originales
    ]

    monkeypatch.setattr(
        module, "build_contracts", lambda: alterados
    )

    with pytest.raises(ValueError, match="Estado"):
        module.build_decisions()


def test_rechaza_cuentas_inconsistentes(monkeypatch):
    originales = module.resolve()
    alterados = [
        replace(r, formula_account="999999999")
        if r.rule_id == "F2-016-06" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "resolve", lambda: alterados
    )

    with pytest.raises(ValueError, match="Cuentas"):
        module.build_decisions()


def test_rechaza_resolucion_ejecutable(monkeypatch):
    originales = module.resolve()
    alterados = [
        replace(r, executable=True)
        if r.rule_id == "F2-016-02" else r
        for r in originales
    ]

    monkeypatch.setattr(
        module, "resolve", lambda: alterados
    )

    with pytest.raises(PermissionError):
        module.build_decisions()
