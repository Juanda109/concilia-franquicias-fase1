"""DEPO INC021: real producer, real V13 catalog, projection and QA acceptance."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import json
import os
import pytest
from openpyxl import Workbook, load_workbook
from app.services.fase2.depo_maestra_inc021 import proyectar, agregar_hoja, CABECERA
from app.services.fase2 import clasificacion_depo_integral as d
from app.services.fase2.partidas_maestra_fix05 import construir, CATALOGO
from app.services.fase2.formulas_credibanco_inc45 import FORMULAS
from test_f2_depo_inc021_literal import fila, td, host, original, FECHA

CUENTAS='259095341 299095109 299095240 299095241 299095302 299095303 299095408 299095409 299095508 299095837 299095866 299095867 299095868 299095870 299095875 299095882 299095883 299095888 196095001215 196095001828 196095001829 196095001830 196095001831 196095001838 196095001839 196095001845 196095001859 196095001918 196095001919'.split()

@pytest.fixture
def cat():
    return json.loads(CATALOGO.read_text(encoding='utf-8'))


def datos(t=None):
    if t is None:
        t=td(fila())
    h={'196095001838':{'HA32':host('100','12')},'196095001839':{'HA32':host('20','3')}}
    inc=dict(d.proyectar_inc021(t,h),id_jornada=5160)
    return dict(id_jornada=5160,fecha_contable=FECHA,certificado=False,controles=[],
        cuentas=[dict(cuenta=c,host={},estado='SIN_REGLA_MONETARIA_APROBADA',evidencia_origen_v12=[],candidatos=[],reglas=[]) for c in CUENTAS],
        evidencia_v12=dict(depo_inc021=inc))


def por(m):
    return {(r['celda'],r['fuente_host']):r for r in m['reglas']}


def test_proyeccion_preserva_23_referencias(cat):
    b=datos(); antes=deepcopy(b); m=proyectar(b,cat); p=por(m)
    assert b==antes and len(p)==23 and len({r['celda'] for r in p.values()})==11
    assert sum(r['en_catalogo'] for r in p.values())==10
    assert {r['cuenta'] for r in p.values() if not r['en_catalogo']}=={'299095037','196095001884'}
    assert p['G100','HA32']['valor_literal']=='100'
    assert p['G103','HA32']['valor_literal']=='0'
    assert p['G100','HA22']['valor_literal'] is None
    assert all(r['valor_contable'] is None and r['certificado'] is False for r in p.values())


@pytest.mark.parametrize('cambio',['jornada','fecha','version','certificado','cobertura','archivo','duplicada','faltante','cuenta','concepto','formula','fuente','contable','certificado_regla','importe','estado','tarifa','catalogo'])
def test_rechaza_evidencia_incompatible(cat,cambio):
    b=datos(); z=b['evidencia_v12']['depo_inc021']; r=z['reglas'][0]
    if cambio=='jornada':z['id_jornada']=5159
    elif cambio=='fecha':z['fecha_contable']='2026-11-09'
    elif cambio=='version':z['version']='otra'
    elif cambio=='certificado':z['certificado']=True
    elif cambio=='cobertura':z['cobertura_original']=True
    elif cambio=='archivo':z['id_archivo']=0
    elif cambio=='duplicada':z['reglas'][-1]=deepcopy(r)
    elif cambio=='faltante':z['reglas'].pop()
    elif cambio=='cuenta':r['cuenta']='299095302'
    elif cambio=='concepto':r['concepto']='otro'
    elif cambio=='formula':r['formula']='=0'
    elif cambio=='fuente':r['fuente_host']='TODAS'
    elif cambio=='contable':r['valor_contable']='0'
    elif cambio=='certificado_regla':r['certificado']=True
    elif cambio=='importe':r['valor_literal']='NaN'
    elif cambio=='estado':r['valor_literal']='0'
    elif cambio=='tarifa':next(x for x in z['reglas'] if x['celda']=='G116')['tarifa_aprobada']=True
    elif cambio=='catalogo':next(x for x in cat['filas'] if x['fila']==100)['formula_G']='=0'
    with pytest.raises(ValueError):proyectar(b,cat)


def test_ausencia_no_es_cero(cat):
    b=datos();b['evidencia_v12'].pop('depo_inc021');m=proyectar(b,cat)
    assert m['reglas']==[] and m['estado']=='SIN_CONTRATO_DEPO_INC021'
    w=Workbook();s=agregar_hoja(w,m)
    assert s['E2'].value is None and s['F2'].value==m['estado']
    w.close()


def comprobar_hoja(w,m):
    s=w['DEPO INC021']; assert list(next(s.values))==CABECERA
    assert s.max_row==24
    for n,r in enumerate(m['reglas'],2):
        assert [s.cell(n,i).value for i in (1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17)]==[
            r['cuenta'],r['celda'],r['concepto'],r['fuente_host'],r['valor_literal'],r['estado'],', '.join(r['dependencias']),
            'SI' if r['en_catalogo'] else 'NO - REFERENCIA EXTERNA',r['formula'],r.get('cantidad_atm'),r.get('tarifa_literal'),
            m['id_archivo'],m['id_jornada'],m['fecha_contable'],m['version'],'NO','NO']
        assert s.cell(n,9).data_type=='s'
        if r['valor_literal'] is not None:assert s.cell(n,5).data_type=='s'
    assert not any(c.data_type=='f' for row in s for c in row)


def test_hoja_exacta_y_formula_inactiva(cat):
    m=proyectar(datos(),cat);w=Workbook();agregar_hoja(w,m);buf=BytesIO();w.save(buf);w.close()
    with_bytes=load_workbook(BytesIO(buf.getvalue()),data_only=False)
    comprobar_hoja(with_bytes,m);with_bytes.close()


def test_tarifa_literal_no_aprobada(cat):
    m=proyectar(datos(td(fila(tipo_movimiento='02'))),cat)
    r=por(m)['G116',None]
    assert r['cantidad_atm']=='1' and r['tarifa_literal']=='7460' and r['valor_literal']=='7460'
    assert r['tarifa_aprobada'] is False and r['estado']=='TARIFA_LITERAL_NO_APROBADA'


def test_original_5160_modelo_y_hoja(cat):
    # The real original is read and checksum-checked by the existing acceptance helper.
    m=proyectar(datos(original()),cat);p=por(m)
    assert Decimal(p['F112',None]['valor_literal'])==Decimal('96483734')
    assert Decimal(p['F113',None]['valor_literal'])==0
    w=Workbook();agregar_hoja(w,m);buf=BytesIO();w.save(buf);w.close()
    r=load_workbook(BytesIO(buf.getvalue()));comprobar_hoja(r,m);r.close()


def test_modelo_sin_cambiar_partidas_ni_totales(tmp_path,cat):
    # Isolated test catalog from the six literal V13 rules; not the production INC44.
    p=tmp_path/'inc44_prueba.json';p.write_text(json.dumps({'reglas':[x for x in cat['filas'] if x['fila'] in FORMULAS]}),encoding='utf-8')
    b=datos();a=deepcopy(b);a['evidencia_v12'].pop('depo_inc021')
    antes=construir(a,inc44=p);despues=construir(b,inc44=p)
    assert len(despues['partidas'])==43 and len(despues['resumen'])==29
    assert despues['resumen']==antes['resumen'] and despues['totales']==antes['totales'] and despues['depo']==antes['depo']
    assert sum(len(x['depo_inc021']) for x in despues['partidas'])==10
    for a,z in zip(antes['partidas'],despues['partidas']):
        assert {k:v for k,v in a.items() if k!='depo_inc021'}=={k:v for k,v in z.items() if k!='depo_inc021'}
        assert all(r['cuenta']==z['cuenta'] and r['fila']==z['fila'] for r in z['depo_inc021'])


def test_qa_5160_depo_maestra_api_exportacion():
    if os.getenv('CONCILIA_DEPO_MAESTRA_QA')!='1':pytest.skip('Activar CONCILIA_DEPO_MAESTRA_QA=1')
    from fastapi.testclient import TestClient
    from app.main import app
    from app.repositories.database import connection
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');cur.execute('SELECT current_database()');assert cur.fetchone()[0]=='concilia_test'
    cliente=TestClient(app,client=('127.0.0.1',50000))
    try:
        ruta='/api/v1/jornadas/5160'
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        data=r.json();m=data['plantilla_fix05'];depo=m['depo_inc021'];p=por(depo)
        assert depo==proyectar(data,json.loads(CATALOGO.read_text(encoding='utf-8')))
        assert len(m['partidas'])==43 and len(m['resumen'])==29 and len(p)==23
        assert sum(len(x['depo_inc021']) for x in m['partidas'])==10
        assert depo['id_archivo']==4583 and depo['fecha_contable']==FECHA
        control=depo['control_cobertura_persistida']
        assert control==data['evidencia_v12']['control_cobertura_depo']
        assert control['completa'] is True and control['cobertura_original'] is False
        assert control['declarados']==control['registros_detalle']==control['registros_agregados']==178
        assert Decimal(p['G100','HA32']['valor_literal'])==Decimal('7605183038')
        assert Decimal(p['G103','HA32']['valor_literal'])==Decimal(p['G104','HA32']['valor_literal'])==0
        assert Decimal(p['F112',None]['valor_literal'])==Decimal('96483734') and Decimal(p['F113',None]['valor_literal'])==0
        assert all(x['valor_contable'] is None and x['certificado'] is False for x in p.values())
        assert data['certificado'] is False and m['certificado'] is False
        x=cliente.get(ruta+'/plantilla-maestra.xlsx');assert x.status_code==200,x.text[:1000] if x.status_code!=200 else ''
        w=load_workbook(BytesIO(x.content));comprobar_hoja(w,depo)
        assert [w['DEPO COBERTURA'].cell(2,i).value for i in (1,2,3,4,5,7,8)]==[4583,178,178,178,'SI','NO','NO']
        assert all(w.active[k].value is None for k in d.REGLAS_INC021)
        w.close()
        print('DEPO MAESTRA 5160: 23 referencias; 10 en catalogo; F/G sin imputacion')
    finally:cliente.close()
