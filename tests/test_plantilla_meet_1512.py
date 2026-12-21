from app.services.fase2.plantilla_meet_1512 import proyectar
import pytest

def registro(**kw):
    return dict(dict(hoja_origen='CAI160A',linea_origen=12,es_control=False,bin='454100',tx='04',campo_monetario='total_neto',importe='-123.45'),**kw)

def test_pagos_y_signo():
    r=proyectar([registro()],7)[0]
    assert r['cuenta']=='299095107' and r['requiere_pmrd8000']
    assert r['evidencias'][0]['importes']['total_neto']=='-123.45'
    assert r['id_archivo']==7 and not r['certificado']

def test_exclusiones():
    assert not proyectar([registro(bin='999999'),registro(es_control=True),registro(hoja_origen='CAI224A')])[0]['evidencias']

def test_duplicado():
    with pytest.raises(ValueError): proyectar([registro(),registro()])

def test_ausencia_no_cero():
    assert all(r['estado']=='SIN_EVIDENCIA' and not r['evidencias'] for r in proyectar([]))
