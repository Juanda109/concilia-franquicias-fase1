"""INC68 projection: real comparator, controlled inputs, and explicit QA acceptance."""
import os
from copy import deepcopy
from io import BytesIO
from openpyxl import Workbook, load_workbook
import pytest
from app.services.fase2.redeban_maestra_inc68 import preparar, obtener, agregar_hojas, CABECERA, CABECERA_TRAZA
from app.services.fase2.integracion_redeban_host_inc68 import diagnosticar_jornada
from app.services.fase2.evidencia_v12 import integrar

J=5160
F='2026-11-30'
C='299095508'
V='a'*64


def reporte():
    return dict(id_jornada=J,fecha_contable=F,certificado=False,
        diagnostico_pmd_inc59=dict(id_jornada=J,certificado=False,detalle_niveles=[]),
        diagnostico_redeban_inc64=dict(id_jornada=J,certificado=False,version_catalogo=V,
            cantidad_filas=2,detalle=[dict(cuenta_contable=C,fila_excel=4,estado='CALCULO_DIAGNOSTICO',neto_diagnostico='10.25'),
            dict(cuenta_contable=C,fila_excel=5,estado='OPERANDOS_NO_RESUELTOS',neto_diagnostico=None)]))


def resultado(estado='HOST_DISPONIBLE'):
    r=reporte()
    host=[dict(cuenta=C,centro='0017',fuente='HA22',id_archivo=4577,linea=2,
               fecha_contable=F,fecha_movimiento='2026-11-27',clacon='PCR',numas='1',numap='2',
               debe='10.25',haber='0',sintetico=False),dict(fuente='HA32')]
    cat={C:dict(centro='0017',regla_consulta='ANTERIOR_INICIO',fuente_host='HA22')}
    hom={C:dict(franquicia_relacionada='REDEBAN',estado_homologacion='PENDIENTE_VALIDACION_MONETARIA')}
    x=diagnosticar_jornada(J,consultar_reporte=lambda _:r,leer_host=lambda _:(F,host if estado=='HOST_DISPONIBLE' else [],estado),catalogo=cat,homologaciones=hom)
    x.update(version_catalogo=V,cantidad_filas_estructura=2)
    if estado!='HOST_PENDIENTE':
        x['trazabilidad_host']={f:dict(id_archivo=a,estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA' if estado=='HOST_DISPONIBLE' else 'COBERTURA_DETALLE_INCOMPLETA',esperados=1,filas_coincidentes=1 if estado=='HOST_DISPONIBLE' else 0) for f,a in zip(('HA22','HA26','HA32'),(4577,4578,4579))}
    return x


def test_proyeccion_motor_real_sin_importes():
    x=resultado(); antes=deepcopy(x); m=preparar(x,J,F)
    assert x==antes and preparar(m,J,F)==m
    c=m['cuentas'][0]
    assert c['estado']=='PENDIENTE_OPERANDOS_REDEBAN'
    assert c['filas_redeban']==[4] and c['filas_redeban_pendientes']==[5]
    assert c['host_origen'][0]['fecha_movimiento']=='2026-11-27'
    assert c['neto_redeban'] is c['neto_host'] is c['diferencia'] is None
    assert m['host_ha32_excluido_de_suma']==1 and m['diferencias_calculadas']==0


@pytest.mark.parametrize('estado',['HOST_PENDIENTE','HOST_SIN_DETALLE_HISTORICO','HOST_TRAZABILIDAD_INCOMPLETA','HOST_SIN_DETALLE'])
def test_bloqueos_sin_cero(estado):
    m=preparar(resultado(estado),J,F)
    assert m['estado']==estado and m['cuentas']==[] and m['host_ha32_excluido_de_suma'] is None
    assert m['diferencias_calculadas']==0 and m['certificado'] is False


def test_sin_catalogo_no_invoca_motor(monkeypatch):
    def prohibido(*a,**kw): raise AssertionError('No debe consultar Host')
    monkeypatch.setattr('app.services.fase2.integracion_redeban_host_inc68.diagnosticar_jornada',prohibido)
    r=reporte();r.pop('diagnostico_redeban_inc64')
    m=obtener(r,J,F)
    assert m['estado']=='CATALOGO_REGLAS_NO_VINCULADO' and m['cuentas']==[]
    assert preparar(m,J,F)==m
    assert preparar(None,J,F)['estado']=='SIN_DIAGNOSTICO_INC68'


def test_reutiliza_reporte_y_no_autoriza(monkeypatch):
    r=reporte(); llamadas=[]
    def motor(j,**kw):
        assert j==J and set(kw)=={'consultar_reporte'} and kw['consultar_reporte'](j) is r
        llamadas.append(j);return resultado()
    monkeypatch.setattr('app.services.fase2.integracion_redeban_host_inc68.diagnosticar_jornada',motor)
    assert obtener(r,J,F)['cuentas'][0]['estado']=='PENDIENTE_OPERANDOS_REDEBAN'
    assert llamadas==[J]


@pytest.mark.parametrize('campo,valor',[('id_jornada',5159),('fecha_contable','2026-11-09'),('certificado',True),('diferencias_calculadas',1),('version_catalogo',None),('cantidad_filas_estructura',-1),('host_ha32_excluido_de_suma',2),('estado','OTRO'),('trazabilidad_host',{}),('cuentas',[])])
def test_rechaza_contrato_incompatible(campo,valor):
    x=resultado();x[campo]=valor
    with pytest.raises(ValueError):preparar(x,J,F)


@pytest.mark.parametrize('campo,valor',[('neto_redeban','0'),('neto_host','0'),('diferencia','0'),('certificado',True),('estado','CONCILIACION_DIAGNOSTICA'),('cantidad_host',2),('filas_redeban_pendientes',[4]),('fecha_jornada','2026-11-09')])
def test_rechaza_cuenta_incompatible(campo,valor):
    x=resultado();x['cuentas'][0][campo]=valor
    with pytest.raises(ValueError):preparar(x,J,F)


def test_rechaza_duplicados_y_origen_ajeno():
    x=resultado();x['cuentas'].append(deepcopy(x['cuentas'][0]))
    with pytest.raises(ValueError):preparar(x,J,F)
    x=resultado();x['cuentas'][0]['host_origen'][0]['id_archivo']=999
    with pytest.raises(ValueError):preparar(x,J,F)


def test_v12_conserva_importes_y_evidencia_inc64():
    b=dict(id_jornada=J,fecha_contable=F,certificado=False,cuentas=[dict(cuenta=C,valor_franquicia=None,diferencia_original=None)])
    cred=dict(id_jornada=J,fecha_contable=F,certificado=False,filas=[])
    r=reporte();m=preparar(resultado(),J,F)
    antes=integrar(b,cred,r);despues=integrar(b,cred,r,cruce_redeban=m)
    assert despues['cuentas']==antes['cuentas'] and despues['evidencia_v12']['redeban_inc68']==m
    assert {k:v for k,v in despues['evidencia_v12'].items() if k!='redeban_inc68'}=={k:v for k,v in antes['evidencia_v12'].items() if k!='redeban_inc68'}
    assert 'evidencia_origen_v12' not in b['cuentas'][0]


def comprobar_hojas(w,m):
    s=w['REDEBAN INC68'];t=w['REDEBAN HOST TRAZA']
    assert list(next(s.values))==CABECERA and list(next(t.values))==CABECERA_TRAZA
    assert s['C2'].value==m['estado'] and s['K2'].value==m['id_jornada'] and s['M2'].value==m['version_catalogo']
    assert s['O2'].value==m['host_ha32_excluido_de_suma'] and s.max_row==len(m['cuentas'])+2
    for i,c in enumerate(m['cuentas'],3):
        assert [s.cell(i,j).value for j in range(1,11)]==[c['cuenta'],c['regla_fecha'],c['estado'],c['cantidad_redeban'],c['cantidad_redeban_pendientes'],c['cantidad_host'],None,None,None,'NO']
    assert not any(c.data_type=='f' for hoja in (s,t) for row in hoja for c in row)
    fuentes={r[2]:r for r in list(t.values)[1:] if r[0]=='FUENTE'}
    assert set(fuentes)==set(m['trazabilidad_host'])
    for f,z in m['trazabilidad_host'].items():assert fuentes[f][3]==z['id_archivo'] and fuentes[f][8]==z['estado']
    assert sum(r[0]=='MOVIMIENTO' for r in list(t.values)[1:])==sum(len(c['host_origen']) for c in m['cuentas'])


@pytest.mark.parametrize('estado',['HOST_DISPONIBLE','HOST_SIN_DETALLE_HISTORICO','HOST_PENDIENTE'])
def test_exportacion_literal(estado):
    m=preparar(resultado(estado),J,F);w=Workbook();agregar_hojas(w,m)
    b=BytesIO();w.save(b);w.close();r=load_workbook(BytesIO(b.getvalue()));comprobar_hojas(r,m);r.close()


@pytest.mark.parametrize('jornada,estado',[(5160,'DIAGNOSTICO_NO_CERTIFICADO'),(5159,'HOST_SIN_DETALLE_HISTORICO')])
def test_qa_redeban_maestra_api_exportacion(jornada,estado):
    if os.getenv('CONCILIA_REDEBAN_MAESTRA_QA')!='1':pytest.skip('Activar CONCILIA_REDEBAN_MAESTRA_QA=1')
    from fastapi.testclient import TestClient
    from app.main import app
    from app.repositories.database import connection
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');cur.execute('SELECT current_database()');assert cur.fetchone()[0]=='concilia_test'
    with TestClient(app,client=('127.0.0.1',50000)) as cliente:
        ruta=f'/api/v1/jornadas/{jornada}'
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        data=r.json();modelo=data['plantilla_fix05'];m=modelo['redeban_inc68']
        assert m==data['evidencia_v12']['redeban_inc68']==preparar(m,jornada,data['fecha_contable'])
        assert m['estado']==estado and m['diferencias_calculadas']==0 and m['certificado'] is False
        assert data['certificado'] is modelo['certificado'] is False
        assert len(modelo['resumen'])==29 and len(modelo['partidas'])==43
        if jornada==5160:
            assert len(m['cuentas'])==19 and m['host_ha32_excluido_de_suma']==2257
            assert {f:z['filas_coincidentes'] for f,z in m['trazabilidad_host'].items()}=={'HA22':12,'HA26':1,'HA32':2257}
        else:
            assert m['cuentas']==[] and m['host_ha32_excluido_de_suma'] is None
        x=cliente.get(ruta+'/plantilla-maestra.xlsx');assert x.status_code==200,x.text[:1000] if x.status_code!=200 else ''
        w=load_workbook(BytesIO(x.content));comprobar_hojas(w,m);w.close()
        print('REDEBAN MAESTRA:',jornada,estado,len(m['cuentas']),'cuentas; 0 diferencias autorizadas')


def test_v12_no_mezcla_catalogos():
    b=dict(id_jornada=J,fecha_contable=F,certificado=False,cuentas=[dict(cuenta=C)])
    cred=dict(id_jornada=J,fecha_contable=F,certificado=False,filas=[])
    r=reporte();m=preparar(resultado(),J,F);m['version_catalogo']='b'*64
    with pytest.raises(ValueError,match='Catalogo'):integrar(b,cred,r,cruce_redeban=m)


def test_fix05_conserva_modelo_existente(tmp_path):
    import json
    from app.services.fase2.partidas_maestra_fix05 import construir, CATALOGO
    from app.services.fase2.formulas_credibanco_inc45 import FORMULAS
    from test_f2_depo_maestra_inc021 import datos
    cat=json.loads(CATALOGO.read_text(encoding='utf-8'))
    # Controlled INC44 fixture from the six real V13 literal rules, not production INC44.
    p=tmp_path/'inc44_prueba.json';p.write_text(json.dumps({'reglas':[x for x in cat['filas'] if x['fila'] in FORMULAS]}),encoding='utf-8')
    b=datos();a=construir(b,inc44=p);b['evidencia_v12']['redeban_inc68']=preparar(resultado(),J,F)
    z=construir(b,inc44=p)
    assert len(z['partidas'])==43 and len(z['resumen'])==29
    assert z['redeban_inc68']==b['evidencia_v12']['redeban_inc68']
    assert {k:v for k,v in z.items() if k!='redeban_inc68'}=={k:v for k,v in a.items() if k!='redeban_inc68'}
    b['evidencia_v12']['redeban_inc68']['cuentas'][0]['cuenta']='999999999'
    with pytest.raises(ValueError,match='universo'):construir(b,inc44=p)
