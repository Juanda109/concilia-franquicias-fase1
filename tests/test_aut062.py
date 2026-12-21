from app.services.fase2.cierre_meet_09_11 import calcular
from app.services.fase2.partidas_maestra_fix05 import construir
from test_exportacion_maestra_fix03 import datos
from app.services.fase2.exportacion_maestra_v13 import CATALOGO, generar
from io import BytesIO
from openpyxl import load_workbook
import pytest

@pytest.mark.parametrize('manual,esperado', [('7','17'), (None,None), ('0','10')])
def test_g212(manual,esperado):
    vals={'G211':'10','G207':'20','G134':'5','F207':'20','F134':'5','L162':manual}
    nodos=[dict(celda=c,valor_evidencia=v) for c,v in vals.items()]
    for c,f,refs in [('H162','=+G207+G134-F207-F134',['G207','G134','F207','F134']),('I162','=+L162',['L162']),('J162','=+H162+I162',['H162','I162']),('G212','=+G211+J162',['G211','J162'])]:
        nodos.append(dict(celda=c,formula=f,dependencias=refs))
    r=calcular(dict(nodos=nodos,objetivos=[],objetivos_aut062=[dict(celda='G212',formula='=+G211+J162')]))['filas'][0]
    assert r['importe']==esperado
    assert r['certificado'] is False
    if manual is None: assert r['faltantes']==['L162']

def test_exportacion_pendiente():
    w=load_workbook(BytesIO(generar(datos())),data_only=True)
    rows=list(w['CIERRE MONETARIO QA'].values)
    r=next(r for r in rows if r[0]=='G212')
    assert r[2] is None and 'L162' in r[3]
    assert w.active['G212'].value is None


def test_extension_preserva_contrato():
    from copy import deepcopy
    from test_f2_dependencias_maestra_fix06 import base_v13, grafo
    d = base_v13(); antes = deepcopy(d); g = grafo(d)
    assert d == antes
    assert len(g['nodos']) == 417
    assert len(g['objetivos']) == 19
    assert {n['celda'] for n in g['nodos_aut062']} == {'L162','I162','H162','J162','G212'}
    assert not ({n['celda'] for n in g['nodos']} & {n['celda'] for n in g['nodos_aut062']})
    fila = next(x for x in calcular(g)['filas'] if x['celda']=='G212')
    assert fila['importe'] is None and 'L162' in fila['faltantes']
