"""Regresion documental; no certifica contabilidad."""
from pathlib import Path
import hashlib
import os
import pytest
from app.services.fase2.integracion_vss_inc018 import integrar_vss
from app.services.fase2.parser_vss_integral_inc018 import ErrorVSSIntegral, extraer_resumen


def pagina(r,n,moneda=None):
    return [f'REPORT ID: VSS-{r} PAGE: {n}',
            'REPORTING FOR: 123 TEST ENTITY  INTERNATIONAL SETTLEMENT SERVICE',
            'ROLLUP TO: 456 TEST ROLLUP  REPORT DATE: 13NOV26',
            'FUNDS XFER ENTITY: 456 TEST ROLLUP','SETTLEMENT CURRENCY: USD'] + (
            ['CLEARING CURRENCY: '+moneda,'RATE CLEARING INTERCHANGE'] if moneda else [])


def fila(label,c='',cr='',db=''):
    return f'{label:<67}{c:>31}{cr:>22}{db:>13}'


def muestra():
    return '\n'.join(pagina(110,1)+['TOTAL INTERCHANGE VALUE 10 100.00 5.00 95.00CR','NET SETTLEMENT AMOUNT 94.00CR']+
        pagina(115,1)+['ACQUIRER TRANSACTIONS','TOTAL INTERCHANGE 9 100.00 1 5.00 10 95.00CR','FINAL SETTLEMENT NET AMOUNT 94.00CR']+
        pagina(120,1,'COP')+[fila('TOTAL ORIGINAL SALE','100000.00CR','100.00'),fila('TOTAL MERCHANDISE CREDIT','2000.00DB','','2.00'),
        fila('TOTAL ACQUIRER INTERCHANGE','98000.00CR','100.00','2.00'),fila('NET   ACQUIRER INTERCHANGE','','98.00')]+
        pagina(120,2,'USD')+[fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('NET   ACQUIRER INTERCHANGE','','','3.00')])


def ejecutar(t,trm=None):
    return integrar_vss(id_jornada=1,id_archivo=2,fecha_contable='2026-11-12',contenido=t,trm_confirmada=trm)


def test_solo_debito_y_devoluciones():
    r=ejecutar(muestra());s=r['resumen_monetario']
    assert [s[k] for k in ('clearing_ventas_cop','clearing_neto_cop','interchange_credito_usd','interchange_debito_usd','interchange_neto_usd','liquidacion_neta_usd')]==['100000.00','98000.00','100.00','5.00','95.00','94.00']
    assert s['liquidacion_neta_cop'] is None
    assert r['fecha_reporte']=='13NOV26' and r['fecha_contable']=='2026-11-12'
    assert r['certificado'] is r['conciliado_host'] is r['homologado_contablemente'] is False
    assert r['controles_vss120'][1]['credito_usd']=='0.00'
    assert next(e for e in r['detalle_vss120'] if e['pagina']==2 and e['concepto']=='TOTAL_ACQUIRER_INTERCHANGE')['interchange_credito'] is None


@pytest.mark.parametrize('a,b',[
 ('FINAL SETTLEMENT NET AMOUNT 94.00CR','FINAL SETTLEMENT NET AMOUNT 94.00DB'),
 ('FINAL SETTLEMENT NET AMOUNT 94.00CR','FINAL SETTLEMENT NET AMOUNT 94.00'),
 ('FINAL SETTLEMENT NET AMOUNT 94.00CR','FINAL SETTLEMENT NET AMOUNT 94.00CR\nFINAL SETTLEMENT NET AMOUNT 94.00CR'),
 ('REPORT ID: VSS-120 PAGE: 2','REPORT ID: VSS-120 PAGE: 1'),
 ('REPORT DATE: 13NOV26','REPORT DATE: 31NOV26'),
 ('REPORT DATE: 13NOV26','REPORT DATE: 14NOV26'),
 ('123 TEST ENTITY','999 TEST ENTITY'),
 ('SETTLEMENT CURRENCY: USD','SETTLEMENT CURRENCY: COP'),
 ('CLEARING CURRENCY: COP','CLEARING CURRENCY: USD'),
 ('FUNDS XFER ENTITY: 456 TEST ROLLUP',''),
 ('TOTAL INTERCHANGE VALUE 10 100.00 5.00 95.00CR','TOTAL INTERCHANGE VALUE 10 101.00 6.00 95.00CR'),
 ('TOTAL INTERCHANGE 9 100.00 1 5.00 10 95.00CR','TOTAL INTERCHANGE 9 100.00 1 6.00 10 94.00CR'),
 (fila('NET   ACQUIRER INTERCHANGE','','','3.00'),fila('NET   ACQUIRER INTERCHANGE','','','4.00')),
 (fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('TOTAL ACQUIRER INTERCHANGE','3.00DB')),
 (fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00')+'\n'+fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00')),
 (fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00DB')),
 (fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','X3.00')),
 (fila('TOTAL ACQUIRER INTERCHANGE','3.00DB','','3.00'),fila('TOTAL ACQUIRER INTERCHANGE','3.00','','3.00')),
])
def test_rechazos(a,b):
    assert a in muestra()
    with pytest.raises(ErrorVSSIntegral): ejecutar(muestra().replace(a,b,1))


def test_trm_confirmada():
    t=dict(estado='TRM_CONFIRMADA',confirmada=True,id_jornada=1,fecha_referencia='2026-11-12',version=1,trm_aplicada='3326.9600')
    assert ejecutar(muestra(),t)['resumen_monetario']['liquidacion_neta_cop']=='312734.24'
    with pytest.raises(ValueError): ejecutar(muestra(),{**t,'version':True})


def test_resumen_no_sobrescribe_neto_duplicado():
    t=muestra().replace('NET SETTLEMENT AMOUNT 94.00CR','NET SETTLEMENT AMOUNT 94.00CR\nNET SETTLEMENT AMOUNT 94.00CR',1)
    assert extraer_resumen(t)['paridad_110_115'] is None


ORIGINALES=[
 ('VSS_REF_JULIO','f40aa2a184dc2a0193932a75c677db0f0fae06c5c6a1f022c2406b61a7135075','03JUL26',('363512.54','370449.13','1271476045.00','1271476045.00','370672.69','223.56')),
 ('VSS_REF_NOVIEMBRE','f4b3742a703dc02a47ffb29d5c2affcece98dc4b1fd1b212c762c6d6025d0540','13NOV26',('256072.64','260977.98','861186669.00','860814929.00','261198.00','220.02')),
]

@pytest.mark.parametrize('variable,sha,fecha,esperado',ORIGINALES,ids=['julio','noviembre'])
def test_original_documental(variable,sha,fecha,esperado):
    if os.environ.get('CONCILIA_VISA_VSS120_QA')!='1':pytest.skip('Originales externos: ejecutar QA documental')
    b=Path(os.environ[variable]).read_bytes()
    assert hashlib.sha256(b).hexdigest()==sha
    r=ejecutar(b.decode('utf-8-sig'));s=r['resumen_monetario']
    assert tuple(s[k] for k in ('liquidacion_neta_usd','interchange_neto_usd','clearing_ventas_cop','clearing_neto_cop','interchange_credito_usd','interchange_debito_usd'))==esperado
    assert r['fecha_reporte']==fecha and r['certificado'] is False
