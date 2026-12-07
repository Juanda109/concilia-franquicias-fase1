from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from recon360.rule_authorization import (
    RuleContract,
    validate_rule,
    validate_catalog,
    rule_hash,
    verify_reference,
)


def sample_rule():
    return RuleContract(
        rule_id="TEST-F3-004B",
        version=1,
        status="APROBADA",
        host_source="HA22",
        franchise_source="CAET",
        host_account="TEST-HOST",
        franchise_account="TEST-CANJE",
        host_field="valor_normalizado",
        franchise_field="vl_total",
        sign_factor=Decimal("1"),
        tolerance=Decimal("0.00"),
        currency="COP",
        nature="TEST",
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        approved_by="RESPONSABLE_FICTICIO",
        approval_evidence="EVIDENCIA_FICTICIA",
    )


def test_contrato_valido():
    validate_rule(sample_rule())


def test_hash_determinista():
    r = sample_rule()
    assert rule_hash(r) == rule_hash(r)


def test_importe_modificado_cambia_hash():
    r = sample_rule()
    changed = replace(r, tolerance=Decimal("1.00"))
    assert rule_hash(r) != rule_hash(changed)


def test_version_modificada_cambia_hash():
    r = sample_rule()
    assert rule_hash(r) != rule_hash(replace(r, version=2))


def test_aprobacion_sin_evidencia_rechazada():
    with pytest.raises(ValueError, match="approval_evidence"):
        validate_rule(replace(sample_rule(), approval_evidence=None))


def test_aprobacion_sin_responsable_rechazada():
    with pytest.raises(ValueError, match="approved_by"):
        validate_rule(replace(sample_rule(), approved_by=None))


def test_tolerancia_float_rechazada():
    with pytest.raises(ValueError, match="Decimal"):
        validate_rule(replace(sample_rule(), tolerance=0.01))


def test_tolerancia_negativa_rechazada():
    with pytest.raises(ValueError, match="Tolerancia negativa"):
        validate_rule(
            replace(sample_rule(), tolerance=Decimal("-1"))
        )


def test_version_duplicada_rechazada():
    r = sample_rule()
    with pytest.raises(ValueError, match="duplicadas"):
        validate_catalog([r, r])


def test_versiones_distintas_permitidas():
    r = sample_rule()
    validate_catalog([r, replace(r, version=2)])


def test_referencia_coincidente_no_autoriza():
    r = sample_rule()
    result = verify_reference(r, r, date(2026, 11, 19))
    assert result.matches_reference is True
    assert result.operationally_authorized is False
    assert result.status == "REFERENCIA_COINCIDENTE_NO_AUTORIZADA"


def test_referencia_manipulada():
    r = sample_rule()
    modified = replace(r, sign_factor=Decimal("-1"))
    result = verify_reference(r, modified, date(2026, 11, 19))
    assert result.status == "CONTENIDO_DIFERENTE"
    assert result.operationally_authorized is False


def test_version_inexistente():
    r = sample_rule()
    with pytest.raises(ValueError, match="version"):
        verify_reference(
            r, replace(r, version=99), date(2026, 11, 19)
        )


def test_regla_vencida():
    r = sample_rule()
    result = verify_reference(r, r, date(2027, 1, 1))
    assert result.status == "VENCIDA"
    assert not result.operationally_authorized


def test_regla_propuesta():
    r = replace(sample_rule(), status="PROPUESTA")
    result = verify_reference(r, r, date(2026, 11, 19))
    assert result.status == "NO_APROBADA"
    assert not result.operationally_authorized


def test_vigencia_invertida():
    r = replace(
        sample_rule(),
        effective_to=date(2025, 12, 31),
    )
    with pytest.raises(ValueError, match="Vigencia invertida"):
        validate_rule(r)
