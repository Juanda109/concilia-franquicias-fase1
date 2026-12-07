import pytest

from recon360.account_diagnostic_inc021 import (
    AccountEvidence,
    diagnose_account,
)


def evidence(**changes):
    values = {
        "journey_id": 6961,
        "franchise": "VISA",
        "account": "259095341",
        "franchise_value": "1250000.00",
        "host_source": "HA22",
        "host_value": "1250000.00",
    }
    values.update(changes)
    return AccountEvidence(**values)


def test_igualdad_sin_homologacion():
    result = diagnose_account(evidence())
    assert result["difference"] is None
    assert result["status"] == "PENDIENTE_HOMOLOGACION"
    assert result["certified"] is False


def test_igualdad_homologada_sin_regla():
    result = diagnose_account(evidence(
        host_mapping_authorized=True
    ))
    assert result["difference"] == "0.00"
    assert result["status"] == "COINCIDENCIA_PENDIENTE_VALIDACION"


def test_diferencia_monetaria():
    result = diagnose_account(evidence(
        host_mapping_authorized=True,
        host_value="1200000.00",
    ))
    assert result["difference"] == "50000.00"
    assert result["status"] == "DIFERENCIA_MONETARIA"
    assert result["certified"] is False


def test_conciliacion_acreditada():
    result = diagnose_account(evidence(
        host_mapping_authorized=True,
        reconciliation_rule_authorized=True,
        conditions_verified=True,
        source_reference="EVIDENCIA-TEST",
    ))
    assert result["status"] == "CONCILIADO_VALIDADO"
    assert result["certified"] is True


def test_no_certifica_sin_evidencia():
    result = diagnose_account(evidence(
        host_mapping_authorized=True,
        reconciliation_rule_authorized=True,
        conditions_verified=True,
    ))
    assert result["certified"] is False


def test_no_inventa_ia():
    result = diagnose_account(evidence())
    assert result["ai_generated"] is False


def test_rechaza_importe_invalido():
    with pytest.raises(ValueError):
        diagnose_account(evidence(host_value="NaN"))


def test_rechaza_host_desconocido():
    with pytest.raises(ValueError):
        diagnose_account(evidence(host_source="HA99"))
