from openpyxl import Workbook
from app.services.fase2.paridad_plantilla_inc021 import diagnostico_paridad_estricta


def test_diagnostico_no_publica_dependencia_rota(tmp_path):
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'PLANTILLA (2)'
    hoja['F42'] = '=SUM(F6:F7)'
    hoja['F6'] = 10
    hoja['F7'] = 20
    hoja['G42'] = '=G38+1'
    hoja['G38'] = '=#REF!'
    ruta = tmp_path / 'plantilla.xlsx'
    libro.save(ruta)
    libro.close()
    antes = ruta.read_bytes()
    r = diagnostico_paridad_estricta(ruta)
    assert r['celdas']['F42']['valor'] == '30'
    assert r['celdas']['G42']['valor'] is None
    assert r['celdas']['G42']['estado'] == 'DEPENDENCIA_PENDIENTE'
    assert 'G38' in r['celdas']['G42']['detalle']
    assert r['certificado'] is False
    assert r['homologado_contablemente'] is False
    assert ruta.read_bytes() == antes
