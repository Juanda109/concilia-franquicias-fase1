from app.services.fase2.cierre_meet_09_11 import calcular
from app.services.fase2.carta_aut04 import FORMULAS
import pytest

@pytest.mark.parametrize('f42,esperado', [('100','25'), (None,None)])
def test_controles(f42, esperado):
    valores={'F42':f42,'G42':'90','G38':'1','G39':'2','G40':'3','G41':'4','I40':'5','F98':'30','G98':'20','I90':'12'}
    nodos=[dict(celda=c,valor_evidencia=v) for c,v in valores.items()]
    for c,refs in [('H40',['F42','G42','G38','G39','G40','G41']),('H90',['F98','G98']),('J40',['H40','I40']),('J90',['H90','I90'])]:
        nodos.append(dict(celda=c,formula=FORMULAS[c],dependencias=refs))
    g=dict(nodos=nodos,objetivos=[],objetivos_aut06=[dict(celda=c,formula=FORMULAS[c]) for c in ('J40','J90')])
    r=calcular(g)['filas']
    assert r[0]['importe']==esperado
    assert r[1]['importe']=='-2'
    assert not any(x['certificado'] for x in r)
    if f42 is None: assert r[0]['faltantes']==['F42']
