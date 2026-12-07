"""Pruebas del reporte consolidado INC017."""

from copy import deepcopy

import pytest

from recon360.exception_report_inc017 import (
    build_exception_report,
)


def sample():
    return {
        "journey_id": 6961,
        "certified": False,
        "operationally_authorized": False,
        "total_host_exceptions": 1,
        "exception_counts": {
            "PENDIENTE_MAPEO_FUNCIONAL": 1
        },
        "candidate_counts": {
            "SIN_CANDIDATO_DIAGNOSTICO": 1
        },
        "exceptions": [{
            "journey_id": 6961,
            "source_type": "HA22",
            "file_id": 6174,
            "file_version": 1,
            "source_line": 1,
            "account": "299095302",
            "process": "CANJE_ELECTRONICO_CREDITO",
            "reason": "PENDIENTE_MAPEO_FUNCIONAL",
            "candidate_count": 0,
            "candidate_status": "SIN_CANDIDATO_DIAGNOSTICO",
            "certified": False,
        }],
        "blocked_rules": [{
            "rule_id": "F2-016-02",
            "formula_cell": "G58",
            "reason": "REGLA_FUNCIONAL_BLOQUEADA",
            "blocking_status": "CONFLICTO_UNIDAD_OPERANDO",
            "pending_validation": "VALIDAR_OPERANDO_MONETARIO",
            "certified": False,
        }],
    }


def test_reporte_basico():
    result = build_exception_report(sample())
    assert result["total_host_records"] == 1
    assert result["total_groups"] == 1
    assert result["certified"] is False
    assert result["monetary_difference"] is None


def test_trazabilidad():
    result = build_exception_report(sample())
    detail = result["details"][0]
    assert detail["file_id"] == 6174
    assert detail["file_version"] == 1
    assert detail["source_line"] == 1


def test_rechaza_autorizacion():
    data = sample()
    data["operationally_authorized"] = True
    with pytest.raises(PermissionError):
        build_exception_report(data)


def test_rechaza_duplicados():
    data = sample()
    data["exceptions"].append(
        deepcopy(data["exceptions"][0])
    )
    data["total_host_exceptions"] = 2
    with pytest.raises(ValueError, match="duplicado"):
        build_exception_report(data)


def test_rechaza_conteos_inconsistentes():
    data = sample()
    data["exception_counts"] = {}
    with pytest.raises(ValueError, match="Conteo"):
        build_exception_report(data)


def test_rechaza_regla_certificada():
    data = sample()
    data["blocked_rules"][0]["certified"] = True
    with pytest.raises(PermissionError):
        build_exception_report(data)
