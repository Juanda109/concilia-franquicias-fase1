from datetime import date, datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.core.soportes_carga_masiva import (
    PLANTILLA, _ordenar_pmd, fecha_pmd, generar_soportes, nombre_descarga)
from app.repositories.soportes import lineas_visa

FECHA = date(2026, 12, 10)


def _pmd(nivel, producto="PRODUCTO", **valores):
    base = {k: 0 for k in ("debito_cantidad", "debito_valor", "debito_comision_intercambio",
                           "debito_comision_admin", "debito_neto", "credito_cantidad", "credito_valor",
                           "credito_comision_intercambio", "credito_comision_admin", "credito_neto", "total")}
    base.update(valores)
    return {"producto_servicio": producto, "nivel": nivel, **base}


@pytest.fixture(scope="module")
def plantilla():
    return load_workbook(PLANTILLA)


def _generar(**kw):
    datos = dict(fecha_contable=FECHA, filas_plantilla=[], filas_pmd=[], nombre_pmd=None)
    datos.update(kw)
    contenido, resumen = generar_soportes(**datos)
    return load_workbook(BytesIO(contenido)), resumen


def test_plantilla_sin_importes_ni_fechas(plantilla):
    visa, pmd, est = plantilla["VISA"], plantilla["PMD"], plantilla["ESTRUCTURA"]
    assert plantilla.sheetnames == ["VISA", "PMD", "ESTRUCTURA"]
    assert visa["E2"].value is None and pmd["B1"].value is None and est["M2"].value is None
    assert all(visa.cell(r, c).value is None for r in range(4, visa.max_row + 1) for c in (6, 7))
    assert all(pmd.cell(r, c).value is None for r in range(4, pmd.max_row + 1) for c in range(4, 15))
    assert all(est.cell(r, c).value is None for r in range(4, 3259) for c in (14, 15, 16, 17, 18, 29))
    formulas = [c.coordinate for ws in plantilla for row in ws.iter_rows(max_col=40) for c in row
                if isinstance(c.value, str) and c.value.startswith("=")]
    assert formulas == []


def test_fechas_y_ref_contable():
    libro, _ = _generar(nombre_pmd="PMDGeneralEntidad20261209.xls")
    visa, pmd, est = libro["VISA"], libro["PMD"], libro["ESTRUCTURA"]
    assert visa["E2"].value == "101226"
    assert pmd["B1"].value == "09/12/2026 - 09/12/2026"
    assert est["M2"].value == "101226" and est["N2"].value == datetime(2026, 12, 10)
    assert est["M4"].value == "101226" and est["AB4"].value == "101226"
    assert est["M5"].value == "75101226" and est["AB5"].value == "75101226"
    assert not any("[FECHA]" in str(est.cell(r, c).value) for r in range(4, 3259) for c in (13, 28))
    assert visa["B1"].comment is not None


def test_estructura_busca_en_pmd_por_codigo():
    libro, resumen = _generar(filas_pmd=[
        _pmd("1.1.1.10.102", "COMPRA (CREDIBANCO)", debito_cantidad=5, debito_valor=1000,
             credito_cantidad=7, credito_valor=400, total=600),
    ])
    est, pmd = libro["ESTRUCTURA"], libro["PMD"]
    assert est["F8"].value == "1.1.1.10.102"
    assert [est.cell(8, c).value for c in (14, 15, 16, 17, 18, 29)] == [1000, -400, 600, 5, 7, 600]
    assert est["N4"].value is None  # sin dato PMD queda en blanco, como el ejemplo
    fila = next(r for r in range(4, pmd.max_row + 1) if str(pmd.cell(r, 3).value).strip() == "1.1.1.10.102")
    assert pmd.cell(fila, 5).value == 1000 and pmd.cell(fila, 14).value == 600
    assert resumen["estructura"]["filas_con_pmd"] >= 1


def test_pmd_inserta_niveles_nuevos_en_orden():
    plantilla = [("A", "1"), ("B", "1.1"), ("C", "1.2")]
    filas = [_pmd("1"), _pmd("1.0.9", "NUEVO"), _pmd("1.2")]
    orden = _ordenar_pmd(plantilla, filas)
    assert [n for _, n, _ in orden] == ["1", "1.0.9", "1.1", "1.2"]
    assert orden[2][2] is None and orden[3][2] is filas[2]


def test_pmd_nivel_ausente_se_agrega_a_la_hoja(plantilla):
    filas_antes = plantilla["PMD"].max_row
    libro, resumen = _generar(filas_pmd=[_pmd("9.9.9.9.9999", "NIVEL NUEVO", debito_valor=5, total=5)])
    pmd = libro["PMD"]
    assert resumen["pmd"]["insertadas"] == 1 and pmd.max_row == filas_antes + 1
    fila = next(r for r in range(4, pmd.max_row + 1) if pmd.cell(r, 3).value == "9.9.9.9.9999")
    assert pmd.cell(fila, 2).value == "NIVEL NUEVO" and pmd.cell(fila, 5).value == 5


def test_visa_por_cuenta_y_concepto_en_orden():
    concepto = "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"
    libro, resumen = _generar(filas_plantilla=[
        {"fila": 6, "cuenta": "299095107", "concepto": "017- PAGOS EFECTUADOS CENTRO 0", "debito": "12.5", "credito": None},
        {"fila": 16, "cuenta": "196095001859", "concepto": concepto, "debito": None, "credito": "1"},
        {"fila": 17, "cuenta": "196095001859", "concepto": concepto, "debito": None, "credito": "2"},
        {"fila": 999, "cuenta": "000", "concepto": "NO EXISTE", "debito": "1", "credito": None},
    ])
    visa = libro["VISA"]
    assert visa["B6"].value in (299095107, "299095107") and visa["F6"].value == pytest.approx(12.5) and visa["G6"].value is None
    assert visa["G16"].value == 1 and visa["G17"].value == 2
    assert resumen["visa"] == {"ubicadas": 3, "sin_ubicar": [999]}


def test_lineas_visa_compensacion_y_digitados():
    filas = [{"fila": 6, "cuenta": "299095107", "concepto": "X", "debito": "1", "credito": None, "fuente": "CAI160"}]
    capturas = [{"fila": 4, "lado": "C", "valor": "10"}, {"fila": 4, "lado": "D", "valor": "3"},
                {"fila": 6, "lado": "D", "valor": "99"}, {"fila": 18, "lado": "R", "valor": "251126"}]
    lineas = {x["fila"]: x for x in lineas_visa(filas, capturas, "-42.5")}
    assert lineas[4]["debito"] == "3" and lineas[4]["credito"] == "10" and lineas[4]["cuenta"] == "196095001035"
    assert lineas[5]["debito"] == "-42.5" and lineas[5]["fuente"] == "VISA"
    assert lineas[6]["debito"] == "1"  # lo calculado manda sobre lo digitado
    assert 18 not in lineas  # REFE no es importe


def test_fecha_pmd_y_nombre():
    assert fecha_pmd("PMDGeneralEntidad20261209.xls", FECHA) == date(2026, 12, 9)
    assert fecha_pmd("PMDGeneralEntidad261209 (1).xlsx", FECHA) == date(2026, 12, 9)
    assert fecha_pmd(None, FECHA) == FECHA
    assert nombre_descarga(FECHA) == "SOPORTES_CARGA_MASIVA_20261210.xlsx"
