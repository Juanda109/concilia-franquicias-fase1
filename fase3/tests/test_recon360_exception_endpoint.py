from fastapi import FastAPI
from fastapi.testclient import TestClient

import fase3.api.recon360_diagnostic as api


def test_acceso_denegado():
    app = FastAPI()
    app.include_router(api.router)

    response = TestClient(app).get(
        "/api/recon360/jornadas/6961/excepciones"
    )

    assert response.status_code == 403


def test_reporte_diagnostico(monkeypatch):
    app = FastAPI()
    app.include_router(api.router)

    app.dependency_overrides[api.require_recon360_access] = (
        lambda: None
    )

    monkeypatch.setattr(
        api,
        "load_journey_sources",
        lambda journey_id: [("HA22", 6174)],
    )

    monkeypatch.setattr(
        api,
        "integrate_journey",
        lambda *args, **kwargs: {
            "journey_id": 6961,
            "certified": False,
            "operationally_authorized": False,
        },
    )

    import recon360.exception_classifier as classifier
    import recon360.exception_report_inc017 as reports

    monkeypatch.setattr(
        classifier,
        "classify_exceptions",
        lambda diagnostic: {"journey_id": 6961},
    )

    monkeypatch.setattr(
        reports,
        "build_exception_report",
        lambda classified: {
            "report_type": "RECON360_REPORTE_EXCEPCIONES",
            "certified": False,
            "operationally_authorized": False,
            "total_host_records": 31,
            "total_groups": 31,
            "exception_counts": {
                "PENDIENTE_MAPEO_FUNCIONAL": 31
            },
            "candidate_counts": {
                "SIN_CANDIDATO_DIAGNOSTICO": 31
            },
            "groups": [],
            "blocked_rules": [],
            "monetary_difference": None,
        },
    )

    response = TestClient(app).get(
        "/api/recon360/jornadas/6961/excepciones"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total_host_records"] == 31
    assert data["certified"] is False
    assert data["operationally_authorized"] is False
    assert "details" not in data


def test_rechaza_resultado_certificado(monkeypatch):
    app = FastAPI()
    app.include_router(api.router)

    app.dependency_overrides[api.require_recon360_access] = (
        lambda: None
    )

    monkeypatch.setattr(
        api,
        "load_journey_sources",
        lambda journey_id: [("HA22", 6174)],
    )

    monkeypatch.setattr(
        api,
        "integrate_journey",
        lambda *args, **kwargs: {
            "certified": True,
            "operationally_authorized": False,
        },
    )

    response = TestClient(app).get(
        "/api/recon360/jornadas/6961/excepciones"
    )

    assert response.status_code == 409
