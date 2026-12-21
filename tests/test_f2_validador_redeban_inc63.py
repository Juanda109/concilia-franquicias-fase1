from decimal import Decimal as D

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.pivot.cache import CacheDefinition, CacheField, CacheSource, SharedItems, WorksheetSource
from openpyxl.pivot.fields import Index, Number, Text
from openpyxl.pivot.record import Record, RecordList
from openpyxl.pivot.table import DataField, FieldItem, Location, PivotField, RowColField, RowColItem, TableDefinition

from app.services.fase2.validador_redeban_inc63 import (
    ErrorINC63, Registro, auditar_plantilla, auditar_registros, importe, verificar_muestra, main,
    _verificar_validador,
)


def reg(nivel, valores, codigo="A", fila=None):
    return Registro("T", codigo, nivel, tuple(D(str(v)) for v in valores), fila)


def test_separacion_fuentes_y_signo():
    r = auditar_registros([reg("1.1", (0, 0, -145250571836))],
                          [reg("1.1", (0, 0, -31282080450))])
    g = r["agrupaciones"][0]
    assert g["diferencia_neto_cache_estructura"] == D(113968491386)
    assert g["neto_estructura_actual"] == D(-145250571836)
    assert g["neto_validador_cache"] == D(-31282080450)
    assert r["certificado"] is False


def test_cambio_nivel_agrupa_cada_fuente_independiente():
    r = auditar_registros([reg("2.1", (10, 20, -10), fila=4)],
                          [reg("1.1", (10, 20, -10))])
    g = {x["nivel"]: x for x in r["agrupaciones"]}
    assert g["1.1"]["neto_estructura_actual"] == 0
    assert g["2.1"]["neto_validador_cache"] == 0
    assert r["filas_nivel_diferente"] == 1
    assert r["filas_monetarias_diferentes"] == 0
    assert r["cambios_nivel_posicionales"][0]["fila_excel"] == 4


def test_clave_duplicada_no_prueba_identidad():
    r = auditar_registros([reg("1.1", (1, 2, 3)), reg("2.1", (1, 2, 3))],
                          [reg("2.1", (1, 2, 3)), reg("1.1", (1, 2, 3))])
    assert r["filas_nivel_diferente"] == 2
    assert all(not x["clave_tipo_codigo_unica_en_ambas"] for x in r["cambios_nivel_posicionales"])


def test_clave_distinta_y_celdas_monetarias():
    r = auditar_registros([reg("1.1", (1, 2, 3), "A")],
                          [reg("2.1", (2, 2, 4), "B")])
    assert r["filas_clave_tipo_codigo_no_coincidente"] == 1
    assert r["filas_monetarias_diferentes"] == 1
    assert r["celdas_monetarias_diferentes"] == 2
    assert r["diferencias_monetarias_posicionales"][0]["columnas_diferentes"] == ["D", "F"]


def test_longitud_distinta_falla():
    with pytest.raises(ErrorINC63, match="Longitudes"):
        auditar_registros([reg("1.1", (1, 2, 3))], [])


@pytest.mark.parametrize("valor", ["123", "#VALUE!", True, float("nan"), float("inf")])
def test_importe_invalido_no_se_convierte_a_cero(valor):
    with pytest.raises(ErrorINC63):
        importe(valor, "prueba")


def test_decimal_y_blanco():
    assert importe(0.1, "prueba") + importe(0.2, "prueba") == D("0.3")
    assert importe(None, "prueba") == 0


