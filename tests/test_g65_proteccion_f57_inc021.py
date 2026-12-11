import pytest

from app.services.fase2.g65_credibanco_inc021 import (
    resolver_g65,
    proteger_referencias_f57,
)

from app.services.fase2.formulas_v43 import evaluar


def diagnostico():
    return resolver_g65([
        (
            2, "MPLS5434",
            "F1-BATCH-007-FIX02",
            "PROCESADO",
            {
                "reporte": "MPLS5434",
                "detalles": [
                    {
                        "codigo_incidencia": "05",
                        "importe": "8290.00",
                        "linea_origen": 7
                    },
                    {
                        "codigo_incidencia": "05",
                        "importe": "8290.00",
                        "linea_origen": 9
                    },
                    {
                        "codigo_incidencia": "25",
                        "importe": "11715.00",
                        "linea_origen": 17
                    }
                ]
            }
        )
    ])


def test_candidato_no_se_propaga():
    g = diagnostico()

    assert g["candidato_batch"] == "4865.00"

    r = proteger_referencias_f57(
        {"I55": "100", "G78": "200"},
        g
    )

    assert "G65" not in r
    assert r["I55"] == "100"
    assert r["G78"] == "200"


@pytest.mark.parametrize(
    "valor",
    ["4865.00", "11715.00", "0", 0, None]
)
def test_referencia_previa_g65_eliminada(valor):
    original = {
        "I55": "100",
        "G78": "200",
        "G65": valor
    }

    r = proteger_referencias_f57(
        original, diagnostico()
    )

    assert "G65" not in r
    assert "G65" in original
    assert original["G65"] == valor


@pytest.mark.parametrize(
    "clave",
    ["g65", "$G$65", " G65 "]
)
def test_variantes_referencia_g65(clave):
    r = proteger_referencias_f57(
        {clave: "4865"},
        diagnostico()
    )

    assert r == {}


def test_f57_permanece_pendiente():
    # Datos sinteticos para verificar dependencias,
    # no para homologar las unidades de TOTALES.
    filas = [
        {
            "A": "017-CANJE RECIBIDO TARJETA CREDITO",
            "B": "100000"
        }
    ]

    referencias = proteger_referencias_f57(
        {
            "I55": "100",
            "G78": "200",
            "G65": "4865"
        },
        diagnostico()
    )

    salida = evaluar(filas, referencias)

    f57 = next(
        x for x in salida["resultados"]
        if x["celda"] == "F57_COMPLETA"
    )

    assert f57["valor"] is None
    assert f57["estado"] == "DEPENDENCIAS_PENDIENTES"
    assert "G65" in f57["faltantes"]
    assert f57["certificado"] is False


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("homologado", True),
        ("certificado", True),
        ("valor_contable", "4865"),
        ("ajuste", "4865"),
        ("cuenta", "299095302"),
        ("celda", "G66"),
    ]
)
def test_diagnostico_no_autorizado(campo, valor):
    g = diagnostico()
    g[campo] = valor

    with pytest.raises(ValueError):
        proteger_referencias_f57({}, g)


def test_sin_evidencia():
    g = resolver_g65([])

    r = proteger_referencias_f57(
        {"G65": "4865", "I55": "100"},
        g
    )

    assert r == {"I55": "100"}
