from app.services.fase2.selector_monetario_host import seleccionar

def test_solo_ha32():
    p=dict(cuenta='299095875',tx_host='HA32',centro='0017')
    r=dict(cuenta='299095875',centro='17.',valor_debe='10',valor_haber='3',valor_saldo='-20')
    x=seleccionar([p],[dict(r,tx_host='HA22',id_host_resultado=1),dict(r,tx_host='HA32',id_host_resultado=2)])['299095875']
    assert x['HA22']['estado']=='NO_APLICA' and x['HA22']['valor_mostrado']=='0.00'
    assert x['HA32']['saldos_observados']==['-20'] and x['HA32']['neto_diagnostico']=='7'
    assert x['HA32']['importe'] is None

def test_nueva_y_ausencia():
    x=seleccionar([dict(cuenta='123',tx_host='HA26',centro='0017')],[],['456'])
    assert x['123']['HA26']['estado']=='SIN_EVIDENCIA'
    assert x['456']['HA32']['estado']=='SIN_PARAMETRIZACION'
