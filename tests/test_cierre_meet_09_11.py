from app.services.fase2.cierre_meet_09_11 import calcular, agregar_hoja
from openpyxl import Workbook
import pytest

def grafo(a,b):
    return {'nodos':[{'celda':'F6','valor_evidencia':a},{'celda':'F7','valor_evidencia':b},{'celda':'F42','formula':'=SUM(F6:F7)','dependencias':['F6','F7']}], 'objetivos':[{'celda':'F42','formula':'=SUM(F6:F7)'}]}

def test_suma():
    r=calcular(grafo('1.25','2.75'))['filas'][0]; assert r['importe']=='4.00' and not r['certificado']
def test_falta():
    r=calcular(grafo('1',None))['filas'][0]; assert r['importe'] is None and r['faltantes']==['F7']
@pytest.mark.parametrize('v',[True,1.2,'NaN','Infinity'])
def test_invalido(v):
    with pytest.raises(ValueError): calcular(grafo(v,'1'))
def test_excel():
    w=Workbook(); agregar_hoja(w,calcular(grafo('1','2'))); assert w['CIERRE MONETARIO QA']['B2'].data_type=='s'

def test_resta_interna():
    g=grafo('10','3'); g['nodos'][2].update(formula='=+F6-F7'); g['objetivos'][0]['formula']='=+F6-F7'
    assert calcular(g)['filas'][0]['importe']=='7'

def test_candidato_no_imputado():
    g=grafo(None,'3'); g['nodos'][0]['candidatos']=[{'valor':'12','fuente_host':'HA32'}]
    r=calcular(g); assert r['filas'][0]['importe'] is None
    assert r['operandos'][0]['candidatos'][0]['importe']=='12'
