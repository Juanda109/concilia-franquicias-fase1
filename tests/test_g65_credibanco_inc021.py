import pytest

from app.services.fase2.g65_credibanco_inc021 import (
    resolver_g65,
)


def evidencia(detalles=None, estado="PROCESADO"):
    if detalles is None:
        detalles = [
            {"codigo_incidencia": "05",
             "importe": "8290.00", "linea_origen": 15},
            {"codigo_incidencia": "05",
             "importe": "8290.00", "linea_origen": 16},
            {"codigo_incidencia": "25",
             "importe": "11715.00", "linea_origen": 17},
        ]

    return (
        2, "MPLS5434", "F1-BATCH-007-FIX02", estado,
        {"reporte": "MPLS5434", "detalles": detalles}
    )


def verificar_seguridad(r):
    assert r["valor_contable"] is None
    assert r["homologado"] is False
    assert r["certificado"] is False
    assert r["ajuste"] is None


def test_jornada_5160():
    r = resolver_g65([evidencia()])
    assert r["candidato_batch"] == "4865.00"
    assert r["estado"] == "PENDIENTE_HOMOLOGACION"
    assert r["lineas_origen"] == [15, 16, 17]
    verificar_seguridad(r)


def test_ausente():
    r = resolver_g65([])
    assert r["estado"] == "SIN_EVIDENCIA"
    assert r["candidato_batch"] is None
    verificar_seguridad(r)


def test_ambiguo():
    r = resolver_g65([evidencia(), evidencia()])
    assert r["estado"] == "EVIDENCIA_AMBIGUA"
    assert r["candidato_batch"] is None
    verificar_seguridad(r)


def test_no_procesado():
    r = resolver_g65([evidencia(estado="ERROR")])
    assert r["estado"] == "SIN_RESULTADO_VIGENTE"
    verificar_seguridad(r)


def test_codigo_no_reconocido():
    r = resolver_g65([evidencia([
        {"codigo_incidencia": "99",
         "importe": "100", "linea_origen": 1}
    ])])
    assert r["estado"] == "SIN_CANDIDATO_MONETARIO"
    verificar_seguridad(r)


def test_codigo_06():
    r = resolver_g65([evidencia([
        {"codigo_incidencia": "05",
         "importe": "100", "linea_origen": 1},
        {"codigo_incidencia": "06",
         "importe": "20", "linea_origen": 2},
        {"codigo_incidencia": "25",
         "importe": "30", "linea_origen": 3}
    ])])
    assert r["candidato_batch"] == "50"
    verificar_seguridad(r)


def test_linea_duplicada():
    r = resolver_g65([evidencia([
        {"codigo_incidencia": "05",
         "importe": "100", "linea_origen": 1},
        {"codigo_incidencia": "25",
         "importe": "20", "linea_origen": 1}
    ])])
    assert r["estado"] == "LINEAS_DUPLICADAS"
    assert r["candidato_batch"] is None
    verificar_seguridad(r)


def test_linea_ausente():
    r = resolver_g65([evidencia([
        {"codigo_incidencia": "05",
         "importe": "100"}
    ])])
    assert r["estado"] == "TRAZABILIDAD_INCOMPLETA"
    verificar_seguridad(r)


@pytest.mark.parametrize("importe", ["NaN", "Infinity"])
def test_importe_invalido(importe):
    with pytest.raises(ValueError):
        resolver_g65([evidencia([
            {"codigo_incidencia": "05",
             "importe": importe, "linea_origen": 1}
        ])])


def test_mpls5435_no_sustituye_g65():
    r = resolver_g65([
        (3, "MPLS5435", "v", "PROCESADO", {})
    ])
    assert r["estado"] == "SIN_EVIDENCIA"
    verificar_seguridad(r)
