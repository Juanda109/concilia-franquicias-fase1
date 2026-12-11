import pytest

from app.services.fase2.conexion_formulas_v44 import (
    construir_entradas,
    evaluar_protegido,
    ejecutar,
)

from app.services.fase2.g65_credibanco_inc021 import (
    resolver_g65,
)


CONCEPTO = "017-CANJE RECIBIDO TARJETA CREDITO"


def filas():
    # Valores sinteticos para probar dependencias.
    # B conserva su naturaleza de cantidad.
    return [
        {"A": CONCEPTO, "B": "100"},
        {
            "A": "017-CANJE RECIBIDO TARJETA CREDITO PAGOS",
            "B": "10"
        },
        {
            "A": "017-CANJE RECIBIDO TARJETA CREDITO REVERSION VENTAS 26 VLR. TOTAL",
            "C": "20"
        },
        {
            "A": "017-ORIGINAL REEMBOLSOS CREDITO",
            "C": "30"
        },
        {
            "A": "017-CANJE RECIBIDO TC REVERSION AVANCES 22",
            "B": "40"
        },
        {
            "A": "017-CANJE RECIBIDO TC REVERSION PAGOS 24",
            "B": "50"
        }
    ]


def obtener(resultado, celda):
    return next(
        r for r in resultado["resultados"]
        if r["celda"] == celda
    )


@pytest.mark.parametrize(
    "valor",
    ["4865.00", "11715.00", "0", None]
)
def test_f57_bloqueada(valor):
    referencias = {
        "I55": "100",
        "G78": "200",
        "G65": valor
    }

    r = evaluar_protegido(
        filas(),
        referencias
    )

    f57 = obtener(r, "F57_COMPLETA")

    assert f57["valor"] is None
    assert f57["estado"] == "DEPENDENCIAS_PENDIENTES"
    assert "G65" in f57["faltantes"]
    assert r["certificado"] is False
    assert referencias["G65"] == valor


def test_i57_no_admite_propagacion_indirecta():
    r = evaluar_protegido(
        filas(),
        {
            "I55": "100",
            "G78": "200",
            "G65": "4865",
            "F57_COMPLETA": "999999"
        }
    )

    i57 = obtener(r, "I57")

    assert i57["valor"] is None
    assert i57["estado"] == "DEPENDENCIAS_PENDIENTES"
    assert "F57_COMPLETA" in i57["faltantes"]


def test_sin_diagnostico_batch():
    r = evaluar_protegido(filas())

    p = r["proteccion_g65"]

    assert p["estado"] == "BLOQUEADO_SIN_HOMOLOGACION"
    assert p["estado_evidencia"] == "SIN_EVIDENCIA"
    assert p["valor_contable"] is None
    assert p["homologado"] is False


def test_diagnostico_batch_disponible():
    g = resolver_g65([
        (
            2, "MPLS5434", "v",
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

    assert g["candidato_batch"] == "4865.00"

    r = evaluar_protegido(
        filas(),
        {"G65": g["candidato_batch"]},
        g
    )

    assert obtener(r, "F57_COMPLETA")["valor"] is None
    assert r["proteccion_g65"]["valor_contable"] is None
    assert r["proteccion_g65"]["estado_evidencia"] == (
        "PENDIENTE_HOMOLOGACION"
    )


def test_homologacion_indebida_rechazada():
    g = resolver_g65([])
    g["homologado"] = True

    with pytest.raises(ValueError):
        evaluar_protegido(filas(), {}, g)


def test_referencias_ajenas_preservadas():
    r = evaluar_protegido(
        filas(),
        {"I55": "100", "G78": "200"}
    )

    f57 = obtener(r, "F57_COMPLETA")

    assert f57["faltantes"] == ["G65"]


class CursorSimulado:

    description = [
        ("id_archivo",),
        ("linea_origen",),
        ("tipo",),
        ("cuenta",),
        ("cuentas_comisiones",),
        ("vl_interc",),
        ("vl_total",),
        ("comision_op_exitosas",),
    ]

    def execute(self, sql, parametros):
        assert parametros == (5160,)
        assert "con_canje_detalle" in sql
        assert "SELECT" in sql
        self.consultado = True

    def fetchall(self):
        return [
            (
                1, 7, "05", CONCEPTO,
                None, "8290.00", "8290.00", None
            )
        ]


def test_ejecutar_v44_aplica_proteccion():
    cur = CursorSimulado()

    r = ejecutar(cur, 5160)

    assert cur.consultado
    assert r["id_jornada"] == 5160
    assert r["registros"] == 1
    assert r["certificado"] is False

    calculo = r["calculo"]

    assert calculo["proteccion_g65"]["estado"] == (
        "BLOQUEADO_SIN_HOMOLOGACION"
    )

    assert obtener(calculo, "F57_COMPLETA")["valor"] is None
    assert obtener(calculo, "I57")["valor"] is None

    base = obtener(calculo, "F57")

    assert base["unidad"] == "CANTIDAD_NO_MONETARIA"
    assert base["valor_base"] == "1"
