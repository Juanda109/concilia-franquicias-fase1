from app.services.fase2.monetario_parametrizado_v3 import calcular, comparar

def p(f='HA32', campo='SALDO_INICIAL'):
    return dict(cuenta='299095875',tx_host=f,centro='0017',campo_monetario=campo)
def r(f='HA32', i=1):
    return dict(cuenta='299095875',tx_host=f,centro='17.',id_host_resultado=i,valor_debe='10',valor_haber='3',valor_saldo='-20')
def test_saldo():
    x=calcular([p()],[r(),r('HA22',2)])['299095875']
    assert x['HA32']['importe']=='-20' and x['HA22']['estado']=='NO_APLICA'
    assert comparar(x,'-20')['diferencia']=='0'
def test_neto():
    x=calcular([p('HA22','NETO')],[r('HA22')])['299095875']
    assert x['HA22']['importe']=='7'
def test_no_aprobada():
    x=calcular([p(campo=None)],[r()])['299095875']
    assert comparar(x,'0')['diferencia'] is None
def test_ambiguo():
    assert calcular([p()],[r(),r(i=2)])['299095875']['HA32']['importe'] is None
def test_doble():
    assert calcular([p(),p('HA22','NETO')],[r(),r('HA22',2)])['299095875']['HA32']['importe'] is None
def test_referencia():
    assert calcular([p('HA26','NETO')],[r('HA26')])['299095875']['HA26']['importe'] is None
