from app.services.fase2.conceptos_visa import normalizar_conceptos


def vss(**kw):
    return dict(dict(concepto='ORIGINAL SALE', es_control=False, id_archivo=1,
        linea_origen=2, reporte='VSS-120', pagina=1, moneda_liquidacion='USD',
        moneda_compensacion='COP'), **kw)


def test_literal_y_no_homologacion():
    r = normalizar_conceptos([vss(concepto='017-CANJE INTERNACIONAL ADQ. EN ATMs BBV')], [])[0]
    assert r['concepto'] == '017-CANJE INTERNACIONAL ADQ. EN ATMs BBV'
    assert r['codigo'] == '017'
    assert r['cuenta'] is None and r['cantidad_operaciones'] is None
    assert r['certificado'] is False


def test_controles_y_vacio():
    assert normalizar_conceptos([vss(es_control=True), vss(concepto=' ')], []) == []
    assert normalizar_conceptos([], []) == []


def test_ss_no_inventa_concepto():
    r = normalizar_conceptos([], [dict(nombre_entidad='Entidad ejemplo', id_archivo=2,
        linea_origen=3, pagina=1, moneda='USD', importe_neto='12.50', tipo_movimiento='DB')])[0]
    assert r['nombre_entidad'] == 'Entidad ejemplo'
    assert r['concepto'] is None and r['cuenta'] is None
    assert r['valor_original'] == '12.50' and r['tipo_movimiento'] == 'DB'


def test_no_agrega_reportes():
    r = normalizar_conceptos([vss(), vss(reporte='VSS-110')], [])
    assert len(r) == 2 and r[0]['reporte'] != r[1]['reporte']
