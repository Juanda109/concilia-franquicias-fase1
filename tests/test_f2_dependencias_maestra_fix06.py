"""INC021 FIX06: trace current evidence; never infer accounting amounts."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook
from app.services.fase2 import dependencias_maestra_inc021 as inc
from app.services.fase2.partidas_maestra_fix05 import construir
from app.services.fase2.exportacion_maestra_v13 import generar
from app.services.fase2.evidencia_v12 import integrar
from app.services.fase2 import reporte_credibanco_productivo as reporte
from test_exportacion_maestra_fix03 import datos as base_v13, P
from test_f2_carta_maestra_inc021 import fuente as carta, datos as datos_carta
from test_f2_refinamiento_credibanco import informe as informe_canje
from test_f2_depo_cobertura_fix05 import archivo, grupo, construir as cierre_depo
from test_f2_depo_inc021_literal import td, fila
from test_f2_depo_maestra_inc021 import datos as datos_depo


def grafo(d):
    return construir(d)['dependencias_inc021']


def nodos(z):
    return {r['celda']:r for r in z['nodos']}


def objetivos(z):
    return {r['celda']:r for r in z['objetivos']}


def con_canje():
    b,c,r=datos_carta(carta())
    i=informe_canje();i.update(id_jornada=b['id_jornada'],fecha_contable=b['fecha_contable'])
    i['control_cobertura_canje']=dict(completa=True,certificado=False,unidad='REGISTROS_PERSISTIDOS_COUNT_STAR',
        archivos=[dict(insumo=t,id_archivo=a,declarados=15,registros_validos=15,filas_inconsistentes=False,completa=True)
                   for t,a in [('CAET',1),('CANT',2)]])
    i['totales_diagnosticos'].append(dict(A=P[57]['concepto'],B=2,C='5',D='7',archivos=[1]))
    i['totales_diagnosticos'].append(dict(A=P[79]['concepto'],B=1,C='4',D='20',archivos=[2]))
    i['totales_diagnosticos_cuenta_880']=[dict(A=P[84]['concepto'],B=1,C='3',D='9',archivos=[2])]
    rep=reporte.construir(i);rep['carta_monetaria']=c['carta_monetaria']
    return integrar(b,rep,r)


def proy(d, celda):
    for e in [e for c in d['cuentas'] for e in c['evidencia_origen_v12']]+d['evidencia_v12']['sin_cuenta']:
        if (e['detalle'].get('proyeccion_inc021') or {}).get('celda')==celda:
            return e
    raise AssertionError(celda)


def test_inventario_y_19_objetivos_sin_evidencia():
    d=base_v13(); antes=deepcopy(d); z=grafo(d)
    assert d==antes and len(z['nodos'])==417
    assert z['resumen']['objetivos']==19 and z['resumen']['celdas_externas']==50
    assert z['resumen']['por_fuente']=={'CARTA':12,'CAET_CANT':27,'DEPO':11}
    assert z['resumen']['externas_con_evidencia']==0 and z['resumen']['externas_pendientes']==50
    assert all(r['valor_subtotal'] is None and r['valor_contable'] is None for r in z['objetivos'])
    assert len(objetivos(z)['G211']['celdas_externas'])==50
    assert all(r['valor_evidencia'] is None for r in z['nodos'])
    assert nodos(z)['F90']['estado']=='LITERAL_HISTORICO_NO_ACREDITA_JORNADA'
    assert nodos(z)['G65']['estado']=='PENDIENTE_HOMOLOGACION_G65_BATCH_HOST'


def test_27_proyecciones_con_fuera_del_universo_y_no_mezclar():
    d=con_canje();z=grafo(d);n=nodos(z)
    assert z['canje']['inventario_completo'] is True and len(z['canje']['reglas'])==27
    assert z['canje']['archivos']==[1,2]
    assert n['G58']['valor_evidencia']=='123' and n['G58']['en_catalogo'] is True
    assert n['F75']['valor_evidencia']=='7' and n['F75']['en_catalogo'] is False
    assert n['F79']['valor_evidencia']=='20' and n['F79']['en_catalogo'] is False
    assert n['F57']['candidatos'][0]['valor_base']=='5' and n['F57']['valor_evidencia'] is None
    assert n['F57']['dependencias']==['I55','G78','G65']
    assert n['F84']['valor_evidencia'] is None and n['F84']['candidatos'][0]['evidencia_cuenta_880']['valor_base']=='9'
    assert n['G66']['valor_evidencia'] is None
    assert n['G96']['valor_evidencia']=='185206'
    assert n['G95']['valor_evidencia']=='-185206' and n['G96']['dependencias']==['G95']
    assert n['G52']['valor_evidencia']=='529630706' # not the historical V6 999
    assert all(x['valor_contable'] is None and x['homologado'] is False for x in z['nodos'])
    assert 'F75' in objetivos(z)['F98']['celdas_con_evidencia']
    assert 'G65' in objetivos(z)['G211']['celdas_pendientes']
    assert 'F90' in objetivos(z)['F210']['celdas_pendientes']
    assert len(construir(d)['resumen'])==29 and len(construir(d)['partidas'])==43


@pytest.mark.parametrize('cambio',['sin_control','legacy','jornada','fecha','unidad','archivo_duplicado','conteo','inconsistente','archivo_extra','sin_archivos','inventario','archivo_vacio'])
def test_canje_sin_cobertura_demostrada_no_resuelve(cambio):
    d=con_canje(); c=d['evidencia_v12']['control_cobertura_canje'];e=proy(d,'G58');r=e['detalle']['proyeccion_inc021']
    if cambio=='sin_control':d['evidencia_v12'].pop('control_cobertura_canje')
    elif cambio=='legacy':d['evidencia_v12']['control_cobertura_canje']={'completa':True}
    elif cambio=='jornada':c['id_jornada']+=1
    elif cambio=='fecha':c['fecha_contable']='2026-01-01'
    elif cambio=='unidad':c['unidad']='IMPORTE'
    elif cambio=='archivo_duplicado':c['archivos'][1]['id_archivo']=1
    elif cambio=='conteo':c['archivos'][0]['registros_validos']=14
    elif cambio=='inconsistente':c['archivos'][0]['filas_inconsistentes']=True
    elif cambio=='archivo_extra':r['archivos']=[99]
    elif cambio=='sin_archivos':r['archivos']=[]
    elif cambio=='inventario':d['evidencia_v12']['sin_cuenta'].remove(proy(d,'F79'))
    elif cambio=='archivo_vacio':c['archivos'][0].update(declarados=0,registros_validos=0)
    n=nodos(grafo(d))['G58'];assert n['valor_evidencia'] is None
    assert n['candidatos'][0]['valor_proyectado']=='123'


@pytest.mark.parametrize('cambio',['duplicado','cuenta','concepto','formula','unidad','familia','dependencias','certificado','homologado','importe','float','nan','base','archivo_bool','clave','regalo','fuera_de_cuenta'])
def test_no_admite_contrato_alterado(cambio):
    d=con_canje(); e=proy(d,'F75');r=e['detalle']['proyeccion_inc021']
    if cambio=='duplicado':d['evidencia_v12']['sin_cuenta'].append(deepcopy(e))
    elif cambio=='cuenta':r['cuenta']='999'
    elif cambio=='concepto':r['concepto']='OTRO'
    elif cambio=='formula':e['detalle']['formula_plantilla']='=1'
    elif cambio=='unidad':r['unidad']='CANTIDAD'
    elif cambio=='familia':r['familia']='CUENTA'
    elif cambio=='dependencias':r['dependencias']=['G65']
    elif cambio=='certificado':r['certificado']=True
    elif cambio=='homologado':e['homologado']=True
    elif cambio=='importe':e['detalle']['valor_origen']='99'
    elif cambio=='float':r['valor_proyectado']=7.0
    elif cambio=='nan':r['valor_proyectado']='NaN'
    elif cambio=='base':r['valor_base']='9'
    elif cambio=='archivo_bool':r['archivos']=[True]
    elif cambio=='clave':r['clave_poblacion']='OTRA'
    elif cambio=='regalo':
        e=proy(d,'F84');r=e['detalle']['proyeccion_inc021'];r.update(valor_base='9',valor_proyectado='9',estado='PROYECCION_NO_HOMOLOGADA');e['detalle']['valor_origen']='9'
    elif cambio=='fuera_de_cuenta':
        d['evidencia_v12']['sin_cuenta'].remove(e);d['cuentas'][0]['evidencia_origen_v12'].append(e)
    with pytest.raises(ValueError):grafo(d)


@pytest.mark.parametrize('celda',['G38','F75','F112','G95','G96'])
def test_catalogo_validado_aun_sin_evidencia(celda):
    from app.services.fase2.partidas_maestra_fix05 import CATALOGO
    c=json.loads(CATALOGO.read_text(encoding='utf-8'))
    next(p for p in c['filas'] if p['fila']==int(celda[1:]))['formula_'+celda[0]]='=1'
    with pytest.raises(ValueError,match='Catalogo'):
        inc.construir(base_v13(),c,{'reglas':[]},{'reglas':[]})


@pytest.mark.parametrize('campo,valor',[('vl_interc','99'),('cantidad_operaciones',0),('cantidad_operaciones',True)])
def test_canje_no_admite_medida_principal_contradictoria(campo,valor):
    d=con_canje();proy(d,'G58')['detalle'][campo]=valor
    with pytest.raises(ValueError,match='Medida principal'):grafo(d)


def test_integracion_rechaza_cobertura_de_otra_jornada():
    b,c,r=datos_carta(carta());c['control_cobertura_canje']={'id_jornada':5160}
    with pytest.raises(ValueError,match='Identidad cobertura Canje'):integrar(b,c,r)


def test_depo_por_fuente_y_tarifa_no_autorizada(monkeypatch):
    from app.services import catalogo_cuentas_host
    monkeypatch.setattr(catalogo_cuentas_host,'cargar_cuentas_host',lambda:{'299095888'})
    t=td(fila(tipo_movimiento='02'))
    a=cierre_depo([archivo()],[grupo(tipo_movimiento='02')],t)
    d=datos_depo(a['depo_inc021']);n=nodos(grafo(d))
    assert n['G100']['valor_evidencia'] is None and len(n['G100']['candidatos'])==3
    assert {x['fuente_host'] for x in n['G100']['candidatos']}=={'HA22','HA26','HA32'}
    assert next(x for x in n['G100']['candidatos'] if x['fuente_host']=='HA32')['valor']=='100'
    assert n['F112']['valor_evidencia']=='10'
    assert n['G116']['valor_evidencia'] is None and n['G116']['candidatos'][0]['valor']=='7460'
    assert n['G116']['estado']=='PENDIENTE_APROBACION_TARIFA_ATM'
    assert all(r['valor_subtotal'] is None for r in grafo(d)['objetivos'])


def test_depo_legacy_no_acredita_cobertura():
    n=nodos(grafo(datos_depo()))
    assert n['F112']['valor_evidencia'] is None and n['F112']['candidatos'][0]['valor']=='10'


def test_exportacion_no_activa_formulas_ni_valores_fg():
    d=con_canje();z=grafo(d);d['plantilla_fix05']=construir(d)
    w=load_workbook(BytesIO(generar(d)),data_only=False)
    try:
        s=w['INC021 SUBTOTALES']; assert s.max_row==20
        assert w['INC021 DEPENDENCIAS'].max_row==len(z['nodos'])+1
        for sh in ('INC021 SUBTOTALES','INC021 DEPENDENCIAS','INC021 CANDIDATOS'):
            assert not any(c.data_type=='f' for row in w[sh] for c in row)
        assert all(w.active[c].value is None for c in ('G58','F75','G95','G96','F57','G65'))
        for a,b in zip(z['objetivos'],list(s.values)[1:]):
            assert b[0]==a['celda'] and b[1]==a['formula'] and b[6] is None
        v=next(r for r in w['INC021 DEPENDENCIAS'].values if r[0]=='G58')
        assert v[5]=='123'
    finally:w.close()
    d['plantilla_fix05']['dependencias_inc021']['objetivos'][0]['valor_subtotal']='9'
    with pytest.raises(ValueError):generar(d)


def test_formulas_y_50_celdas_originales():
    ruta=os.getenv('CONCILIA_INC021_PLANTILLA')
    if not ruta:pytest.skip('Configurar Plantilla Maestra original')
    raw=Path(ruta).read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='c8770ee9f6a2f639fb5dfc99d4e5b451789ef6c9a4ddb8b85d125a024aa9a130'
    w=load_workbook(ruta,read_only=True,data_only=False)
    try:
        s=w['PLANTILLA (2)'];s.reset_dimensions()
        originales={c.coordinate:c.value for row in s.iter_rows() for c in row if c.value is not None}
        for c,f in inc.FORMULAS.items():assert originales[c]==f
        externas={c for c in originales if c[0] in 'FG' and c[1:].isdigit() and isinstance(originales[c],str) and any(x in originales[c] for x in ('[1]CARTA','[2]TOTALES','[3]td cuadre'))}
        assert len(externas)==50 and externas==set(inc.REGLAS_CARTA)|set(inc.REGLAS_CANJE)|set(inc.REGLAS_DEPO)
        for c in inc.BLANCOS_ESTRUCTURALES:assert c not in originales
    finally:w.close()
    assert Path(ruta).read_bytes()==raw


@pytest.mark.parametrize('jornada',[5159,5160])
def test_qa_integracion_inc021_api_exportacion(jornada):
    if os.getenv('CONCILIA_INC021_FIX06_QA')!='1':pytest.skip('Activar CONCILIA_INC021_FIX06_QA=1')
    from app.repositories.database import connection
    from fastapi.testclient import TestClient
    from app.main import app
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_setting('transaction_read_only')")
        assert cur.fetchone()==('concilia_test','on')
    ruta=f'/api/v1/jornadas/{jornada}'
    with TestClient(app,client=('127.0.0.1',50000)) as cli:
        r=cli.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:500]
        m=r.json()['plantilla_fix05'];z=m['dependencias_inc021'];n=nodos(z)
        assert z['id_jornada']==jornada and z['resumen']['celdas_externas']==50
        assert z['canje']['inventario_completo'] is True and len(z['canje']['reglas'])==27
        assert all(x['valor_subtotal'] is None and x['valor_contable'] is None and x['certificado'] is False for x in z['objetivos'])
        assert n['G65']['valor_evidencia'] is None
        if jornada==5159:
            assert len(m['carta_inc021']['reglas'])==13
            assert Decimal(n['G96']['valor_evidencia'])==-Decimal(n['G95']['valor_evidencia'])
        else:
            assert z['canje']['cobertura_persistida_completa'] is True and z['canje']['archivos']==[4580,4582]
            assert Decimal(n['G58']['valor_evidencia'])==Decimal('926222038')
            assert Decimal(n['F112']['valor_evidencia'])==Decimal('96483734')
            assert Decimal(n['F113']['valor_evidencia'])==0
            assert n['G100']['valor_evidencia'] is None and len(n['G100']['candidatos'])==3
        exp=cli.get(ruta+'/plantilla-maestra.xlsx');assert exp.status_code==200,exp.text[:500]
        w=load_workbook(BytesIO(exp.content),data_only=True)
        try:
            assert w['INC021 SUBTOTALES'].max_row==20
            assert w['INC021 DEPENDENCIAS'].max_row==len(z['nodos'])+1
            assert all(w.active[c].value is None for c in inc.CELDAS_OBJETIVO)
            assert all(w.active[c].value is None for c in ('G65','F57','G100','F112','G96'))
        finally:w.close()
        print(f'FIX06 {jornada}:',json.dumps(z['resumen'],ensure_ascii=False))
