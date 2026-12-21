import pytest
from app.services.fase2.compensacion_meet_05 import calcular
F='2026-12-10'
def ev(v,mon='COP',**kw): return dict(importe=v,moneda=mon,fecha=F,referencia='soporte QA',**kw)
def test_vacio(): assert all(x['importe_cop'] is None for x in calcular(F,{})['filas'])
def test_compensacion():
 r=calcular(F,dict(posicion_neta=ev('20'),conexion_directa=ev('30'))); assert [(x['naturaleza'],x['importe_cop']) for x in r['filas'][:2]]==[('CREDITO','20.00'),('DEBITO','30.00')]; assert not r['imputado']
def test_visa(): assert calcular(F,dict(visa_usd=ev('10','USD'),trm_trading=ev('3560',tipo='TRADING')))['filas'][2]['importe_cop']=='-35600.00'
def test_sin_trm(): assert calcular(F,dict(visa_usd=ev('10','USD')))['filas'][2]['estado']=='SIN_TRM_TRADING'
@pytest.mark.parametrize('v',['NaN','Infinity','-1','abc',1.0])
def test_invalido(v):
 with pytest.raises(ValueError): calcular(F,dict(posicion_neta=ev(v)))
def test_fecha():
 e=ev('10');e['fecha']='2026-12-11'
 with pytest.raises(ValueError): calcular(F,dict(posicion_neta=e))
def test_trm_distinta():
 with pytest.raises(ValueError): calcular(F,dict(visa_usd=ev('10','USD'),trm_trading=ev('3560',tipo='CANJE')))