def crear_libro(ruta, *, mal_validador=False, formula_sin_cache=False, mal_encabezado=False):
    w = Workbook()
    e = w.active
    e.title = "ESTRUCTURA"
    v = w.create_sheet("VALIDADOR")
    nombres = ["Tipo", "Codigo", "Nivel"] + [f"Campo{i}" for i in range(3, 17)]
    nombres[10:13] = ["Debito", "Credito", "Neto"]
    for i, nombre in enumerate(nombres, 5):
        e.cell(3, i, nombre)
    datos = [("A", "1.1", (12, 20, -8)), ("B", "2.1", (5, 9, -4)), ("C", "2.1", (1, 2, -1))]
    cache_datos = [("A", "1.1", (10, 20, -10)), ("B", "1.1", (5, 9, -4)), ("C", "2.1", (1, 2, -1))]
    for fila, (codigo, nivel, montos) in enumerate(datos, 4):
        e.cell(fila, 4, "299095302")
        e.cell(fila, 5, "T")
        e.cell(fila, 6, codigo)
        e.cell(fila, 7, nivel)
        e.cell(fila, 11, "Operacion")
        for i, monto in enumerate(montos, 15):
            e.cell(fila, i, monto)
    if formula_sin_cache:
        e.cell(4, 15, "=1+11")
    campos = [CacheField(name=n) for n in nombres]
    campos[2].sharedItems = SharedItems(_fields=[Text(v="1.1"), Text(v="2.1")])
    registros = []
    for codigo, nivel, montos in cache_datos:
        valores = [Text(v="T"), Text(v=codigo), Index(v=["1.1", "2.1"].index(nivel))]
        valores += [Text(v="x") for _ in range(7)]
        valores += [Number(v=x) for x in montos]
        valores += [Text(v="x") for _ in range(4)]
        registros.append(Record(_fields=valores))
    cache = CacheDefinition(cacheSource=CacheSource(type="worksheet", worksheetSource=WorksheetSource(sheet="ESTRUCTURA", ref="E3:U6")),
                            cacheFields=campos, recordCount=3)
    cache.records = RecordList(r=registros)
    for i, x in enumerate(["Nivel", "Suma Debito", "Suma Credito", "Suma Neto"], 3):
        v.cell(3, i, x)
    if mal_encabezado:
        v.cell(3, 6, "No corresponde")
    for fila, valores in enumerate([("1.1", 15, 29, -14), ("2.1", 1, 2, -1), ("Total general", 16, 31, -15)], 4):
        for i, valor in enumerate(valores, 3):
            v.cell(fila, i, valor)
    if mal_validador:
        v.cell(4, 6, -99)
    pivote = TableDefinition(name="Principal", cacheId=1, dataCaption="Valores",
                             location=Location(ref="C3:F6", firstHeaderRow=1, firstDataRow=1, firstDataCol=1),
                             pivotFields=[PivotField() for _ in nombres], rowFields=[RowColField(x=2)],
                             colFields=[RowColField(x=-2)],
                             rowItems=[RowColItem(), RowColItem(), RowColItem(t="grand")],
                             dataFields=[DataField(name="Suma " + n, fld=i) for i, n in enumerate(nombres[10:13], 10)])
    # Los indices de rowItems referencian pivotFields, no sharedItems directamente.
    pivote.pivotFields[2].items = [FieldItem(x=0), FieldItem(x=1)]
    pivote.rowItems = [RowColItem(x=[Index(v=0)]), RowColItem(x=[Index(v=1)]),
                       RowColItem(t="grand", x=[Index(v=2)])]
    pivote.cache = cache
    v.add_pivot(pivote)
    w.save(ruta)
    w.close()


def auditar_fixture(ruta):
    return auditar_plantilla(ruta, rango_fuente="E3:U6", rango_pivote="C3:F6")


def test_lectura_xlsx_pivote_real_sintetico(tmp_path):
    ruta = tmp_path / "sintetico.xlsx"
    crear_libro(ruta)
    antes = ruta.read_bytes()
    r = auditar_fixture(ruta)
    assert ruta.read_bytes() == antes
    assert r["registros"] == 3
    assert r["filas_monetarias_diferentes"] == 1
    assert r["celdas_monetarias_diferentes"] == 2
    assert r["filas_nivel_diferente"] == 1
    assert r["cambios_nivel_posicionales"][0]["fila_excel"] == 5
    assert r["control_validador"]["coincidencia_completa"] is True
    assert r["control_validador"]["celdas_comparadas"] == 9
    assert r["fuente"]["formulas_recalculadas"] is False
    assert r["certificado"] is False
    assert verificar_muestra(r)["aprobado"] is False


