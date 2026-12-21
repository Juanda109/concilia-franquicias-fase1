from decimal import Decimal
from openpyxl import Workbook,load_workbook
from io import BytesIO
from app.services.fase2.carta_integracion_v6 import construir
from app.services.fase2.carta_exportacion_v7 import agregar

def test_pendientes():
    r=construir([],[],'CARTA_PENDIENTE')
    assert not r['certificado'] and all(x['valor'] is None for x in r['filas'])

def test_exportacion():
    h=dict(nucta='196095001035',descon='Credibanco',empresa='13',cedestin='17',haber=Decimal('2.10'),debe=Decimal('3.20'))
    r=construir([], [h], 'SNAPSHOT_PENDIENTE');r.update(id_jornada=1,fecha_contable='2026-11-23')
    w=Workbook();agregar(w,r);b=BytesIO();w.save(b);b.seek(0);w=load_workbook(b)
    s=w['CREDIBANCO - CARTA RESULTADO'];assert s['F2'].value=='2.10';assert s['F3'].value=='3.20';assert s['F4'].value is None;assert s['H2'].value is False
