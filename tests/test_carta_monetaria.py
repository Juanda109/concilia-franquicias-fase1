import os
from decimal import Decimal
import pytest
from app.parsers.carta_monetaria import numero,extraer

def test_decimal():
    assert numero('3.681.592.376,61')==Decimal('3681592376.61')
    assert numero('11.136.808-')==Decimal('-11136808')
    assert numero('331.00','US')==Decimal('331.00')
    with pytest.raises(ValueError):numero('1,2,3')

def test_muestra():
    path=os.environ.get('CARTA_SAMPLE')
    if not path:pytest.skip('CARTA_SAMPLE no configurado')
    r=extraer(path); rows=r['registros']
    def value(sheet,line,field):
        return [x['importe'] for x in rows if x['hoja_origen']==sheet and x['linea_origen']==line and x['campo_monetario']==field]
    assert value('carta compensacion 224A',81,'importe')==[Decimal('-11136808')]
    assert value('carta compensacion 224A',83,'importe')==[Decimal('-18694860')]
    assert value('BAI 485A',1164,'importe')==[Decimal('3681592376.61')]
    assert value('CEI  240A',8,'cantidad_nacional')==[Decimal('38644')]
    assert not value('CEI  240A',8,'cantidad_internacional')
    assert r['certificado'] is False and r['pendientes']
