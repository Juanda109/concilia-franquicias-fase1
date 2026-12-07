"""G65 desde MPLS5434, control MRLS7801, estado con rechazos y cobertura de carga."""
from app.core.cierre_credibanco_v67 import construir_cierre
from app.core.rechazos_batch import (
    calcular_g65, codigo_incidencia, control_pmrd8000, controlar_cobertura, estado_con_rechazos,
)
from decimal import Decimal

FECHA = "2026-11-30"
TODOS = ("HA22", "HA26", "HA32")


def inc(codigo, importe, linea=1):
    return {"codigo_incidencia": codigo, "importe": importe, "numero_linea": linea}


def host(fuente, neto, cuenta="196095001830", centro="0017"):
    return {"cuenta": cuenta, "centro": centro, "fuente": fuente, "cantidad": 1,
            "neto_debe_menos_haber": neto}


# --- G65 -------------------------------------------------------------------

def test_g65_muestra_real_jornada_149():
    # Archivo 1051: dos 05 de 8290 y un 25 de 11715 -> 16580 - 11715.
    r = calcular_g65([inc("05", "8290.0000", 7), inc("05", "8290.0000", 9), inc("25", "11715.0000", 17)],
                     id_archivo=1051, movimientos_host=[], fuentes_host_procesadas=())
    assert r["valor"] == "4865.0000"
    assert r["estado"] == "CANDIDATO_PENDIENTE_HOMOLOGACION"
    assert r["suma_en_plantilla"] is False and r["homologado"] is False
    assert [c["codigo"] for c in r["por_codigo"]] == ["05", "25"]
    assert r["lineas_origen"] == [7, 9, 17]


def test_g65_usa_valor_absoluto_y_06_resta():
    r = calcular_g65([inc("05", "-100"), inc("06", "30"), inc("25", "-20")], id_archivo=1,
                     movimientos_host=[], fuentes_host_procesadas=())
    assert Decimal(r["valor"]) == 50


def test_g65_codigo_sin_regla_no_se_adivina():
    r = calcular_g65([inc("05", "10"), inc("07", "5")], id_archivo=1, movimientos_host=[],
                     fuentes_host_procesadas=())
    assert r["estado"] == "CODIGOS_SIN_REGLA" and r["valor"] is None and r["detalle"] == ["07"]


def test_g65_sin_archivo_es_faltante_no_cero():
    r = calcular_g65(None, id_archivo=None, movimientos_host=[], fuentes_host_procesadas=TODOS)
    assert r["estado"] == "INSUMO_PMPD1322_FALTANTE" and r["valor"] is None


def test_g65_compara_cada_fuente_host_por_separado():
    r = calcular_g65([inc("05", "180")], id_archivo=1,
                     movimientos_host=[host("HA22", "180"), host("HA26", "90"), host("HA26", "90", centro="0001")],
                     fuentes_host_procesadas=("HA22", "HA26"))
    por = {h["fuente"]: h for h in r["host"]}
    assert por["HA22"]["estado"] == "CONCILIO_CON_DIFERENCIA" and por["HA22"]["diferencia"] == "0"
    # Los centros de una misma fuente si se suman; las fuentes no.
    assert por["HA26"]["neto_host"] == "180" and por["HA26"]["estado"] == "CONCILIO_CON_DIFERENCIA"
    assert por["HA32"]["estado"] == "INSUMO_FALTANTE"


def test_g65_host_incompleto_no_compara():
    r = calcular_g65([inc("05", "1")], id_archivo=1, movimientos_host=[host("HA22", None)],
                     fuentes_host_procesadas=TODOS)
    assert {h["fuente"]: h["estado"] for h in r["host"]}["HA22"] == "DATO_INCOMPLETO"


def test_codigo_incidencia_normaliza():
    assert codigo_incidencia("5") == codigo_incidencia(" 05 ") == "05"


# --- Estado con rechazos (criterios_v27) -------------------------------------

def test_estado_con_rechazos_tabla_del_usuario():
    D = Decimal
    assert estado_con_rechazos(D(1260), D(1260), D(0)) == "CONCILIADO"           # 299095302
    assert estado_con_rechazos(D(1260), D(1440), D(180)) == "CONCILIO_CON_DIFERENCIA"  # 299095408
    assert estado_con_rechazos(D(1440), D(1530), D(0)) == "NO_CONCILIA"          # 299095409
    assert estado_con_rechazos(D(0), D(2790), None) == "NO_CONCILIA"             # 196095001830
    assert estado_con_rechazos(None, D(1), D(1)) == "SIN_INFORMACION"


# --- MRLS7801 ----------------------------------------------------------------

def fila8000(seccion, detalle, total, descuento="0", intercambio=None, registros=None):
    return {"seccion": seccion, "detalle": detalle, "numero_registros": registros,
            "valor_operaciones": total, "valor_propinas": "0", "valor_iva": "0", "valor_total": total,
            "valor_descuento": descuento, "valor_intercambio": total if intercambio is None else intercambio}


