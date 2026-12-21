from copy import deepcopy
import pytest
from test_f2_dependencias_maestra_fix06 import con_canje, grafo, nodos, proy
from app.services.fase2.cierre_meet_09_11 import calcular
from app.services.fase2.totales_credibanco_inc46_fix import REGLAS_MEDIDAS_ACTUALES

def test_base_persistida():
    d=con_canje(); antes=deepcopy(d)
    g=grafo(d)
    assert d==antes and nodos(g)['F57']['base_aut063']=='5'
    d['evidencia_v12'].pop('control_cobertura_canje')
    assert 'base_aut063' not in nodos(grafo(d))['F57']

def test_base_contradictoria():
    d=con_canje(); proy(d,'F57')['detalle']['vl_interc']='999'
    assert 'base_aut063' not in nodos(grafo(d))['F57']

@pytest.mark.parametrize('celda,refs,vals,expected', [('F57',['I55','G78','G65'],['2','3','4'],'19'),('F92',['F90'],['3'],'7'),('F92',['F90'],['0'],'10'),('F92',['F90'],[None],None)])
def test_calculo(celda,refs,vals,expected):
    f=REGLAS_MEDIDAS_ACTUALES[celda][2]
    ns=[dict(celda=c,valor_evidencia=v) for c,v in zip(refs,vals)]
    ns.append(dict(celda=celda,formula=f,dependencias=refs,base_aut063='10'))
    r=calcular(dict(nodos=ns,objetivos=[dict(celda=celda,formula=f)]))['filas'][0]
    assert r['importe']==expected and r['certificado'] is False
    if expected is None: assert r['faltantes']==['F90']