def test_validador_inconsistente(tmp_path):
    ruta = tmp_path / "inconsistente.xlsx"
    crear_libro(ruta, mal_validador=True)
    r = auditar_fixture(ruta)
    assert r["control_validador"]["coincidencia_completa"] is False
    assert r["control_validador"]["diferencias_cache_validador"] == 1


def test_formula_sin_valor_guardado(tmp_path):
    ruta = tmp_path / "formula.xlsx"
    crear_libro(ruta, formula_sin_cache=True)
    with pytest.raises(ErrorINC63, match="Formula sin valor guardado"):
        auditar_fixture(ruta)


def test_mapeo_de_medidas_no_se_adivina(tmp_path):
    ruta = tmp_path / "encabezado.xlsx"
    crear_libro(ruta, mal_encabezado=True)
    with pytest.raises(ErrorINC63, match="orden de la medida"):
        auditar_fixture(ruta)


def test_cli_no_sobrescribe_libro(tmp_path):
    ruta = tmp_path / "sintetico.xlsx"
    crear_libro(ruta)
    antes = ruta.read_bytes()
    with pytest.raises(SystemExit):
        main(["--plantilla", str(ruta), "--salida", str(ruta)])
    assert ruta.read_bytes() == antes


def _serializar_formula(ruta, coordenada, tipo, valor, *, incluir_v=True):
    """Simula las representaciones OOXML sin abrir ni recalcular Excel."""
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    temporal = ruta.with_suffix(".tmp")
    with ZipFile(ruta) as original, ZipFile(temporal, "w") as nuevo:
        for info in original.infolist():
            contenido = original.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                raiz = ET.fromstring(contenido)
                celda = next(c for c in raiz.iter(ns + "c") if c.get("r") == coordenada)
                for hijo in list(celda):
                    celda.remove(hijo)
                if tipo is None:
                    celda.attrib.pop("t", None)
                else:
                    celda.set("t", tipo)
                ET.SubElement(celda, ns + "f").text = 'IF(1=1,"",1)' if tipo == "str" else "1+11"
                if incluir_v:
                    ET.SubElement(celda, ns + "v").text = valor
                contenido = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
            nuevo.writestr(info, contenido)
    temporal.replace(ruta)


def test_fix01_nivel_formula_textual_vacia(tmp_path):
    ruta = tmp_path / "nivel_vacio.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "G4", "str", None)
    antes = ruta.read_bytes()
    r = auditar_fixture(ruta)
    assert ruta.read_bytes() == antes
    assert r["fuente"]["formulas_vacias_guardadas"] == 1
    assert r["fuente"]["detalle_formulas_vacias_guardadas"] == [{
        "celda": "ESTRUCTURA!G4", "campo": "Nivel", "tipo_xml": "str",
        "elemento_v_presente": True, "elemento_v_vacio": True,
    }]
    assert r["filas_nivel_diferente"] == 2
    cambio = r["cambios_nivel_posicionales"][0]
    assert cambio["nivel_estructura"] is None
    assert cambio["nivel_cache"] == "1.1"
    g = next(g for g in r["agrupaciones"] if g["nivel"] is None)
    assert g["neto_estructura_actual"] == D(-8)
    assert not g["presente_cache"]
    assert r["control_validador"]["coincidencia_completa"] is True
    assert r["certificado"] is False


