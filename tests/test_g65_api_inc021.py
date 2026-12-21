from app.api.batch_integrado_v10 import construir


def evidencia():
    return (
        2,
        "MPLS5434",
        "F1-BATCH-007-FIX02",
        "PROCESADO",
        {
            "reporte": "MPLS5434",
            "detalles": [
                {
                    "codigo_incidencia": "05",
                    "importe": "8290.00",
                    "linea_origen": 15
                },
                {
                    "codigo_incidencia": "05",
                    "importe": "8290.00",
                    "linea_origen": 16
                },
                {
                    "codigo_incidencia": "25",
                    "importe": "11715.00",
                    "linea_origen": 17
                }
            ]
        }
    )


def test_g65_integrado_v10():
    movimiento = {
        "estado": "CON_MOVIMIENTOS",
        "neto": "-11715.00"
    }

    host = {
        "196095001830": {
            "HA22": movimiento,
            "HA26": movimiento
        }
    }

    r = construir([evidencia()], host)
    g = r["G65"]

    assert g["candidato_batch"] == "4865.00"
    assert g["valor_contable"] is None
    assert g["homologado"] is False
    assert g["ajuste"] is None
    assert g["certificado"] is False
    assert r["certificado"] is False

    assert g["estado"] == "PENDIENTE_HOMOLOGACION"

    assert len(r["cuentas"][0]["candidatos"]) == 1

    assert set(
        r["cuentas"][0]["candidatos"][0]["fuentes"]
    ) == {"HA22", "HA26"}


def test_g65_api_sin_evidencia():
    r = construir([], {})
    assert r["G65"]["estado"] == "SIN_EVIDENCIA"
    assert r["G65"]["candidato_batch"] is None
    assert r["G65"]["valor_contable"] is None
    assert r["certificado"] is False


def test_g65_api_evidencia_ambigua():
    r = construir([evidencia(), evidencia()], {})
    assert r["G65"]["estado"] == "EVIDENCIA_AMBIGUA"
    assert r["G65"]["candidato_batch"] is None
    assert r["G65"]["valor_contable"] is None


def test_contrato_anterior_preservado():
    r = construir([evidencia()], {})

    assert {
        "certificado", "controles", "cuentas", "G65"
    } <= set(r)

    controles = r["controles"]
    assert [c["reporte"] for c in controles] == [
        "MRLS7801", "MPLS5434", "MPLS5435", "MRLS7802"
    ]
    contraste = controles[3]
    assert contraste["estado"] == "SIN_EVIDENCIA"
    assert contraste["homologado"] is False
    assert contraste["certificado"] is False
    assert contraste["ajuste"] is None
    assert r["certificado"] is False
    assert r["cuentas"] == []
