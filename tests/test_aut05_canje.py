import json
from pathlib import Path
import pytest
from app.services.fase2.totales_credibanco_inc46_fix import proyectar_a_formulas

CAT = json.loads((Path(__file__).resolve().parents[1]/'catalogo_credibanco_inc44.json').read_text(encoding='utf-8-sig'))

def test_catalogo_real():
    filas=[dict(A=r['concepto'], B=99, C='12.25', D='31.50') for r in CAT['reglas']]
    resultados=proyectar_a_formulas(filas,CAT)
    assert len(resultados)==6
    for r in resultados:
        assert r['valor_proyectado']==('31.50' if r['celda'] in ('G60','G69') else '12.25')
        assert r['certificado'] is False

def test_ausencia():
    assert all(r['valor_proyectado'] is None for r in proyectar_a_formulas([],CAT))

def test_duplicado():
    f=dict(A=CAT['reglas'][0]['concepto'], B=99,C='1',D='2')
    with pytest.raises(ValueError): proyectar_a_formulas([f,f],CAT)
