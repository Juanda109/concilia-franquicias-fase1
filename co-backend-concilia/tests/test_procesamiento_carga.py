"""El archivo cargado se borra de MinIO al terminar el parseo, en cualquier resultado."""
from contextlib import contextmanager

import pytest
from fastapi import HTTPException

from app.core import procesamiento_carga as pc

LLAVE = "2026-12-15/CAET/4_GOF.MRD0001.F261215.RD001.CAET.TXT"


class RepoFalso:
    llamadas = []

    def __init__(self, conn):
        pass

    def update_state(self, id_archivo, campo, estado, motivo):
        RepoFalso.llamadas.append(("update_state", id_archivo, estado, motivo))

    def marcar_error_si_en_curso(self, id_archivo, motivo):
        RepoFalso.llamadas.append(("marcar_error_si_en_curso", id_archivo, motivo))


@pytest.fixture
def entorno(monkeypatch):
    borradas = []
    RepoFalso.llamadas = []

    @contextmanager
    def sin_bd():
        yield object()

    monkeypatch.setattr(pc, "connection", sin_bd)
    monkeypatch.setattr(pc, "ArchivoRepo", RepoFalso)
    monkeypatch.setattr(pc.minio_client, "eliminar", borradas.append)
    return borradas


def _parseo(monkeypatch, respuesta=None, excepcion=None):
    def falso(*args):
        if excepcion:
            raise excepcion
        return respuesta
    monkeypatch.setattr(pc, "parsear", falso)


def test_procesado_borra_el_archivo(monkeypatch, entorno):
    _parseo(monkeypatch, {"estadoProcesamiento": "Procesado"})
    pc.procesar_en_segundo_plano(4, "CAET", LLAVE, "corr")
    assert entorno == [LLAVE]
    assert RepoFalso.llamadas == []


def test_error_de_registros_marca_error_y_borra(monkeypatch, entorno):
    _parseo(monkeypatch, {"estadoProcesamiento": "Error",
                          "errores": [{"codigo": "VALOR_NO_NUMERICO", "mensaje": "linea 3"}]})
    pc.procesar_en_segundo_plano(4, "CAET", LLAVE, "corr")
    assert entorno == [LLAVE]
    assert RepoFalso.llamadas == [("update_state", 4, "Error", "linea 3")]


def test_error_interno_no_pisa_el_motivo_y_borra(monkeypatch, entorno):
    _parseo(monkeypatch, {"estadoProcesamiento": "Error",
                          "errores": [{"codigo": "ERROR_PROCESAMIENTO", "mensaje": "interno"}]})
    pc.procesar_en_segundo_plano(4, "CAET", LLAVE, "corr")
    assert entorno == [LLAVE]
    assert RepoFalso.llamadas == [("marcar_error_si_en_curso", 4, "interno")]


def test_parseo_no_disponible_marca_error_y_borra(monkeypatch, entorno):
    _parseo(monkeypatch, excepcion=HTTPException(503, "API_PARSEO_NO_DISPONIBLE"))
    pc.procesar_en_segundo_plano(4, "CAET", LLAVE, "corr")
    assert entorno == [LLAVE]
    assert RepoFalso.llamadas == [("update_state", 4, "Error", "API_PARSEO_NO_DISPONIBLE")]


def test_error_inesperado_tambien_borra(monkeypatch, entorno):
    _parseo(monkeypatch, excepcion=ValueError("respuesta no es JSON"))
    with pytest.raises(ValueError):
        pc.procesar_en_segundo_plano(4, "CAET", LLAVE, "corr")
    assert entorno == [LLAVE]


def test_falla_de_minio_al_borrar_no_interrumpe(monkeypatch, entorno, caplog):
    _parseo(monkeypatch, {"estadoProcesamiento": "Procesado"})

    def minio_caido(llave):
        raise ConnectionError("minio no responde")

    monkeypatch.setattr(pc.minio_client, "eliminar", minio_caido)
    pc.procesar_en_segundo_plano(4, "CAET", "2026-12-15/CAET/4_falso\nlinea.txt", "corr")
    assert "No se pudo eliminar" in caplog.text
    assert "falso\nlinea" not in caplog.text
