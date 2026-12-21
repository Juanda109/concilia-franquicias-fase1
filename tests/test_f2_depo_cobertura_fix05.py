"""Coverage of both readings of the same persisted DEPO population."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import os
import pytest
from openpyxl import Workbook, load_workbook
from app.services.fase2 import cierre_credibanco_v67 as cierre
from app.services.fase2 import reporte_credibanco_productivo as reporte
from app.services.fase2 import clasificacion_depo_integral as d
from app.services.fase2.depo_maestra_inc021 import proyectar, agregar_cobertura
from test_f2_depo_inc021_literal import fila, td, FECHA, ARCHIVO
from test_f2_depo_maestra_inc021 import datos


@pytest.fixture(autouse=True)
def catalogo_host_aislado(monkeypatch, request):
    if request.node.name.startswith("test_qa_"):
        return
    # Unit tests do not depend on the excluded production Host CSV.
    from app.services import catalogo_cuentas_host
    monkeypatch.setattr(catalogo_cuentas_host,'cargar_cuentas_host',lambda:{'299095888'})


def archivo(total=1, **kw):
    return dict(dict(id_archivo=ARCHIVO,tipo_archivo='DEPO',fecha_contable=FECHA,
        estado_archivo='PROCESADO',estado_insumo='PROCESADO',total_registros=total),**kw)


def grupo(**kw):
    return dict(dict(id_archivo=ARCHIVO,fecha_contable=FECHA,concepto=d.NAL,
        tipo_movimiento='06',cod_oficina='0017',indicador_cash_back='000',amex_nacional=None,
        cantidad=1,valores_invalidos=0,nulos_tasa=0,nulos_valor_intercambio=0,
        nulos_valor_intercambio_2=0,valor_total_crudo=Decimal('100'),
        valor_intercambio_crudo=Decimal('10'),valor_intercambio_2_crudo=Decimal('90'),
        tasa_intercambio_cruda=Decimal('10')),**kw)


def construir(archivos, grupos, literal):
    return cierre.construir_cierre(jornada=dict(id_jornada=5160,fecha_contable=FECHA),
        archivos=archivos,canje=[],depo=grupos,carta=[],host=[],depo_td=literal)


def bloqueado(r):
    c=r['control_cobertura_depo']
    assert c['completa'] is False and c['certificado'] is False
    assert r['depo_agregados_crudos']==[]
    assert r['visa_cuentas_origen_v7'][0]['estado']=='FUENTE_INCOMPLETA_O_INCONSISTENTE'
    assert any(p['codigo']=='DEPO_COBERTURA_REGISTROS_INCONSISTENTE' for p in r['pendientes'])
    if 'depo_inc021' in r:
        t=r['depo_inc021']; assert t['control_cobertura_persistida']==c
        assert all(not f['grupos'] and 'COBERTURA_PERSISTIDA_INCOMPLETA' in f['bloqueos'] for f in t['familias'].values())
        assert all(x['valor_literal'] is None for x in d.proyectar_inc021(t,{})['reglas'])
    z=reporte.construir(r)
    assert z['control_cobertura_depo']==c
    assert all(x['cantidad_operaciones'] is None and x['valor_origen'] is None
        for x in z['filas'] if x['insumo']=='DEPO')


@pytest.mark.parametrize('n',[None,-1,True,'1',0,2])
def test_declarado_invalido_o_diferente(n):
    bloqueado(construir([archivo(n)],[grupo()],td(fila())))


@pytest.mark.parametrize('g',[grupo(cantidad=0),grupo(cantidad=True),grupo(cantidad=2),
    grupo(fecha_contable=None),grupo(fecha_contable='2026-11-29'),grupo(id_archivo=999),
    grupo(tipo_movimiento='05')])
def test_grupo_no_acredita_cobertura(g):
    bloqueado(construir([archivo()],[g],td(fila())))


def test_duplicacion_grupo_aunque_conteo_coincida():
    bloqueado(construir([archivo(2)],[grupo(),grupo()],td(fila(),fila(2))))


@pytest.mark.parametrize('literal',[td(fila(),fila()),td(fila(fecha_contable=None)),
    td(fila(tipo_movimiento='05')),td(fila(id_archivo=999)),td(fila(tipo_movimiento='XX')),
    None])
def test_detalle_inconsistente(literal):
    bloqueado(construir([archivo()],[grupo()],literal))


@pytest.mark.parametrize('archivos',[[],[archivo(estado_archivo='RECIBIDO')],
    [archivo(),archivo(id_archivo=999)]])
def test_sin_archivo_univoco(archivos):
    r=construir(archivos,[],None)
    bloqueado(r); assert 'depo_inc021' not in r


def test_valido_conserva_cantidad_y_as4():
    t=td(fila()); antes=deepcopy(t)
    r=construir([archivo()],[grupo()],t)
    assert t==antes
    c=r['control_cobertura_depo']; assert c['completa'] is True
    assert c['declarados']==c['registros_detalle']==c['registros_agregados']==1
    assert c['cobertura_original'] is False
    assert r['depo_agregados_crudos'][0]['valor_total_crudo']=='100'
    p=d.proyectar_inc021(r['depo_inc021'],{})
    assert next(x for x in p['reglas'] if x['celda']=='F112')['valor_literal']=='10'


def test_archivo_vacio_no_acredita_importe():
    r=construir([archivo(0)],[],td())
    assert r['control_cobertura_depo']['completa'] is True
    assert r['depo_agregados_crudos']==[]
    assert all(x['valor_literal'] is None for x in d.proyectar_inc021(r['depo_inc021'],{})['reglas'])


def test_as4_discrepancias_que_se_cancelan_no_validan_visa():
    t=td(fila(cod_oficina='0090',tasa_de_intercambio=Decimal('11')),
         fila(2,cod_oficina='0090',tasa_de_intercambio=Decimal('9')))
    g=grupo(concepto=d.INT,cod_oficina='0090',cantidad=2,valor_total_crudo=Decimal('200'),
        valor_intercambio_crudo=Decimal('20'),valor_intercambio_2_crudo=Decimal('180'),
        tasa_intercambio_cruda=Decimal('20'))
    r=construir([archivo(2)],[g],t)
    assert r['control_cobertura_depo']['completa'] is True
    assert r['depo_agregados_crudos'][0]['tasa_intercambio_calculada_cruda'] is None
    assert r['visa_cuentas_origen_v7'][0]['intercambio_origen'] is None
    assert r['visa_cuentas_origen_v7'][0]['estado']=='FUENTE_INCOMPLETA_O_INCONSISTENTE'


def test_host_independiente_de_la_cobertura():
    r=construir([archivo(2)],[grupo()],td(fila()))
    p=d.proyectar_inc021(r['depo_inc021'],{'196095001838':{'HA32':dict(estado='NETO_DIAGNOSTICO_NO_HOMOLOGADO',debe='100',haber='1',certificado=False)}})
    assert next(x for x in p['reglas'] if x['celda']=='G100' and x['fuente_host']=='HA32')['valor_literal']=='100'
    assert all(x['valor_literal'] is None for x in p['reglas'] if x['celda']!='G100')


def test_exporta_cobertura_sin_imputacion():
    r=construir([archivo()],[grupo()],td(fila()))
    t=r['depo_inc021']; b=datos(t)
    import json
    from app.services.fase2.partidas_maestra_fix05 import CATALOGO
    m=proyectar(b,json.loads(CATALOGO.read_text(encoding='utf-8')))
    assert m['control_cobertura_persistida']==r['control_cobertura_depo']
    w=Workbook(); agregar_cobertura(w,m); buf=BytesIO(); w.save(buf); w.close()
    w=load_workbook(BytesIO(buf.getvalue())); s=w['DEPO COBERTURA']
    assert [s.cell(2,i).value for i in (1,2,3,4,5)]==[ARCHIVO,1,1,1,'SI']
    assert s['G2'].value=='NO' and s['H2'].value=='NO'; w.close()


def test_qa_5160_cobertura_depo():
    if os.getenv('CONCILIA_DEPO_FIX05_QA')!='1':pytest.skip('Activar CONCILIA_DEPO_FIX05_QA=1')
    from app.repositories.database import connection
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SHOW transaction_read_only'); assert cur.fetchone()[0]=='on'
        cur.execute('SELECT current_database()'); assert cur.fetchone()[0]=='concilia_test'
    r=ejecutar(5160); c=r['control_cobertura_depo']
    assert c['id_archivo']==4583 and c['completa'] is True
    assert c['declarados']==c['registros_detalle']==c['registros_agregados']==178
    assert c['certificado'] is False and c['cobertura_original'] is False
    print('DEPO 5160: cobertura persistida',c)
