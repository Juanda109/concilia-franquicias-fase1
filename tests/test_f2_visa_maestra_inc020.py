"""Projection tests; original documents plus explicit fixtures, not DB acceptance."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import json
import os
import pytest
from openpyxl import Workbook, load_workbook
from app.services.fase2 import visa_maestra_inc020 as m
from app.services.fase2.visa_host_inc020 import proyectar_host,catalogo_visa,confirmar_trm
from app.services.fase2.visa_ss_international_f2 import resumir_ss
from test_f2_visa_host_inc020 import cuentas,evidencia_host,estado_trm,J,FECHA
from test_f2_visa_ss_international import fila,MUESTRAS,_originales


def modelo(*,estado='HOST_DISPONIBLE',trm=True,vss='VSS_PENDIENTE',ss=True):
    t=confirmar_trm(J,FECHA,estado_trm()) if trm else None
    h=proyectar_host(evidencia_host(estado),catalogo_visa(*cuentas()))
    if ss:
        s={**resumir_ss([fila(fecha=FECHA)],id_jornada=J,fecha_contable=FECHA,trm_confirmada=t),'estado':m.PARIDAD,'id_archivo':99,'checksum_sha256':'a'*64,'filas_coincidentes':1}
    else:s=dict(id_jornada=J,fecha_contable=FECHA,id_archivo=None,estado='SS_PENDIENTE',certificado=False,homologado_contablemente=False,total_documental=None,grupos=[],filas=[])
    return m.construir(J,FECHA,control_vss=None,contenido=None,estado_vss=vss,trm=t,trm_estado='TRM_CONFIRMADA' if t else 'SIN_TRM_CONFIRMADA',host=h,ss=s)


@pytest.mark.parametrize('estado',['HOST_DISPONIBLE','HOST_SIN_DETALLE_HISTORICO','HOST_TRAZABILIDAD_INCOMPLETA'])
@pytest.mark.parametrize('trm',[True,False])
def test_ss_independiente(estado,trm):
    x=modelo(estado=estado,trm=trm)
    assert x['vss']['resumen_monetario'] is None and x['international_ss']['total_documental']['neto_usd']=='100.00'
    assert x['international_ss']['total_documental']['neto_cop']==('332696.00' if trm else None)
    assert x['host']['estado_host']==estado and x['diferencia_contable'] is None
    assert x['international_ss']['control_vss']['estado']=='VSS_NO_VALIDADO'
    assert m.preparar(x,J,FECHA)==x


def test_ausencia_no_es_cero():
    x=modelo(ss=False,trm=False)
    assert x['international_ss']['total_documental'] is None and x['trm'] is None
    assert x['vss']['resumen_monetario'] is None


def test_sin_configuracion(monkeypatch):
    monkeypatch.delenv('CONCILIA_ARCHIVOS_ROOT',raising=False)
    x=m.obtener(J,FECHA)
    assert x['estado']=='ALMACENAMIENTO_NO_CONFIGURADO' and x['host'] is None
    assert m.preparar(x,J,FECHA)==x


@pytest.mark.parametrize('k,v',[('id_jornada',2),('fecha_contable','2026-11-13'),('certificado',True),('homologado_contablemente',True),('conciliado_host',True),('diferencia_contable','0'),('estado','CERTIFICADO')])
def test_rechaza_identidad(k,v):
    x=modelo();x[k]=v
    with pytest.raises(ValueError):m.preparar(x,J,FECHA)


@pytest.mark.parametrize('cambio',['vss','ss_total','ss_linea','ss_grupo','ss_control','trm','host_importe','host_duplicado','host_cuenta','host_sintetico','ha32','certificado_anidado'])
def test_rechaza_contrato(cambio):
    x=modelo();s=x['international_ss'];h=x['host'];c=h['host']['HA22']['cuentas']['259095341'];r=c['lineas'][0]
    if cambio=='vss':x['vss']['resumen_monetario']={'liquidacion_neta_usd':'0'}
    elif cambio=='ss_total':s['total_documental']['neto_usd']='0.00'
    elif cambio=='ss_linea':s['filas'][0]['importe_usd']='1.00'
    elif cambio=='ss_grupo':s['grupos'][0]['neto_usd']='0.00'
    elif cambio=='ss_control':s['control_vss']['diferencia_documental_usd']='0.00'
    elif cambio=='trm':x['trm']['version']=2
    elif cambio=='host_importe':c['neto_cop']='0'
    elif cambio=='host_duplicado':c['lineas'].append(deepcopy(r));c['movimientos']+=1
    elif cambio=='host_cuenta':h['cuentas_candidatas'][0]['compartida']=False
    elif cambio=='host_sintetico':r['sintetico']=True
    elif cambio=='ha32':r['saldo_inicial_host_no_atribuido_cop']='5'
    else:s['control_vss']['certificado']=True
    with pytest.raises(ValueError):m.preparar(x,J,FECHA)


@pytest.mark.parametrize('ref',MUESTRAS,ids=['julio','noviembre'])
def test_originales_maestra(ref):
    # Extract literal PDF lines independently, not an assertion against hardcoded output only.
    import fitz
    p,texto=_originales(ref);fecha=ref[3];importes=ref[4]
    with fitz.open(p) as doc:txt=doc[0].get_text(sort=True)
    filas=[]
    for i,(ftsre,signo,importe) in enumerate(zip(('1000804671','9000737875','9000817304'),('CR','DB','DB'),importes),1):
        lineas=[l for l in txt.splitlines() if l.strip().startswith(ftsre+' ')]
        assert len(lineas)==1 and signo in lineas[0] and f'{Decimal(importe):,.2f}' in lineas[0]
        filas.append(fila(i,ftsre,signo,importe,fecha))
    s={**resumir_ss(filas,id_jornada=J,fecha_contable=fecha),'estado':m.PARIDAD,'id_archivo':99,'checksum_sha256':ref[1],'filas_coincidentes':3}
    h=proyectar_host(dict(fecha_contable=fecha,estado='HOST_PENDIENTE',fuentes={},filas=[],certificado=False),catalogo_visa(*cuentas()))
    c=dict(estado=m.PARIDAD,id_archivo=2,checksum_sha256=ref[2],filas_coincidentes=46,certificado=False)
    def construir(texto):return m.construir(J,fecha,control_vss=c,contenido=texto,estado_vss=m.PARIDAD,trm=None,trm_estado='SIN_TRM_CONFIRMADA',host=h,ss=s)
    x=construir(texto);assert x['vss']['estado']==m.VALIDO and x['international_ss']['control_vss']['diferencia_documental_usd']=='0.00'
    assert x['international_ss']['total_documental']['neto_usd']==ref[5]
    y=construir('VSS incompleto');assert y['vss']['estado']=='VSS_BLOQUEADO_DOCUMENTAL' and y['vss']['resumen_monetario'] is None
    assert y['international_ss']['total_documental']==x['international_ss']['total_documental']
    assert y['international_ss']['control_vss']['diferencia_documental_usd'] is None
    assert y['diferencia_contable'] is None


def comprobar_hojas(w,x):
    a,b,d=(w[k] for k in ('VISA INC020','VISA SS DETALLE','VISA HOST TRAZA'))
    filas=list(a.values)[1:];s=x['international_ss'] or {};v=x['vss'] or {};h=x['host'] or {}
    assert any(r[:4]==('VISA',x['estado'],'Diferencia contable',None) for r in filas)
    assert any(r[:4]==('VSS',v.get('estado'),'Fecha reporte',v.get('fecha_reporte')) for r in filas)
    for k,val in (s.get('total_documental') or {}).items():assert any(r[:4]==('SS',s['estado'],k,val) for r in filas)
    for k,val in (v.get('resumen_monetario') or {}).items():assert any(r[:4]==('VSS',v['estado'],k,val) for r in filas)
    assert sum(r[0]=='LINEA' for r in list(b.values)[1:])==len(s.get('filas',[]))
    assert sum(r[0]=='GRUPO' for r in list(b.values)[1:])==len(s.get('grupos',[]))
    assert sum(r[0]=='CUENTA' for r in list(d.values)[1:])==len(h.get('cuentas_candidatas',[]))
    assert sum(r[0]=='LINEA' for r in list(d.values)[1:])==sum(len(c['lineas']) for f in h.get('host',{}).values() for c in f['cuentas'].values())
    assert not any(c.data_type=='f' for hoja in (a,b,d) for row in hoja for c in row)


@pytest.mark.parametrize('ss,trm',[(True,True),(True,False),(False,False)])
def test_exportacion_literal(ss,trm):
    x=modelo(ss=ss,trm=trm);w=Workbook();m.agregar_hojas(w,x);b=BytesIO();w.save(b);w.close()
    r=load_workbook(BytesIO(b.getvalue()));comprobar_hojas(r,x);r.close()


def test_v12_no_cambia_visa_v7_ni_otros_importes():
    from app.services.fase2.evidencia_v12 import integrar
    b=dict(id_jornada=J,fecha_contable=FECHA,certificado=False,cuentas=[dict(cuenta='259095341',valor_franquicia=None,diferencia_original=None)])
    cred=dict(id_jornada=J,certificado=False,filas=[],visa_cuentas_origen_v7=[dict(cuenta='259095341',valor_origen='12.00',fuentes=['CAET','CANT'])])
    red=dict(id_jornada=J,certificado=False,diagnostico_pmd_inc59=dict(id_jornada=J,certificado=False,detalle_niveles=[]))
    antes=integrar(b,cred,red);x=modelo();despues=integrar(b,cred,red,diagnostico_visa=x)
    assert despues['cuentas']==antes['cuentas'] and despues['evidencia_v12']['visa_inc020']==x
    assert {k:v for k,v in despues['evidencia_v12'].items() if k!='visa_inc020'}=={k:v for k,v in antes['evidencia_v12'].items() if k!='visa_inc020'}


def test_fix05_no_cambia_partidas(tmp_path):
    from app.services.fase2.partidas_maestra_fix05 import construir,CATALOGO
    from app.services.fase2.formulas_credibanco_inc45 import FORMULAS
    from test_f2_depo_maestra_inc021 import CUENTAS
    cat=json.loads(CATALOGO.read_text(encoding='utf-8'));p=tmp_path/'inc44.json'
    p.write_text(json.dumps({'reglas':[x for x in cat['filas'] if x['fila'] in FORMULAS]}),encoding='utf-8')
    b=dict(id_jornada=J,fecha_contable=FECHA,certificado=False,cuentas=[dict(cuenta=c,host={},evidencia_origen_v12=[]) for c in CUENTAS],evidencia_v12={})
    a=construir(b,inc44=p);b['evidencia_v12']['visa_inc020']=modelo();z=construir(b,inc44=p)
    assert len(z['partidas'])==43 and len(z['resumen'])==29
    assert {k:v for k,v in a.items() if k!='visa_inc020'}=={k:v for k,v in z.items() if k!='visa_inc020'}
    assert z['visa_inc020']==b['evidencia_v12']['visa_inc020']


def _qa():
    if os.getenv('CONCILIA_VISA_MAESTRA_QA')!='1':pytest.skip('Activar CONCILIA_VISA_MAESTRA_QA=1')
    from app.repositories.database import connection
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');cur.execute("SELECT current_database(),current_setting('transaction_read_only')")
        assert tuple(cur.fetchone())==('concilia_test','on')


QA=[(5160,'2026-11-30','VSS_BLOQUEADO_DOCUMENTAL','HOST_DISPONIBLE',4585,'2169.79'),
    (5159,'2026-11-09','VSS_PENDIENTE','HOST_SIN_DETALLE_HISTORICO',4573,'-1244248.03'),
    (3836,'2026-10-26','VSS_BLOQUEADO_DOCUMENTAL','HOST_SIN_DETALLE_HISTORICO',3459,'900.00'),
    (5061,'2026-11-20','VSS_PENDIENTE','HOST_PENDIENTE',None,None)]


def comprobar_qa(x,j,fecha,vss,host,archivo,neto):
    assert m.preparar(x,j,fecha)==x and x['diferencia_contable'] is None
    assert x['vss']['estado']==vss and x['vss']['resumen_monetario'] is None
    h=x['host'];assert h['estado_host']==host and len(h['cuentas_candidatas'])==8 and sum(c['compartida'] for c in h['cuentas_candidatas'])==7
    s=x['international_ss'];assert s['id_archivo']==archivo and s['control_vss']['estado']=='VSS_NO_VALIDADO'
    assert s['control_vss']['diferencia_documental_usd'] is None
    if archivo is None:assert s['estado']=='SS_PENDIENTE' and s['total_documental'] is None
    else:
        assert s['estado']==m.PARIDAD and Decimal(s['total_documental']['neto_usd'])==Decimal(neto)
        if j==5160:
            assert x['trm']['trm_aplicada']=='3326.9600' and x['trm']['version']==1
            assert s['total_documental']['neto_cop']==m.convertir_cop(neto,'3326.9600')
            assert {f:z['filas_coincidentes'] for f,z in h['trazabilidad_host'].items()}=={'HA22':12,'HA26':1,'HA32':2257}
        else:
            assert x['trm'] is None and s['total_documental']['neto_cop'] is None
    if j==3836:assert x['vss']['motivo']=='Neto de pagina VSS-120 no coincide'
    if j==5160:assert x['vss']['motivo']=='Identidad documental incompleta'


@pytest.mark.parametrize('ref',QA,ids=[str(x[0]) for x in QA])
def test_qa_visa_maestra_fuentes(ref):
    _qa();j,fecha,*_=ref;x=m.obtener(j,fecha);comprobar_qa(x,*ref)
    print('VISA MAESTRA:',j,x['vss']['estado'],x['international_ss']['estado'],x['host']['estado_host'])


@pytest.mark.parametrize('ref',QA[:2],ids=[str(x[0]) for x in QA[:2]])
def test_qa_visa_maestra_api_exportacion(ref):
    _qa();j,fecha,*_=ref
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app,client=('127.0.0.1',50000)) as cliente:
        ruta=f'/api/v1/jornadas/{j}'
        r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        data=r.json();modelo=data['plantilla_fix05'];x=modelo['visa_inc020']
        assert x==data['evidencia_v12']['visa_inc020'] and len(modelo['partidas'])==43 and len(modelo['resumen'])==29
        comprobar_qa(x,*ref)
        e=cliente.get(ruta+'/plantilla-maestra.xlsx');assert e.status_code==200,e.text[:1000] if e.status_code!=200 else ''
        w=load_workbook(BytesIO(e.content));comprobar_hojas(w,x);w.close()
        # The separate strict INC020 endpoint still rejects the invalid VSS.
        if j==5160:assert cliente.get(ruta+'/visa/diagnostico-host').status_code==409
