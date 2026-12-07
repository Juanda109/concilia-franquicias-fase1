"""Pruebas aisladas: sin acceso real a PostgreSQL ni a app.main."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi import HTTPException

from fase3.api import recon360_diagnostic as module


@pytest.fixture
def app():
    instance = FastAPI()
    instance.include_router(module.router)
    return instance


def test_denegado_por_defecto(app, monkeypatch):
    monkeypatch.setattr(module, "load_journey_sources", lambda _: pytest.fail("No debe consultar BD"))
    response = TestClient(app).get("/api/recon360/jornadas/6961/diagnostico")
    assert response.status_code == 403


def test_jornada_invalida(app):
    response = TestClient(app).get("/api/recon360/jornadas/0/diagnostico")
    assert response.status_code in (403, 422)


def test_no_existe_en_app_principal():
    from app.main import app as principal
    assert not any(
        getattr(route, "path", "") == "/api/recon360/jornadas/{journey_id}/diagnostico"
        for route in principal.routes
    )


def test_respuesta_minima_con_autorizacion_simulada(app, monkeypatch):
    app.dependency_overrides[module.require_recon360_access] = lambda: None
    monkeypatch.setattr(module, "load_journey_sources", lambda _: [("HA22", 6174)])
    monkeypatch.setattr(module, "integrate_journey", lambda *args, **kwargs: {
        "certified": False, "operationally_authorized": False,
        "total_records": 1, "host_records": 1,
        "source_summary": [{"source_type": "HA22", "file_id": 6174, "records": 1}],
        "status_counts": {"SIN_EVALUAR": 1},
        "homologations": [{}], "functional_mappings": [{}], "candidates": [],
        "functional_decisions": [{"rule_id": "F2-016-02", "blocking_status": "CONFLICTO_UNIDAD_OPERANDO", "approved": False, "executable": False, "certified": False}],
        "diagnostic_report": {"records": [{"payload": {"secret": "NO_PUBLICAR"}}]},
    })
    response = TestClient(app).get("/api/recon360/jornadas/6961/diagnostico")
    assert response.status_code == 200
    body = response.json()
    assert body["certified"] is False
    assert body["candidate_count"] == 0
    assert "NO_PUBLICAR" not in response.text
    assert "diagnostic_report" not in body


def test_rechaza_estado_certificado(app, monkeypatch):
    app.dependency_overrides[module.require_recon360_access] = lambda: None
    monkeypatch.setattr(module, "load_journey_sources", lambda _: [("HA22", 6174)])
    monkeypatch.setattr(module, "integrate_journey", lambda *args, **kwargs: {
        "certified": True, "operationally_authorized": False,
    })
    assert TestClient(app).get("/api/recon360/jornadas/6961/diagnostico").status_code == 409
