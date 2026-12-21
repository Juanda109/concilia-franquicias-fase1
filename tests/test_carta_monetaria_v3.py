from carta_muestras_reg_fix01 import ruta_historica
import os
from decimal import Decimal
from app.parsers.carta_monetaria import extraer

def test_v3_muestra():
    r=extraer(ruta_historica())
    def val(n,c):
        return [x['importe'] for x in r['registros'] if x['hoja_origen']=='BAI 483A' and x['linea_origen']==n and x['campo_monetario']==c]
    assert val(104,'interchange_debito')==[Decimal('6328.93')]
    assert val(3695,'interchange_credito')==[Decimal('47.66')]
    assert val(4755,'cantidad')==[Decimal(4)]
    assert val(4756,'clearing')==[Decimal('331.00')]
    assert r['control_factores']['COMPRA']['apariciones']==64
    assert r['control_factores']['VENTA']['valores']==[Decimal('3415.10')]
    assert not r['control_cai250']['filas_candidatas']
    assert not r['alertas']
    assert r['certificado'] is False
