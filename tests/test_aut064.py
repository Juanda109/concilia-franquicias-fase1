import pytest
from copy import deepcopy
from test_f2_dependencias_maestra_fix06 import base_v13, nodos
from app.services.fase2.partidas_maestra_fix05 import construir
from app.services.fase2.cierre_meet_09_11 import calcular
from app.services.fase2.totales_credibanco_inc46_fix import REGLAS_MEDIDAS_ACTUALES as R

def evidencia(d,c):
    return dict(celda=c, cuenta=R[c][0], concepto=R[c][1], id_jornada=d['id_jornada'], fecha_contable=d['fecha_contable'], unidad='IMPORTE_AJUSTE_RED_POR_CONCEPTO', cobertura_completa=True, certificado=False, id_archivo=1, sha256='a'*64, importe='0')

def test_adaptador():
    d=base_v13(); antes=deepcopy(d)
    g=construir(d, ajustes_red=[evidencia(d,c) for c in ('F72','F97')])['dependencias_inc021']
    assert d==antes and len(g['nodos'])==417
    assert nodos(g)['F72']['valor_evidencia']=='0'
    assert nodos(g)['F97']['base_aut064']=='0'
    assert nodos(construir(d)['dependencias_inc021'])['F72']['valor_evidencia'] is None

@pytest.mark.parametrize('k,v',[('id_jornada',-1),('cobertura_completa',False),('importe',None),('importe',1.2),('sha256','x'),('concepto','otro')])
def test_rechazo(k,v):
    d=base_v13(); a=evidencia(d,'F72'); a[k]=v
    with pytest.raises(ValueError): construir(d, ajustes_red=[a])

@pytest.mark.parametrize('v,esperado',[('3','7'),('0','10'),(None,None)])
def test_f97(v,esperado):
    f=R['F97'][2]
    g=dict(nodos=[dict(celda='F87',valor_evidencia=v),dict(celda='F97',formula=f,dependencias=['F87'],base_aut064='10')],objetivos=[dict(celda='F97',formula=f)])
    assert calcular(g)['filas'][0]['importe']==esperado