def test_fix01_medida_formula_textual_vacia(tmp_path):
    ruta = tmp_path / "importe_vacio.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "O4", "str", None)
    r = auditar_fixture(ruta)
    assert r["fuente"]["formulas_vacias_guardadas"] == 1
    g = next(g for g in r["agrupaciones"] if g["nivel"] == "1.1")
    assert g["estructura_actual"]["D"] == D(0)
    assert g["validador_cache"]["D"] == D(15)
    assert r["certificado"] is False


@pytest.mark.parametrize("tipo,incluir_v", [("n", True), (None, True), ("str", False), ("n", False)])
def test_fix01_nivel_formula_sin_cache_rechazado(tmp_path, tipo, incluir_v):
    ruta = tmp_path / "sin_cache.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "G4", tipo, None, incluir_v=incluir_v)
    antes = ruta.read_bytes()
    with pytest.raises(ErrorINC63, match=r"Formula sin valor guardado: 1 celdas.*ESTRUCTURA!G4"):
        auditar_fixture(ruta)
    assert ruta.read_bytes() == antes


def test_fix01_informa_varias_formulas_sin_cache(tmp_path):
    ruta = tmp_path / "varias.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "G4", "n", None)
    _serializar_formula(ruta, "O5", "str", None, incluir_v=False)
    with pytest.raises(ErrorINC63, match=r"2 celdas.*G4.*O5"):
        auditar_fixture(ruta)


def test_fix01_formula_con_valor_numerico_guardado(tmp_path):
    ruta = tmp_path / "numerica.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "O4", "n", "12")
    r = auditar_fixture(ruta)
    assert r["fuente"]["formulas_vacias_guardadas"] == 0
    assert r["filas_monetarias_diferentes"] == 1
    assert r["celdas_monetarias_diferentes"] == 2


def test_fix01_formula_con_error_guardado(tmp_path):
    ruta = tmp_path / "error.xlsx"
    crear_libro(ruta)
    _serializar_formula(ruta, "G4", "e", "#N/A")
    with pytest.raises(ErrorINC63, match=r"Error Excel en ESTRUCTURA!G4"):
        auditar_fixture(ruta)


# FIX02: reproducir metadatos y etiquetas localizadas de la evidencia real.
NIVELES_FIX02 = ["", "1.1", "1.2", "2.1", "2.2", "3.1", "4.1", "5.1", "6.1", "6.2", "7.1", "9.1", "999"]
FILAS_VACIAS_FIX02 = {1618, 1619, 2665, 2666}


