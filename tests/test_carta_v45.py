from carta_muestras_reg_fix01 import ruta_historica
from decimal import Decimal
import pytest
from app.services.fase2.carta_persistencia_v4 import preparar
from app.services.fase2.carta_reglas_v5 import evaluar

def test_snapshot():
    r=dict(certificado=False,registros=[dict(hoja_origen='A',posicion_origen='A1:1-2',campo_monetario='importe',importe=Decimal('1.20'))])
    a,h=preparar(r); assert a['registros'][0]['importe']=='1.20'; assert preparar(r)[1]==h
    r['registros']*=2
    with pytest.raises(ValueError): preparar(r)

def test_host():
    h=dict(nucta='196095001035',descon='Credibanco',empresa='13',cedestin='17',haber=Decimal('2'),debe=Decimal('3'))
    r=evaluar([], [h]); assert [x['valor'] for x in r[:2]]==[Decimal(2),Decimal(3)]
    assert all(x['valor'] is None for x in r[2:]); assert all(not x['certificado'] for x in r)

def test_sin_host():
    assert all(x['valor'] is None for x in evaluar([]))

def test_muestra():
    import os
    from app.parsers.carta_monetaria import extraer
    r=extraer(ruta_historica()); a,h=preparar(r)
    assert len(a['registros'])==2598
    assert len(h)==64
    assert all(x['valor'] is None for x in evaluar(r['registros']))