def test_pmrd8000_muestra_real_cuadra():
    # Archivo 1052, EMISOR TC: 4698079 - 23109 - 4674970 = 0 (TOTAL con signo contrario).
    r = control_pmrd8000([
        fila8000("EMISOR TC", "DEVOLUCION VENTAS", "4698079", "23109", "4674970", 7),
        fila8000("EMISOR TC", "TOTAL", "-4698079", "-23109", "-4674970"),
        fila8000("ADQUIRIENTE AMERICAN", "TOTAL", "0"),
    ], id_archivo=1052)
    assert r["estado"] == "CUADRA"
    tc = next(s for s in r["secciones"] if s["seccion"] == "EMISOR TC")
    assert tc["total_menos_descuento_menos_intercambio"] == "0" and tc["registros"] == 7


def test_pmrd8000_descuadre_por_neto_y_por_conceptos():
    r = control_pmrd8000([
        fila8000("EMISOR TD", "DEVOLUCION VENTAS", "100", "0", "90"),
        fila8000("EMISOR TD", "TOTAL", "-100", "0", "-90"),
        fila8000("EMISOR TC", "DEVOLUCION VENTAS", "50"),
        fila8000("EMISOR TC", "TOTAL", "-60"),
    ], id_archivo=1)
    por = {s["seccion"]: s for s in r["secciones"]}
    assert r["estado"] == "DESCUADRE"
    assert por["EMISOR TD"]["total_menos_descuento_menos_intercambio"] == "-10"
    assert {d["campo"] for d in por["EMISOR TC"]["descuadres_conceptos"]} >= {"valor_total"}


def test_pmrd8000_sin_total_y_faltante():
    assert control_pmrd8000([fila8000("X", "PAGOS", "1")], id_archivo=1)["secciones"][0]["estado"] == "SIN_TOTAL"
    assert control_pmrd8000(None, id_archivo=None)["estado"] == "INSUMO_PMRD8000_FALTANTE"


# --- Cobertura ---------------------------------------------------------------

def test_cobertura_detecta_carga_incompleta_y_duplicada():
    r = controlar_cobertura([
        {"insumo": "CAET", "id_archivo": 1, "declarados": 10, "persistidos": 10},
        {"insumo": "CANT", "id_archivo": 2, "declarados": 10, "persistidos": 7},
        {"insumo": "DEPO", "id_archivo": 3, "declarados": 5, "persistidos": 10},
        {"insumo": "HA22", "id_archivo": 4, "declarados": None, "persistidos": 0},
    ])
    assert r["completa"] is False and r["insumos_incompletos"] == ["CANT", "DEPO", "HA22"]


def metadata():
    return [dict(tipo_archivo=t, id_archivo=i + 1, fecha_contable=FECHA, estado_archivo="PROCESADO",
                 estado_insumo="PROCESADO")
            for i, t in enumerate(("CAET", "CANT", "DEPO", "CARTA_COMPENSACION", "HA22", "HA26", "HA32"))]


def cierre(**kw):
    return construir_cierre(jornada={"id_jornada": 149, "fecha_contable": FECHA}, archivos=metadata(),
                            canje=[], depo=[], carta=[], host=[], **kw)


def test_cierre_carga_incompleta_saca_el_insumo_y_lo_dice():
    r = cierre(cobertura=[{"insumo": "CANT", "id_archivo": 2, "declarados": 10, "persistidos": 7}])
    p = r["plantilla_maestra"]
    assert p["cobertura"]["insumos_incompletos"] == ["CANT"]
    assert r["control_canje_carta"]["L3_comisiones_canje"]["estado"] == "CANJE_CARGA_INCOMPLETA"
    assert {"codigo": "INSUMO_CANT_CARGA_INCOMPLETA", "detalle": "2"} in r["pendientes"]
    estados = {f["estado"] for b in p["bloques"] for f in b["filas"]}
    assert "INSUMO_CANT_CARGA_INCOMPLETA" in estados and "INSUMO_CAET_CANT_FALTANTE" not in estados


def test_cierre_publica_g65_y_pmrd8000_sin_tocar_subtotales():
    base = cierre()
    r = cierre(incidencias_pmpd1322=[inc("05", "4865")], id_pmpd1322=1051,
               pmrd8000=[fila8000("EMISOR TD", "TOTAL", "0")], id_pmrd8000=1052)
    p = r["plantilla_maestra"]
    assert p["rechazos_g65"]["valor"] == "4865" and p["rechazos_g65"]["suma_en_plantilla"] is False
    assert p["control_pmrd8000"]["estado"] == "CUADRA"
    assert [b["subtotal_credito"] for b in p["bloques"]] == [b["subtotal_credito"] for b in base["plantilla_maestra"]["bloques"]]
    assert cierre()["plantilla_maestra"]["rechazos_g65"]["estado"] == "INSUMO_PMPD1322_FALTANTE"