def crear_muestra_fix02(ruta):
    """Fixture sintetico con controles observados; no es la plantilla bancaria."""
    w = Workbook()
    e = w.active
    e.title = "ESTRUCTURA"
    v = w.create_sheet("VALIDADOR")
    nombres = ["Tipo", "Codigo", "Nivel"] + [f"Campo{i}" for i in range(3, 17)]
    nombres[10:13] = ["Debito", "Credito", "Neto"]
    for i, nombre in enumerate(nombres, 5):
        e.cell(3, i, nombre)
    campos = [CacheField(name=n) for n in nombres]
    campos[2].sharedItems = SharedItems(_fields=[Text(v=n) for n in NIVELES_FIX02])
    registros = []
    totales = {n: [0, 0, 0] for n in NIVELES_FIX02}
    for fila in range(4, 3246):
        nivel = "" if fila in FILAS_VACIAS_FIX02 else "1.1" if fila < 454 else NIVELES_FIX02[1 + fila % 12]
        actual, previo = (0, 0, 0), (0, 0, 0)
        if fila == 4:
            actual = (0, 0, -145250571836)
            previo = (1, 1, -31282080450 - 449)
        elif fila < 454:
            previo = (1, int(fila in (5, 6)), 1)
        e.cell(fila, 5, "T")
        e.cell(fila, 6, str(fila))
        e.cell(fila, 7, nivel if nivel else '=IF(1=1,"",1)')
        for i, monto in enumerate(actual, 15):
            e.cell(fila, i, monto)
        valores = [Text(v="T"), Text(v=str(fila)), Index(v=NIVELES_FIX02.index(nivel))]
        valores += [Text(v="x") for _ in range(7)]
        valores += [Number(v=x) for x in previo]
        valores += [Text(v="x") for _ in range(4)]
        registros.append(Record(_fields=valores))
        for i, monto in enumerate(previo):
            totales[nivel][i] += monto
    cache = CacheDefinition(cacheSource=CacheSource(type="worksheet", worksheetSource=WorksheetSource(sheet="ESTRUCTURA", ref="E3:U3245")),
                            cacheFields=campos, recordCount=3242)
    cache.records = RecordList(r=registros)
    for i, x in enumerate(["Nivel", "Suma Debito", "Suma Credito", "Suma Neto"], 3):
        v.cell(3, i, x)
    for fila, nivel in enumerate(NIVELES_FIX02, 4):
        v.cell(fila, 3, nivel or "(vac\u00edo)")
        for i, monto in enumerate(totales[nivel], 4):
            v.cell(fila, i, monto)
    v.cell(17, 3, "Total Resultado")
    for i in range(3):
        v.cell(17, 4+i, sum(t[i] for t in totales.values()))
    pivote = TableDefinition(name="Principal", cacheId=1, dataCaption="Valores",
                             location=Location(ref="C3:F17", firstHeaderRow=1, firstDataRow=1, firstDataCol=1),
                             pivotFields=[PivotField() for _ in nombres], rowFields=[RowColField(x=2)],
                             colFields=[RowColField(x=-2)],
                             rowItems=[RowColItem(x=[Index(v=i)]) for i in range(13)] +
                                      [RowColItem(t="grand", x=[Index(v=13)])],
                             dataFields=[DataField(name="Suma " + n, fld=i) for i, n in enumerate(nombres[10:13], 10)])
    pivote.pivotFields[2].items = [FieldItem(x=i) for i in range(13)]
    pivote.cache = cache
    v.add_pivot(pivote)
    w.save(ruta)
    w.close()
    for fila in FILAS_VACIAS_FIX02:
        _serializar_formula(ruta, f"G{fila}", "str", None)


@pytest.fixture(scope="module")
def muestra_fix02(tmp_path_factory):
    ruta = tmp_path_factory.mktemp("inc63_fix02") / "sintetico_3242.xlsx"
    crear_muestra_fix02(ruta)
    return ruta


def test_fix02_muestra_completa_sintetica(muestra_fix02):
    antes = muestra_fix02.read_bytes()
    r = auditar_plantilla(muestra_fix02)
    assert muestra_fix02.read_bytes() == antes
    assert r["filas_nivel_diferente"] == 0
    assert r["filas_nivel_diferente_criterio_anterior"] == 4
    assert r["filas_diferencia_representacion_nivel"] == 4
    assert {x["fila_excel"] for x in r["diferencias_nivel_representacion"]} == FILAS_VACIAS_FIX02
    assert all(x["nivel_estructura_original"] is None and x["nivel_cache_original"] == ""
               for x in r["diferencias_nivel_representacion"])
    control = r["control_validador"]
    assert control["celdas_comparadas"] == control["celdas_esperadas"] == 42
    assert control["diferencias_cache_validador"] == 0
    assert control["coincidencia_completa"] is True
    assert control["mapeo_filas"][0] == {"fila_validador": 4, "etiqueta": "(vac\u00edo)", "tipo_item": "data",
                                          "nivel": None, "nivel_cache_original": "", "indice_item_nivel": 0,
                                          "indice_shared_item": 0}
    assert verificar_muestra(r) == {"aprobado": True, "errores": []}
    assert r["certificado"] is False


@pytest.fixture(scope="module")
def resultado_fix02(muestra_fix02):
    return auditar_plantilla(muestra_fix02)


