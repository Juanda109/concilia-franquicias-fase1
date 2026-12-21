"""Integration tests: exact contract, real reference optional, mandatory QA on request."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import json
import os
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from app.services.fase2 import carta_inc021 as carta
from app.services.fase2.carta_maestra_inc021 import preparar, proyectar, agregar_hoja, CALCULADO, DERIVADO, SIN_MOV
from app.services.fase2.evidencia_v12 import integrar
from app.services.fase2.partidas_maestra_fix05 import construir, CATALOGO
from app.services.fase2.formulas_credibanco_inc45 import FORMULAS
from test_f2_carta_inc021_literal import _resultado, _linea, _especial, SHA_4572

CUENTAS='259095341 299095109 299095240 299095241 299095302 299095303 299095408 299095409 299095508 299095837 299095866 299095867 299095868 299095870 299095875 299095882 299095883 299095888 196095001215 196095001828 196095001829 196095001830 196095001831 196095001838 196095001839 196095001845 196095001859 196095001918 196095001919'.split()
FECHA='2026-11-09'
JORNADA=5159


def fuente(e='-185206', especial=True):
    # Explicit synthetic unit-test population, calculated by the real Carta engine.
    filas=[_linea(carta.FAVOR,d='963006',e='-18506',f='0',g='2963006'),
           _linea(carta.CARGO[1],d='185206',e=e,g='52963006')]
    if especial:
        filas += [_especial(carta.ESPECIALES[0],'0'),_especial(carta.ESPECIALES[1],'529630706'),_especial(carta.ESPECIALES[2],'418506','-')]
    return dict(_resultado(filas),id_archivo=4572,id_jornada=JORNADA,fecha_contable=FECHA)


def datos(inc):
    b=dict(id_jornada=JORNADA,fecha_contable=FECHA,certificado=False,controles=[],
           cuentas=[dict(cuenta=c,host={},valor_franquicia=None,diferencia_original=None,candidatos=[],reglas=[]) for c in CUENTAS])
    c=dict(id_jornada=JORNADA,fecha_contable=FECHA,certificado=False,filas=[],
           carta_monetaria=dict(filas=[dict(cuenta='196095001839',fila_referencia=52,destino='G52',valor='999',estado='DIAGNOSTICO',certificado=False),
                                      dict(cuenta='196095001839',fila_referencia=50,destino='F50',valor=None,estado='PENDIENTE_CANJE_MANUAL',certificado=False)],inc021=inc))
    r=dict(id_jornada=JORNADA,certificado=False,diagnostico_pmd_inc59=dict(id_jornada=JORNADA,certificado=False,detalle_niveles=[]))
    return b,c,r


@pytest.fixture
def cat():
    return json.loads(CATALOGO.read_text(encoding='utf-8'))


@pytest.fixture
def inc44_prueba(tmp_path,cat):
    # Test-only catalog constructed from the actual six literal rules in V13.
    # Production continues to use its own catalogo_credibanco_inc44.json.
    p=tmp_path/'inc44_prueba.json'
    p.write_text(json.dumps({'reglas':[x for x in cat['filas'] if x['fila'] in FORMULAS]}),encoding='utf-8')
    return p


def test_integracion_y_universo(cat,inc44_prueba):
    b,c,r=datos(fuente()); d=integrar(b,c,r); m=construir(d,inc44=inc44_prueba)
    z=m['carta_inc021']['reglas']; por={x['celda']:x for x in z}
    assert len(z)==len(por)==13
    assert len(m['resumen'])==29 and len(m['partidas'])==43
    assert sum(x['en_catalogo'] for x in z)==2
    assert {x['celda'] for x in z if x['en_catalogo']}=={'F52','G52'}
    assert por['G52']['valor']=='529630706' and por['G95']['valor']=='-185206'
    assert por['G95']['dependencias']==['F95'] and por['G95']['estado']==DERIVADO
    assert all(x['certificado'] is False for x in z)
    p=next(x for x in m['partidas'] if x['fila']==52)
    assert {x['destino']:x['valor'] for x in p['carta']}=={'F52':'0','G52':'529630706'}
    assert len(p['carta'])==2
    assert next(x for x in m['carta_v6'] if x['destino']=='G52')['uso']=='REFERENCIA_HISTORICA_NO_SUMAR'
    assert next(x for x in m['carta_v6'] if x['destino']=='F50')['uso']=='REFERENCIA_V6_CUENTA_O_FILA_DISTINTA_NO_SUMAR'
    assert all(x['valor_homologado'] is None and x['diferencia_original'] is None for x in m['resumen'])
    assert 'evidencia_origen_v12' not in b['cuentas'][0]
    assert all(x['valor'] is None for x in m['totales'])


@pytest.mark.parametrize('v,esperado',[('-1.25','-1.25'),('0','0'),('1.25','0')])
def test_g95_signo(v,esperado):
    z=preparar(fuente(e=v.replace('.',',')),JORNADA,FECHA)['reglas'][-1]
    assert z['celda']=='G95' and Decimal(z['valor'])==Decimal(esperado)


def test_ausencia_no_equivale_a_cero(cat):
    d=integrar(*datos(carta.pendiente('SNAPSHOT_LITERAL_PENDIENTE')))
    assert proyectar(d,cat)['reglas']==[]
    assert proyectar(d,cat)['estado']=='SNAPSHOT_LITERAL_PENDIENTE'
    z=preparar(fuente(especial=False),JORNADA,FECHA)['reglas']
    assert next(x for x in z if x['celda']=='G52')['estado']==SIN_MOV
    assert next(x for x in z if x['celda']=='G52')['valor']=='0'


@pytest.mark.parametrize('k,v',[('id_jornada',5160),('fecha_contable','2026-11-30'),('sha256','x'),('certificado',True),('version','OTRA'),('id_archivo',None)])
def test_procedencia(k,v):
    r=fuente();r[k]=v
    with pytest.raises(ValueError):preparar(r,JORNADA,FECHA)


@pytest.mark.parametrize('k,v',[('cuenta','123'),('formula','=1'),('columna','Z'),('valor','NaN'),('valor',1.5),('lineas_origen',[22,22]),('lineas_origen',[]),('certificado',True),('estado','APROBADA')])
def test_regla_incompatible(k,v):
    r=fuente();r['reglas'][0][k]=v
    with pytest.raises(ValueError):preparar(r,JORNADA,FECHA)


@pytest.mark.parametrize('modo',['duplicado','faltante','g95','cuenta','catalogo','sha'])
def test_proyeccion_protege_contrato(cat,modo):
    d=integrar(*datos(fuente())); ext=d['evidencia_v12']['sin_cuenta']
    e=next(x for x in ext if x['fuente']=='CARTA_INC021' and x['detalle']['celda']=='G95')
    if modo=='duplicado':ext.append(deepcopy(e))
    elif modo=='faltante':ext.remove(e)
    elif modo=='g95':e['detalle']['valor']='0'
    elif modo=='cuenta':e['detalle']['cuenta']='196095001839'
    elif modo=='sha':e['detalle']['sha256']='a'*64
    else:next(x for x in cat['filas'] if x['fila']==95)['formula_G']='=1'
    with pytest.raises(ValueError):proyectar(d,cat)


def _comprobar_hoja(w, m):
    s=w['CARTA INC021']; filas=list(s.values)[1:]
    assert len(filas)==len(m['reglas'])==13
    for i,(r,z) in enumerate(zip(filas,m['reglas']),2):
        assert r[:5]==(z['cuenta'],z['celda'],z['concepto'],z['valor'],z['estado'])
        assert r[8]==z['formula'] and s.cell(i,9).data_type=='s'
        assert r[9:12]==(z['id_archivo'],z['id_jornada'],z['fecha_contable'])
        assert r[13:16]==(z['sha256'],z['version'],'NO')
    assert not w._external_links


def test_hoja_excel_exacta(cat):
    m=proyectar(integrar(*datos(fuente())),cat)
    w=Workbook();agregar_hoja(w,m);b=BytesIO();w.save(b);w.close()
    with BytesIO(b.getvalue()) as raw:
        w=load_workbook(raw);_comprobar_hoja(w,m);w.close()


def test_hoja_pendiente(cat):
    m=proyectar(integrar(*datos(None)),cat);w=Workbook();s=agregar_hoja(w,m)
    assert s['D2'].value is None and s['E2'].value=='SIN_CONTRATO_INC021'
    w.close()


def test_qa_5159_api_y_exportacion():
    if os.getenv('CONCILIA_CARTA_MAESTRA_QA')!='1':pytest.skip('Activar CONCILIA_CARTA_MAESTRA_QA=1')
    # Real original, checksum, persisted snapshot and actual API, no mocks.
    pre=carta.enriquecer(JORNADA,SHA_4572,False)
    assert pre['snapshot_existente'] is True and pre['estado']==CALCULADO
    from fastapi.testclient import TestClient
    from app.main import app
    cliente=TestClient(app, client=("127.0.0.1", 50000))
    try:
        ruta=f'/api/v1/jornadas/{JORNADA}'
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        data=r.json();m=data['plantilla_fix05'];z=m['carta_inc021']
        assert data['certificado'] is False and m['certificado'] is False
        assert z['id_archivo']==4572 and z['sha256']==SHA_4572 and z['fecha_contable']==FECHA
        assert len(m['resumen'])==29 and len(m['partidas'])==43
        esperadas={x['celda']:Decimal(x['valor']) for x in pre['reglas']}
        esperadas['G95']=min(esperadas['F95'],Decimal(0))
        assert {x['celda']:Decimal(x['valor']) for x in z['reglas']}==esperadas
        assert esperadas['G95']==Decimal('-185206')
        assert sum(x['en_catalogo'] for x in z['reglas'])==2
        x=cliente.get(ruta+'/plantilla-maestra.xlsx');assert x.status_code==200,x.text[:1000] if x.status_code!=200 else ''
        w=load_workbook(BytesIO(x.content));_comprobar_hoja(w,z)
        assert all(w.active[k].value is None for k in esperadas)
        w.close()
        print('JORNADA:',JORNADA,'REGLAS:',len(z['reglas']),'EN_CATALOGO:',2,'G95:',esperadas['G95'],'CERTIFICADO:',False)
    finally:cliente.close()


def test_prevalidacion_real_5159(cat):
    ruta=os.getenv('CONCILIA_CARTA_PREVALIDACION_5159')
    if not ruta:pytest.skip('Configurar CONCILIA_CARTA_PREVALIDACION_5159 para reproducir el informe real')
    r=json.loads(Path(ruta).read_text(encoding='utf-8-sig'))
    assert r['id_archivo']==4572 and r['sha256']==SHA_4572 and r['modo']=='PREVALIDAR'
    assert r['control_l5']['estado']=='COINCIDE'
    z=proyectar(integrar(*datos(r)),cat)
    esperadas={x['celda']:Decimal(x['valor']) for x in r['reglas']}
    esperadas['G95']=Decimal('-185206')
    assert {x['celda']:Decimal(x['valor']) for x in z['reglas']}==esperadas
    assert len(z['reglas'])==13
    w=Workbook();agregar_hoja(w,z);_comprobar_hoja(w,z);w.close()


@pytest.mark.parametrize('estado,uso,esperado', [
    (None, None, None),
    (None, 'REFERENCIA_HISTORICA_NO_SUMAR', 'REFERENCIA_HISTORICA_NO_SUMAR'),
    ('DIAGNOSTICO', None, 'DIAGNOSTICO'),
    ('DIAGNOSTICO', 'REFERENCIA_HISTORICA_NO_SUMAR', 'DIAGNOSTICO / REFERENCIA_HISTORICA_NO_SUMAR'),
    ('', 'REFERENCIA_V6_CUENTA_O_FILA_DISTINTA_NO_SUMAR', 'REFERENCIA_V6_CUENTA_O_FILA_DISTINTA_NO_SUMAR'),
    ('', '', None),
])
def test_hoja_carta_v6_estado_opcional(estado, uso, esperado):
    from app.services.fase2.exportacion_maestra_v13 import agregar_carta_v6
    w = Workbook()
    fila = dict(cuenta='299095302', fila=58, destino='G58', valor='200', en_catalogo=True)
    if estado is not None:
        fila['estado'] = estado
    else:
        fila['estado'] = None
    if uso is not None:
        fila['uso'] = uso
    otra = dict(fila, valor='0', destino='F58')
    ausente = dict(fila, valor=None, destino='F57')
    original = deepcopy([fila, otra, ausente])
    agregar_carta_v6(w, [fila, otra, ausente])
    assert [fila, otra, ausente] == original
    assert w.active['G58'].value is None
    raw = BytesIO()
    w.save(raw)
    w.close()
    raw.seek(0)
    w = load_workbook(raw)
    try:
        s = w['CARTA V6']
        assert s.max_row == 4 and s.max_column == 6
        assert tuple(c.value for c in s[2]) == ('299095302', 58, 'G58', 200, esperado, 'SI')
        assert s['D3'].value == 0 and s['D4'].value is None
        assert s['E3'].value == esperado and s['E4'].value == esperado
        assert w.active['G58'].value is None
    finally:
        w.close()
