"""FIX08: pruebas deterministas y aceptacion real de solo lectura."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import hashlib
import os
import pytest
from openpyxl import Workbook

from app.services.fase2 import visa_maestra_inc020 as maestra
from app.services.fase2.integracion_vss_inc018 import convertir_cop, integrar_vss
from app.services.fase2.parser_vss_integral_inc018 import ErrorVSSIntegral
from app.services.fase2.visa_host_inc020 import validar_meta_vss, validar_detalle_vss
from app.services.fase2.visa_ss_international_f2 import resumir_ss, validar_detalle_ss
from test_f2_ref_visa_vss120 import muestra, ejecutar, ORIGINALES
from test_f2_visa_host_inc020 import meta, detalle, J, FECHA
from test_f2_visa_maestra_inc020 import modelo
from test_f2_visa_ss_international import fila, trm as trm_ss, F, meta as meta_ss, persistida


@pytest.mark.parametrize('importe,tasa',[(1.25,'4000'),(True,'4000'),(None,'4000'),('1.001','4000'),('NaN','4000'),('Infinity','4000'),('1.00',1.2345),('1.00',True),('1.00','4000.00001'),('1.00','0'),('1.00','-1'),('1.00','100000000000000')])
def test_conversion_rechaza_operandos(importe,tasa):
    with pytest.raises(ValueError): convertir_cop(importe,tasa)


@pytest.mark.parametrize('importe,tasa,esperado',[
    ('2169.79','3326.9600','7218804.54'),('0.01','0.5000','0.01'),('-0.01','0.5000','-0.01'),
    ('999999999999999999.99','99999999999999.9999','99999999999999999899000000000000.00')])
def test_conversion_exacta(importe,tasa,esperado):
    assert convertir_cop(importe,tasa)==esperado


def test_trm_jornada_bool_no_es_identidad():
    t=dict(estado='TRM_CONFIRMADA',confirmada=True,id_jornada=True,fecha_referencia=FECHA,version=1,trm_aplicada='3326.9600')
    with pytest.raises(ValueError): ejecutar(muestra(),t)
    with pytest.raises(ValueError): resumir_ss([fila()],id_jornada=1,fecha_contable=F,trm_confirmada={**trm_ss(),'id_jornada':True})


@pytest.mark.parametrize('campo',['id_jornada','vigentes','vigente_del_archivo'])
def test_identidad_vss_bool(campo):
    with pytest.raises(ValueError): validar_meta_vss(J,FECHA,[{**meta(),campo:True}])


def test_detalle_vss_vacio_no_acredita_cobertura():
    with pytest.raises(ValueError): validar_detalle_vss({**meta(),'total_registros':0},[],[])


def test_detalle_vss_y_ss_no_aceptan_conteo_bool():
    r,p=detalle()
    with pytest.raises(ValueError): validar_detalle_vss({**meta(),'total_registros':True},[r],[p])
    s=fila()
    with pytest.raises(ValueError): validar_detalle_ss({**meta_ss(),'total_registros':True},[s],[persistida(s)])


def test_seccion_adquirente_no_se_hereda():
    t=muestra().replace('NET SETTLEMENT AMOUNT 94.00CR','ACQUIRER TRANSACTIONS\nNET SETTLEMENT AMOUNT 94.00CR',1)
    t=t.replace('ACQUIRER TRANSACTIONS\nTOTAL INTERCHANGE 9','TOTAL INTERCHANGE 9',1)
    with pytest.raises(ErrorVSSIntegral): ejecutar(t)


def proyectar(texto):
    x=modelo(ss=False)
    control=dict(estado=maestra.PARIDAD,id_archivo=2,checksum_sha256='a'*64,filas_coincidentes=8,certificado=False)
    return maestra.construir(J,FECHA,control_vss=control,contenido=texto,estado_vss=maestra.PARIDAD,trm=x['trm'],trm_estado=x['trm_estado'],host=x['host'],ss=x['international_ss'])


def test_inventario_integral_y_exportacion():
    x=proyectar(muestra());v=x['vss'];d=v['cobertura_documental']
    assert v['estado']==maestra.VALIDO and d['validacion_integral'] is True
    assert d['paginas_encontradas']==4 and d['paginas_faltantes']==d['paginas_duplicadas']==[]
    assert d['paginas_con_identidad_incompleta']==d['paginas_con_controles_incompletos']==0
    assert [p['neto_usd'] for p in d['medidas_por_pagina']]==['98.00','-3.00']
    assert x['diferencia_contable'] is None and x['certificado'] is False
    w=Workbook();maestra.agregar_hojas(w,x);e=w['VSS COBERTURA'];rows=list(e.values)
    assert sum(r[0]=='MEDIDA' for r in rows)==8
    assert sum(r[0]=='CONTROL_MONETARIO' for r in rows)==3
    assert any(r[0]=='MEDIDA' and r[4]==2 and r[6]=='neto_usd' and r[7]=='-3.00' for r in rows)
    assert all(c.data_type!='f' for row in e for c in row);w.close()


@pytest.mark.parametrize('cambio',['identidad','control','duplicada','ausente','contradictoria','monetario'])
def test_inventario_bloqueado_no_publica_medidas(cambio):
    t=muestra()
    if cambio=='identidad':t=t.replace('REPORTING FOR: 123 TEST ENTITY  INTERNATIONAL SETTLEMENT SERVICE','',1)
    elif cambio=='control':t=t.replace('TOTAL ACQUIRER INTERCHANGE','OTRO TOTAL',1)
    elif cambio=='duplicada':t=t.replace('REPORT ID: VSS-120 PAGE: 2','REPORT ID: VSS-120 PAGE: 1')
    elif cambio=='ausente':t=t.split('REPORT ID: VSS-120 PAGE: 2')[0]
    elif cambio=='contradictoria':t=t.replace('SETTLEMENT CURRENCY: USD','SETTLEMENT CURRENCY: USD\nSETTLEMENT CURRENCY: COP',1)
    else:t=t.replace('100.00 5.00 95.00CR','100.00 5.00 94.00CR',1)
    x=proyectar(t);v=x['vss'];d=v['cobertura_documental']
    assert v['estado']=='VSS_BLOQUEADO_DOCUMENTAL' and v['resumen_monetario'] is None
    assert d['validacion_integral'] is False and d['medidas_por_pagina']==[] and d['netos_control']==[] and d['ventas_control'] is None
    if cambio=='identidad':assert d['paginas_con_identidad_incompleta']==1
    if cambio=='control':assert d['paginas_con_controles_incompletos']==1
    if cambio=='duplicada':assert d['paginas_duplicadas']==[['VSS-120',1]]
    if cambio=='ausente':assert d['paginas_faltantes']==[['VSS-120',2]]
    if cambio=='contradictoria':assert d['paginas'][0]['campos_contradictorios']==['moneda_liquidacion']
    assert x['international_ss']['control_vss']['estado']=='VSS_NO_VALIDADO'


@pytest.mark.parametrize('cambio',['huella','conteo','pagina','linea','medida','estado','fecha','moneda','agregado','neto','ventas','certificado'])
def test_rechaza_inventario_alterado(cambio):
    x=proyectar(muestra());v=x['vss'];d=v['cobertura_documental']
    if cambio=='huella':d['checksum_sha256']='b'*64
    elif cambio=='conteo':d['paginas_encontradas']=9
    elif cambio=='pagina':d['paginas'][0]['pagina']=2
    elif cambio=='linea':d['paginas'][0]['controles']['NET SETTLEMENT AMOUNT']=[0]
    elif cambio=='medida':d['medidas_por_pagina'][0]['neto_usd']='99.00'
    elif cambio=='estado':d['validacion_integral']=False
    elif cambio=='fecha':d['paginas'][0]['fecha_reporte']='14NOV26'
    elif cambio=='moneda':d['paginas'][0]['moneda_liquidacion']='COP'
    elif cambio=='agregado':v['resumen_monetario']['interchange_credito_usd']='101.00'
    elif cambio=='neto':
        v['resumen_monetario']['liquidacion_neta_usd']='100.00'
        v['resumen_monetario']['liquidacion_neta_cop']=convertir_cop('100.00',x['trm']['trm_aplicada'])
    elif cambio=='ventas':v['resumen_monetario']['clearing_ventas_cop']='0.00'
    else:d['certificado']=True
    with pytest.raises(ValueError):maestra.preparar(x,J,FECHA)


@pytest.mark.parametrize('variable,huella,fecha,esperado',ORIGINALES,ids=['julio','noviembre'])
def test_inventario_original(variable,huella,fecha,esperado):
    p=Path(os.environ[variable]);b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==huella
    x=proyectar(b.decode('utf-8-sig'));v=x['vss'];d=v['cobertura_documental']
    assert v['estado']==maestra.VALIDO and d['validacion_integral'] is True
    assert d['paginas_encontradas']==4 and d['paginas_con_controles_incompletos']==0
    assert v['fecha_reporte']==fecha and v['resumen_monetario']['liquidacion_neta_usd']==esperado[0]


def test_api_error_integridad_no_publica():
    pytest.importorskip('psycopg')
    from fastapi import HTTPException
    from app.api import visa_documental_inc018 as api
    from unittest.mock import patch
    with patch.object(api,'recuperar_vss',side_effect=ValueError('Cobertura VSS incompleta')),patch.object(api,'integrar_vss') as motor:
        with pytest.raises(HTTPException) as e:api.consultar_visa_documental(1)
        assert e.value.status_code==409 and not motor.called


def test_api_una_instantanea_solo_lectura():
    pytest.importorskip('psycopg')
    from app.api import visa_documental_inc018 as api
    from unittest.mock import MagicMock, patch
    conn=MagicMock();cur=MagicMock();tcur=MagicMock();cm=MagicMock()
    cm.__enter__.return_value=conn
    conn.cursor.side_effect=[cur,tcur];cur.__enter__.return_value=cur;tcur.__enter__.return_value=tcur
    control={'id_archivo':2};estado={'estado':'SIN_TRM_CONFIRMADA'}
    with patch.object(api,'connection',return_value=cm) as abrir,patch.object(api,'_fecha_cursor',return_value=FECHA),patch.object(api,'leer_vss_cursor',return_value=(control,'texto')) as leer,patch.object(api,'consultar_trm_cursor',return_value=estado) as tasa:
        assert api.recuperar_vss(1)==(control,FECHA,'texto',estado)
    abrir.assert_called_once_with();cur.execute.assert_called_once_with('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
    leer.assert_called_once_with(cur,1,FECHA,os.environ.get('CONCILIA_ARCHIVOS_ROOT'));tasa.assert_called_once_with(tcur,1)


@pytest.mark.parametrize('j,fecha,archivo,motivo',[(5160,'2026-11-30',4586,'Identidad documental incompleta'),(3836,'2026-10-26',3460,'Neto de pagina VSS-120 no coincide')])
def test_qa_fix08_vss_cobertura(j,fecha,archivo,motivo):
    if os.getenv('CONCILIA_VISA_FIX08_QA')!='1':pytest.skip('Activar CONCILIA_VISA_FIX08_QA=1')
    from test_f2_visa_maestra_inc020 import _qa
    from fastapi.testclient import TestClient
    from app.main import app
    _qa();x=maestra.obtener(j,fecha);v=x['vss'];d=v['cobertura_documental']
    assert v['estado']=='VSS_BLOQUEADO_DOCUMENTAL' and v['id_archivo']==archivo and v['motivo']==motivo
    assert d['validacion_integral'] is False and d['medidas_por_pagina']==[] and v['resumen_monetario'] is None
    assert x['international_ss']['estado']==maestra.PARIDAD and x['diferencia_contable'] is None
    if j==5160:assert d['filas_coincidentes']==4 and d['paginas_con_identidad_incompleta']>0
    else:assert d['filas_coincidentes']==46
    with TestClient(app,client=('127.0.0.1',50000)) as cliente:
        ruta=f'/api/v1/jornadas/{j}'
        r=cliente.get(ruta+'/visa/documental-integral');assert r.status_code==409
        if j==5160:
            r=cliente.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
            assert r.json()['plantilla_fix05']['visa_inc020']['vss']==v
            from openpyxl import load_workbook
            from io import BytesIO
            e=cliente.get(ruta+'/plantilla-maestra.xlsx');assert e.status_code==200
            w=load_workbook(BytesIO(e.content));assert 'VSS COBERTURA' in w.sheetnames
            assert not any(row[0]=='MEDIDA' for row in w['VSS COBERTURA'].values);w.close()
    print('FIX08 VSS:',j,archivo,'filas F1:',d['filas_coincidentes'],'paginas:',d['paginas_encontradas'],'motivo:',motivo,'sin homologar')
