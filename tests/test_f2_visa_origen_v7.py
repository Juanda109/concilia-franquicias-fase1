from decimal import Decimal
import pytest
from app.services.fase2.visa_cuentas_origen_v7 import construir_origen_visa, tasa_as4, VALE, COMISION
from app.services.fase2.cierre_credibanco_v67 import agrupar_depo, construir_cierre
from app.services.fase2.reporte_credibanco_productivo import construir

FECHA='2026-11-30'
IDS={'CAET':1,'CANT':2,'DEPO':3}
CUENTAS={'259095341','299095303','299095888'}

def canje(cuenta=VALE, comision='', tx='06', cod_error='00', id_archivo=1, **kw):
    return dict(id_archivo=id_archivo,tipo_archivo='CAET' if id_archivo==1 else 'CANT',fecha_contable=FECHA,
        cuenta=cuenta,cuentas_comisiones=comision,tx=tx,cod_error=cod_error,cantidad=1,
        nulos_total=0,total_valor=Decimal('50000'),nulos_interc=0,total_intercambio=Decimal('49000'),
        nulos_comision=0,total_comision=Decimal('7450'),**kw)

def depo(tipo='06', total='50000', interc='1000', interc2='49000', tasa='1000', oficina='0090', amex='', **kw):
    return dict(id_archivo=3,fecha_contable=FECHA,concepto='',tipo_movimiento=tipo, cod_oficina=oficina,
        indicador_cash_back='000',amex_nacional=amex,cantidad=1,valores_invalidos=0,nulos_tasa=0,
        nulos_valor_intercambio=0,valor_total_crudo=total,valor_intercambio_crudo=interc,
        valor_intercambio_2_crudo=interc2,tasa_intercambio_cruda=tasa,**kw)

def motor(c=(), d=(), ids=IDS, cuentas=CUENTAS, inconsistencias=()):
    return {x['cuenta']:x for x in construir_origen_visa(canje=c,depo=agrupar_depo(d,{3}),
        ids_validos=ids,cuentas_activas=cuentas,inconsistencias=inconsistencias)}

@pytest.mark.parametrize('tipo,esperado',[('02','1000'),('06','1000'),('26','-1000'),('42','1000')])
def test_as4_segundo_intercambio_y_signo(tipo,esperado):
    assert tasa_as4('50000','49000',tipo)==Decimal(esperado)

@pytest.mark.parametrize('a,b',[(None,'0'),('0',None),('a','0'),('NaN','0'),(1.1,'0'),(True,'0')])
def test_as4_invalido_no_cero(a,b):
    assert tasa_as4(a,b,'06') is None

def test_vale_en_ambos_archivos_sin_sumar_comision():
    r=motor([canje(),canje(id_archivo=2)])['259095341']
    assert r['valor_origen']=='100000' and r['intercambio_origen']=='98000' and r['registros']==2
    assert r['archivos']==[1,2] and r['cantidad_origen']==2 and not r['homologado'] and r['diferencia'] is None

def test_comision_independiente_cuenta_canje_principal():
    r=motor([canje(cuenta='017-CANJE RECIBIDO TARJETA CREDITO',comision=COMISION,tx='02')])['299095303']
    assert r['valor_origen']=='7450' and r['intercambio_origen'] is None
    assert r['medida']=='COMISION_EXITOSA_CREDITO_ELECTRONICO'

def test_ausencia_no_es_importe_cero():
    r=motor(); assert all(x['estado']=='SIN_MOVIMIENTOS_CLASIFICADOS' for x in r.values())
    assert all(x['valor_origen'] is None and x['intercambio_origen'] is None and x['registros']==0 for x in r.values())

def test_incompleto_canje_no_muestra_parcial():
    r=motor([canje(),{**canje(id_archivo=2),'total_valor':None,'nulos_total':1}])['259095341']
    assert r['valor_origen'] is None and r['estado']=='IMPORTE_INCOMPLETO'

@pytest.mark.parametrize('tx,error',[('Totales','00'),('03','00'),('06','S')])
def test_no_control_ni_error(tx,error):
    r=motor([canje(tx=tx,cod_error=error)])['259095341']
    assert r['estado']=='CLASIFICACION_INCONSISTENTE' and r['valor_origen'] is None

def test_depo_internacional_cero_real():
    r=motor(d=[depo(interc2='50000',tasa='0')])['299095888']
    assert Decimal(r['intercambio_origen'])==0 and r['registros']==1 and r['valor_origen'] is None
    assert r['estado']=='ORIGEN_CALCULADO_PENDIENTE_HOMOLOGACION'

def test_depo_signos_control_nacional_no_se_imputa():
    rows=[depo(),depo(tipo='26',tasa='-1000'),depo(oficina='0017'),depo(tipo='05'),depo(amex='AMEX INTERNACIONAL',oficina='0017')]
    r=motor(d=rows)['299095888'];assert Decimal(r['intercambio_origen'])==1000 and r['registros']==3

@pytest.mark.parametrize('r',[depo(interc2=None),depo(tasa='49000'),depo(nulos_valor_intercambio_2=1),depo(tasa=None)])
def test_depo_tasa_incompleta_o_discrepante_bloquea(r):
    result=motor(d=[depo(),r])['299095888']
    assert result['intercambio_origen'] is None and result['estado']=='TASA_AS4_INCOMPLETA_O_DISCREPANTE'

def test_parametria_y_fuentes():
    r=motor([canje()],ids={'CAET':1,'DEPO':3},cuentas={'259095341','299095888'})
    assert set(r)=={'259095341','299095888'} and r['259095341']['estado']=='FUENTE_INCOMPLETA_O_INCONSISTENTE'
    assert motor([canje()],inconsistencias=[1])['259095341']['valor_origen'] is None

def test_reporte_propaga_sin_homologar_y_sin_cambiar_catalogo():
    archivos=[dict(tipo_archivo=t,id_archivo=i,fecha_contable=FECHA,estado_archivo='PROCESADO',estado_insumo='PROCESADO',total_registros={'CAET':1,'CANT':0}.get(t)) for t,i in IDS.items()]
    cierre=construir_cierre(jornada={'id_jornada':7462,'fecha_contable':FECHA},archivos=archivos,canje=[canje()],depo=[depo()],carta=[],host=[])
    r=construir(cierre)
    assert r['visa_cuentas_origen_v7']==cierre['visa_cuentas_origen_v7'] and not r['certificado']
    assert all(not x['certificado'] and x['diferencia'] is None for x in r['visa_cuentas_origen_v7'])

def test_otrajornada_reutilizable():
    archivos=[dict(tipo_archivo=t,id_archivo=i,fecha_contable='2026-12-01',estado_archivo='PROCESADO',estado_insumo='PROCESADO',total_registros={'CAET':1,'CANT':0}.get(t)) for t,i in IDS.items()]
    cierre=construir_cierre(jornada={'id_jornada':7777,'fecha_contable':'2026-12-01'},archivos=archivos,canje=[{**canje(),'fecha_contable':'2026-12-01'}],depo=[{**depo(),'fecha_contable':'2026-12-01'}],carta=[],host=[])
    assert cierre['visa_cuentas_origen_v7'][0]['valor_origen']=='50000'
