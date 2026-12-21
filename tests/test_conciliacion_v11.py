from app.services.fase2.conciliacion_v11 import construir
import pytest

def datos(reglas):
    b=dict(id_jornada=1,fecha_contable='2026-11-30',certificado=False,controles=[],cuentas=[dict(cuenta='830',host={},candidatos=[{'importe':'-11715'}],diferencia_original=None,diferencia_explicada=None,diferencia_residual=None)])
    m=dict(id_jornada=1,fecha_contable='2026-11-30',certificado=False,cobertura_contable_host=[{'cuenta':'830'}],cruces_monetarios_v36={'resultados':reglas})
    return b,m

def test_sin_regla():
    c=construir(*datos([]))['cuentas'][0]; assert c['diferencia_residual'] is None

def test_calculo_no_aplica_candidato():
    r=dict(cuenta='830',estado='DIFERENCIA_CALCULO',valor_franquicia='100',neto_host='80',diferencia='20',fuente_host='HA22',ids_origen=[[1,2]],ids_host=[[3,4]])
    c=construir(*datos([r]))['cuentas'][0]; assert c['diferencia_residual']=='20' and c['diferencia_explicada']=='0'
    assert construir(*datos([r,r]))['cuentas'][0]['diferencia_residual'] is None

def test_jornada():
    b,m=datos([]); m['id_jornada']=2
    with pytest.raises(ValueError): construir(b,m)
