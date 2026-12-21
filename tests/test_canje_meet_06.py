import pytest
from app.services.fase2.canje_meet_06 import construir, decimal_exacto


def evidencia():
    return dict(hoja_origen='BAI 485A', linea_origen=12, concepto='VALOR EN PESOS A CARGO', campo_monetario='importe', importe='-123.45', naturaleza='CR', moneda='COP')


def test_ausencia():
    r=construir([],None)
    assert r['estado']=='SIN_EVIDENCIA'
    assert r['diferencia_cambiaria']['importe'] is None
    assert r['extracompensacion']['prefijo']=='14'
    assert [x['rol'] for x in r['interoperabilidad']]==['EMISOR','ADQUIRENTE']


def test_evidencia():
    r=construir([evidencia()],42)
    assert r['carta485'][0]['importe']=='-123.45'
    assert r['carta485'][0]['id_archivo']==42
    assert not r['imputado'] and not r['certificado']


def test_duplicado():
    assert construir([evidencia(),evidencia()],42)['estado']=='EVIDENCIA_AMBIGUA_O_INVALIDA'

@pytest.mark.parametrize('v',[None,True,1.2,'NaN','Infinity','abc'])
def test_invalidos(v):
    with pytest.raises(ValueError): decimal_exacto(v)
