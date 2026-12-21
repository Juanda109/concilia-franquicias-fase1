from app.services.fase2.reporte_credibanco_productivo import construir, _cargar_catalogo
from decimal import Decimal


def base():
    return {
        "id_jornada": 2590,
        "fecha_contable": "2026-10-23",
        "certificado": False,
        "insumos": [{"insumo": t, "estado": "PROCESADO_FECHA_VALIDADA"} for t in ("CAET", "CANT")],
        "control_cobertura_canje": {"completa": True},
        "totales_diagnosticos": [
            {"A": "017-CANJE RECIBIDO TARJETA CREDITO PAGOS", "B": 4, "C": "219.00", "D": "398.00"},
            {"A": "017-ORIGINAL REEMBOLSOS CREDITO", "B": 3, "C": "117.00", "D": "219.00"},
            {"A": "017-CANJE RECIBIDO TARJETA DEBITO REVERSIONES", "B": 2, "C": "80.00", "D": "100.00"},
            {"A": "017-ORIGINAL REEMBOLSOS DEBITO", "B": 1, "C": "50.00", "D": "70.00"},
            {"A": "017-REPRESENTACION  VENTA NAL (CENTRO 730)", "B": 5, "C": "20.00", "D": "30.00"},
            {"A": "017-COMISIONES NO EXITOSAS TD Y TC IMPUTABLES BANCO", "B": 2, "C": "8.00", "D": "9.00"},
        ],
        "host_por_cuenta_y_fuente": [
            {"cuenta": "299095302", "fuente": "HA22", "debe": "100", "haber": "0", "cantidad": 4, "sinteticos": True},
            {"cuenta": "299095302", "fuente": "HA26", "debe": "101", "haber": "0", "cantidad": 4, "sinteticos": True},
            {"cuenta": "299095302", "fuente": "HA32", "debe": "101", "haber": "0", "cantidad": 4, "sinteticos": True},
        ],
        "depo_agregados_crudos": [
            {"concepto": "017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS", "valor_total_crudo": "219894"}
        ],
        "control_canje_carta": {"L3_comisiones_canje": {}, "L5_carta_componente_G": {}, "L6_evidencia": {}},
        "carta_posicion_neta": {},
        "pendientes": [],
        "cruces_host_credibanco_diagnosticos": [],
    }


def catalogo_test():
    # Usar las formulas literales versionadas, no expresiones ficticias.
    filas = {58, 60, 67, 69, 80, 92}
    return {"reglas": [r for r in _cargar_catalogo()["reglas"] if r["fila"] in filas]}

def test_construye_matriz_documentada_sin_certificar():
    salida = construir(base(), catalogo_test())
    assert salida["estado"] == "CONCILIACION_OPERATIVA_PENDIENTE_HOMOLOGACION"
    assert salida["certificado"] is False
    assert len(salida["filas"]) == 8
    assert salida["resumen"]["cruces_homologados"] == 0
    assert all(f["total_host_homologado"] is None for f in salida["filas"])


def test_host_sintetico_no_publica_netos_ni_suma_fuentes():
    salida = construir(base(), catalogo_test())
    fila = next(f for f in salida["filas"] if f["cuenta"] == "299095302")
    assert all(fila[k] is None for k in ("ha22_neto", "ha26_neto", "ha32_neto"))
    assert all(salida["host_control_por_cuenta"]["299095302"][f]["estado"] ==
               "HOST_SINTETICO_O_NO_VALIDADO" for f in ("HA22", "HA26", "HA32"))
    assert fila["total_host_homologado"] is None


def test_expone_vl_total_y_vl_interc_separados_y_depo_intercambio():
    informe = base()
    informe["totales_diagnosticos"][0]["C"] = "219.00"
    informe["totales_diagnosticos"][0]["D"] = "398.00"
    informe["depo_agregados_crudos"].append({
        "concepto": "017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS",
        "cantidad": 2,
        "valor_total_crudo": "1000.00",
        "valor_intercambio_crudo": "700.00",
    })
    salida = construir(informe, catalogo_test())
    canje = next(f for f in salida["filas"] if f["concepto"] == "017-CANJE RECIBIDO TARJETA CREDITO PAGOS")
    depo = next(f for f in salida["filas"] if f["insumo"] == "DEPO")
    assert canje["cantidad_operaciones"] == 4
    assert canje["vl_total"] == "398.00"
    assert canje["vl_interc"] == "219.00"
    assert Decimal(canje["valor_origen"]) == Decimal("219.00")
    assert canje["unidad_origen"] == "IMPORTE_VL_INTERC"
    assert depo["vl_total"] == "220894.00"
    # El primer grupo no tiene intercambio; no publicar un subtotal parcial.
    assert depo["vl_interc"] is None
    assert depo["cantidad_operaciones"] == 2
    assert depo["total_host_homologado"] is None
    assert depo["diferencia_homologada"] is None


def test_totales_origen_no_atribuye_clave_base_a_pagos():
    informe = base()
    informe["totales_diagnosticos"] = [
        {
            "A": "017-CANJE RECIBIDO TARJETA CREDITO",
            "B": 8,
            "C": "0.0000",
            "D": "23494500.0000",
        }
    ]
    salida = construir(informe, catalogo_test())
    fila = next(f for f in salida["filas"] if f["fila_plantilla"] == 58)
    assert fila["cantidad_operaciones"] is None
    assert fila["vl_interc"] is None and fila["vl_total"] is None
    assert fila["valor_origen"] is None
    assert fila["unidad_origen"] == "SIN_COINCIDENCIA_NO_ACREDITA_CERO"


def test_totales_origen_no_asigna_base_a_otros_conceptos():
    informe = base()
    informe["totales_diagnosticos"] = [
        {
            "A": "017-CANJE RECIBIDO TARJETA CREDITO",
            "B": 8,
            "C": "0.0000",
            "D": "23494500.0000",
        }
    ]
    salida = construir(informe, catalogo_test())
    fila = next(f for f in salida["filas"] if f["fila_plantilla"] == 60)
    assert fila["cantidad_operaciones"] is None
    assert fila["vl_total"] is None
    assert fila["vl_interc"] is None


def test_vlookup_sin_coincidencia_no_acredita_cero_contable():
    informe = base()
    informe["totales_diagnosticos"] = []
    salida = construir(informe, catalogo_test())
    filas = {f["concepto"]: f for f in salida["filas"]}
    assert all(filas["017-ORIGINAL REEMBOLSOS CREDITO"][k] is None
               for k in ("valor_origen", "vl_total", "vl_interc"))
    assert filas["017-CANJE RECIBIDO TARJETA CREDITO PAGOS"]["estado_conciliacion"] == "PENDIENTE_HOMOLOGACION"


def test_depo_intercambio_completo_se_agrega_sin_perder_precision():
    informe = base()
    informe['depo_agregados_crudos'][0].update(cantidad=1, valor_intercambio_crudo='200.10')
    informe['depo_agregados_crudos'].append({
        'concepto': '017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS',
        'cantidad': 2, 'valor_total_crudo': '1000.00', 'valor_intercambio_crudo': '700.25'})
    fila = next(f for f in construir(informe, catalogo_test())['filas'] if f['insumo']=='DEPO')
    assert fila['cantidad_operaciones'] == 3
    assert Decimal(fila['vl_total']) == Decimal('220894.00')
    assert Decimal(fila['vl_interc']) == Decimal('900.35')
    assert fila['total_host_homologado'] is None
