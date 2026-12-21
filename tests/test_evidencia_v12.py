import pytest
from app.services.fase2.evidencia_v12 import integrar

def datos():
    b=dict(id_jornada=1,fecha_contable='2026-11-30',certificado=False,cuentas=[dict(cuenta=str(i),diferencia_original=None,candidatos=[]) for i in range(29)])
    c=dict(id_jornada=1,certificado=False,filas=[dict(cuenta='1',valor_origen='0'),dict(cuenta='1',valor_origen=None),dict(cuenta=None)],visa_cuentas_origen_v7=[dict(cuenta='2',valor_origen=None)])
    r=dict(id_jornada=1,certificado=False,diagnostico_pmd_inc59=dict(id_jornada=1,certificado=False,detalle_niveles=[dict(nivel='1.1',neto_pmd_diagnostico='301448')]))
    return b,c,r

def test_conserva_29_y_null():
    b,c,r=datos(); o=integrar(b,c,r)
    assert len(o['cuentas'])==29
    assert [e['detalle']['valor_origen'] for e in o['cuentas'][1]['evidencia_origen_v12']]==['0',None]
    assert all(x['diferencia_original'] is None for x in o['cuentas'])
    assert not o['cuentas'][0]['evidencia_origen_v12']
    assert len(o['evidencia_v12']['sin_cuenta'])==1
    assert o['evidencia_v12']['redeban_estado']=='CATALOGO_REGLAS_NO_VINCULADO'
    assert 'evidencia_origen_v12' not in b['cuentas'][0]

def test_redeban_explicito():
    b,c,r=datos(); r['diagnostico_redeban_inc64']=dict(id_jornada=1,certificado=False,detalle=[dict(cuenta_contable='3',neto_diagnostico='301448')]); o=integrar(b,c,r)
    assert o['cuentas'][3]['evidencia_origen_v12'][0]['fuente']=='REDEBAN_INC64'
    assert o['cuentas'][3]['diferencia_original'] is None

@pytest.mark.parametrize('campo,valor',[('id_jornada',2),('certificado',True),('fecha_contable','2026-12-01')])
def test_rechaza_contrato(campo,valor):
    b,c,r=datos(); c[campo]=valor
    with pytest.raises(ValueError): integrar(b,c,r)
