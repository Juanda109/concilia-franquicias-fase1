from copy import deepcopy

from fastapi import FastAPI
from fastapi.testclient import TestClient

import fase3.api.recon360_diagnostic as api
import recon360.account_diagnosis_inc031 as service


def app_client(authorized=False):
    app = FastAPI()
    app.include_router(api.router)

    if authorized:
        app.dependency_overrides[api.require_recon360_access] = (
            lambda: None
        )

    return TestClient(app)


URL = (
    "/api/recon360/jornadas/6961/"
    "cuentas/259095341/diagnostico?franquicia=VISA"
)


def result():
    return {
        "journey_id": 6961,
        "franchise": "VISA",
        "account": "259095341",
        "report_type": "RECON360_DIAGNOSTICO_CUENTA_INC031",
        "catalog_status":
            "RELACION_DOCUMENTADA_PENDIENTE_VALIDACION_MONETARIA",
        "documentary_evidence": [],
        "direct_link_status":
            "SIN_VINCULO_FRANQUICIA_ACREDITADO",
        "functional_status": "PENDIENTE",
        "agent_status":
            "EVIDENCIA_DOCUMENTAL_DISPONIBLE_VINCULACION_PENDIENTE",
        "evidence": [],
        "evidence_count": 0,
        "journey_source_counts": {"HA22": 1},
        "analysis": None,
        "difference": None,
        "matching_authorized": False,
        "certified": False,
        "operationally_authorized": False,
        "ai_generated": False,
    }


def prepare(monkeypatch, data=None):
    monkeypatch.setattr(
        api,
        "load_journey_sources",
        lambda journey_id: [("HA22", 6174)],
    )

    monkeypatch.setattr(
        service,
        "diagnose_account_journey",
        lambda **kwargs: deepcopy(
            result() if data is None else data
        ),
    )


def test_denegado_por_defecto():
    assert app_client().get(URL).status_code == 403


def test_diagnostico_documental(monkeypatch):
    prepare(monkeypatch)
    response = app_client(True).get(URL)
    assert response.status_code == 200
    body = response.json()
    assert body["agent_status"] == (
        "EVIDENCIA_DOCUMENTAL_DISPONIBLE_VINCULACION_PENDIENTE"
    )
    assert body["certified"] is False
    assert body["ai_generated"] is False


def test_franquicia_invalida(monkeypatch):
    prepare(monkeypatch)
    response = app_client(True).get(
        URL.replace("VISA", "OTRA")
    )
    assert response.status_code == 422


def test_cuenta_invalida(monkeypatch):
    prepare(monkeypatch)
    response = app_client(True).get(
        URL.replace("259095341", "abc")
    )
    assert response.status_code == 422


def test_rechaza_certificacion(monkeypatch):
    data = result()
    data["certified"] = True
    prepare(monkeypatch, data)
    assert app_client(True).get(URL).status_code == 409


def test_rechaza_analisis_inesperado(monkeypatch):
    data = result()
    data["analysis"] = "Respuesta no autorizada"
    prepare(monkeypatch, data)
    assert app_client(True).get(URL).status_code == 409


def test_rechaza_cuenta_inconsistente(monkeypatch):
    data = result()
    data["account"] = "299095109"
    prepare(monkeypatch, data)
    assert app_client(True).get(URL).status_code == 409


def test_error_controlado(monkeypatch):
    monkeypatch.setattr(
        api,
        "load_journey_sources",
        lambda journey_id: (_ for _ in ()).throw(
            ValueError("Detalle interno")
        ),
    )
    response = app_client(True).get(URL)
    assert response.status_code == 409
    assert "Detalle interno" not in response.text
