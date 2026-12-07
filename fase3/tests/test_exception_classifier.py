from copy import deepcopy

import pytest

from recon360.exception_classifier import classify_exceptions


def diagnostic():
    return {
        "journey_id": 6961,
        "certified": False,
        "operationally_authorized": False,
        "total_records": 1,
        "diagnostic_report": {
            "certified": False,
            "total_records": 1,
        },
        "functional_mappings": [{
            "journey_id": 6961,
            "host_source": "HA22",
            "host_file_id": 6174,
            "host_file_version": 1,
            "host_line": 1,
            "host_account": "299095302",
            "reconciliation_process": "CANJE_ELECTRONICO_CREDITO",
            "status": "PENDIENTE_MAPEO_FUNCIONAL",
            "certified": False,
        }],
        "candidates": [],
        "functional_decisions": [{
            "rule_id": "F2-016-02",
            "formula_cell": "G58",
            "blocking_status": "CONFLICTO_UNIDAD_OPERANDO",
            "pending_validation": "VALIDAR_OPERANDO_MONETARIO",
            "approved": False,
            "executable": False,
            "certified": False,
        }],
    }


def candidate(line):
    return {
        "journey_id": 6961,
        "host_source": "HA22",
        "host_file_id": 6174,
        "host_line": 1,
        "franchise_file_id": 6183,
        "franchise_line": line,
        "certified": False,
    }


def test_sin_candidato():
    result = classify_exceptions(diagnostic())

    assert result["total_host_exceptions"] == 1
    assert result["candidate_counts"] == {
        "SIN_CANDIDATO_DIAGNOSTICO": 1
    }


def test_candidato_unico():
    data = diagnostic()
    data["candidates"] = [candidate(1)]

    result = classify_exceptions(data)

    assert result["candidate_counts"] == {
        "CANDIDATO_UNICO_NO_CERTIFICADO": 1
    }


def test_candidatos_multiples():
    data = diagnostic()
    data["candidates"] = [
        candidate(1),
        candidate(2),
    ]

    result = classify_exceptions(data)

    assert result["candidate_counts"] == {
        "CANDIDATOS_MULTIPLES": 1
    }


def test_rechaza_mapeo_duplicado():
    data = diagnostic()
    data["functional_mappings"].append(
        deepcopy(data["functional_mappings"][0])
    )

    with pytest.raises(ValueError, match="duplicado"):
        classify_exceptions(data)


def test_rechaza_candidato_certificado():
    data = diagnostic()
    data["candidates"] = [candidate(1)]
    data["candidates"][0]["certified"] = True

    with pytest.raises(PermissionError):
        classify_exceptions(data)


def test_rechaza_regla_autorizada():
    data = diagnostic()
    data["functional_decisions"][0]["approved"] = True

    with pytest.raises(PermissionError):
        classify_exceptions(data)


def test_rechaza_jornada_inconsistente():
    data = diagnostic()
    data["functional_mappings"][0]["journey_id"] = 9999

    with pytest.raises(ValueError, match="Jornada"):
        classify_exceptions(data)


def test_rechaza_estado_funcional_desconocido():
    data = diagnostic()
    data["functional_mappings"][0]["status"] = "CONCILIADO"

    with pytest.raises(ValueError, match="Estado"):
        classify_exceptions(data)


def test_rechaza_informe_certificado():
    data = diagnostic()
    data["diagnostic_report"]["certified"] = True

    with pytest.raises(PermissionError):
        classify_exceptions(data)
