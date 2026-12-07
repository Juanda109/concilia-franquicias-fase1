import pytest
from fastapi import HTTPException

from fase3.api import recon360_diagnostic as api
from recon360.real_evidence_inc026 import (
    FUNCTIONAL_SOURCES,
    TECHNICAL_ADDITIONAL,
)


def test_visa_internacional_tecnica():
    source = "VISA_SS_INTERNATIONAL"

    assert source in api.ALLOWED_SOURCES
    assert source in TECHNICAL_ADDITIONAL
    assert source not in FUNCTIONAL_SOURCES


def test_cait_excluido():
    assert "CAIT" not in api.ALLOWED_SOURCES


def test_inventario_funcional_base():
    expected = {
        "HA22", "HA26", "HA32",
        "CAET", "CANT", "DEPO",
        "CARTA_COMPENSACION",
        "PMD", "VSS",
    }

    assert api.ALLOWED_SOURCES == (
        expected | {"VISA_SS_INTERNATIONAL"}
    )


def test_fuente_desconocida_rechazada(monkeypatch):
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *args):
            pass

        def fetchall(self):
            return [{
                "source_type": "FUENTE_DESCONOCIDA",
                "file_id": 9999,
            }]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self, **kwargs):
            return Cursor()

    monkeypatch.setattr(
        api,
        "connection",
        lambda: Connection(),
    )

    with pytest.raises(HTTPException) as error:
        api.load_journey_sources(6961)

    assert error.value.status_code == 409
    assert error.value.detail == "Inventario no autorizado"