@pytest.fixture
def control_fix02(muestra_fix02, resultado_fix02):
    # Reusar la evidencia de grupos, pero alterar solo la hoja en memoria.
    r = resultado_fix02
    w = load_workbook(muestra_fix02, data_only=True, keep_links=False)
    try:
        v = w["VALIDADOR"]
        yield v, v._pivots[0], r["agrupaciones"]
    finally:
        w.close()


def test_fix02_blanco_con_diferencia_monetaria_no_se_oculta(control_fix02):
    v, p, grupos = control_fix02
    v["F4"] = 1
    r = _verificar_validador(v, p, "C3:F17", grupos)
    assert r["celdas_comparadas"] == 42
    assert r["diferencias_cache_validador"] == 1
    assert r["detalle_diferencias"][0]["fila_validador"] == 4
    assert r["coincidencia_completa"] is False


def test_fix02_blanco_sin_importe_no_se_imputa(control_fix02):
    v, p, grupos = control_fix02
    v["D4"] = None
    r = _verificar_validador(v, p, "C3:F17", grupos)
    assert r["celdas_comparadas"] == 41
    assert r["detalle_diferencias"][0]["motivo"] == "SIN_VALOR_ALMACENADO"
    assert r["coincidencia_completa"] is False


def test_fix02_etiqueta_blanco_no_puede_ocultar_nivel_real(control_fix02):
    v, p, grupos = control_fix02
    v["C5"] = "(vac\u00edo)"
    r = _verificar_validador(v, p, "C3:F17", grupos)
    assert r["filas_sin_mapear"][0]["motivo"] == "ETIQUETA_NO_COINCIDE_CON_METADATA"
    assert r["niveles_no_encontrados"] == ["1.1"]
    assert r["coincidencia_completa"] is False


def test_fix02_indices_pivotfields_no_son_indices_shareditems(control_fix02):
    v, p, grupos = control_fix02
    # Intercambiar items y ajustar referencias rowItems: resultado identico.
    p.pivotFields[2].items[0].x, p.pivotFields[2].items[1].x = 1, 0
    p.rowItems[0].x[0].v, p.rowItems[1].x[0].v = 1, 0
    r = _verificar_validador(v, p, "C3:F17", grupos)
    assert r["mapeo_filas"][0]["indice_item_nivel"] == 1
    assert r["mapeo_filas"][0]["indice_shared_item"] == 0
    assert r["coincidencia_completa"] is True


def test_fix02_indice_invalido_bloquea(control_fix02):
    v, p, grupos = control_fix02
    p.rowItems[0].x[0].v = 99
    with pytest.raises(ErrorINC63, match="Indice de item"):
        _verificar_validador(v, p, "C3:F17", grupos)


def test_fix02_total_no_se_omite(control_fix02):
    v, p, grupos = control_fix02
    v["F17"].value += 1
    r = _verificar_validador(v, p, "C3:F17", grupos)
    assert r["detalle_diferencias"][0]["fila_validador"] == 17
    assert r["coincidencia_completa"] is False


def test_fix02_no_aprueba_cambios_reales_ni_representaciones_ausentes(resultado_fix02):
    r = dict(resultado_fix02)
    r["filas_nivel_diferente"] = 1
    r["diferencias_nivel_representacion"] = []
    control = verificar_muestra(r)
    assert control["aprobado"] is False
    assert any("filas_nivel_diferente" in e for e in control["errores"])
    assert any("representaciones" in e for e in control["errores"])


def test_fix02_representacion_y_cambio_real_son_independientes():
    a = Registro("T", "A", None, (D(0),)*3, fila=4, nivel_original=None)
    b = Registro("T", "A", None, (D(0),)*3, nivel_original="")
    r = auditar_registros([a, reg("2.1", (1,2,3), "B")], [b, reg("1.1", (1,2,3), "B")])
    assert r["filas_nivel_diferente"] == 1
    assert r["filas_diferencia_representacion_nivel"] == 1
    assert r["filas_nivel_diferente_criterio_anterior"] == 2
    assert r["certificado"] is False
