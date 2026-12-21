import pytest
from app.services.fase2.comparacion_parametrizada_v4 import integrar
@pytest.mark.parametrize('fr,tipo',[('VISA','VSS'),('REDEBAN','PMD'),('CREDIBANCO','CAET')])
def test_cruce(fr,tipo):
    c={'123':{'HA32':dict(aplica=True,parametro={'id_parametro':1},importe='10')}}
    p=dict(cuenta='123',id_regla=1,id_parametro=1,franquicia=fr,tipo_archivo=tipo,reporte_origen='R',concepto='C',moneda='COP',cuenta_origen='X',signo=1)
    x=dict(p,cuenta='X',valor='8',id_franquicia_resultado=2,id_archivo=3)
    assert integrar(c,[p],[x])[0]['diferencia']=='2'
    assert integrar(c,[p],[x,x])[0]['diferencia'] is None
    assert integrar(c,[],[x])[0]['diferencia'] is None
    assert integrar(c,[p],[dict(x,moneda='USD')])[0]['diferencia'] is None
