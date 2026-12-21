from io import BytesIO
from openpyxl import load_workbook
from app.services.fase2.exportacion_maestra_v13 import generar, PLANTILLA, SECCIONES, candidato_fg
from app.services.fase2.referencias_ak_inc021 import auditar_ak
from app.services.fase2.paridad_plantilla_inc021 import CELDAS_OBJETIVO
from test_exportacion_maestra_fix03 import datos


def test_recuperacion_inc021_y_fecha():
    raw=generar(datos())
    w=load_workbook(BytesIO(raw));v=load_workbook(BytesIO(raw),data_only=True);s=w.active
    refs=auditar_ak(PLANTILLA)['referencias']
    assert len(refs)==317
    for r in refs:
        a=r['celda']
        if r['estado']=='REFERENCIA_VALIDA':
            assert s[a].value==r['formula_original']
            assert v.active[a].value==r['etiqueta']
        else:
            assert s[a].value is None
    assert len([c for row in s for c in row if c.data_type=='f'])>=268
    assert s['G212'].data_type=='f'
    assert v.active['E6'].value=='301126'
    assert v.active['E4'].value=='171130'
    assert v.active['G124'].value=='301126'
    assert v.active['E126'].value=='301126'
    assert w['Formulas originales'].sheet_state=='hidden'
    assert sum('#REF!' in str(c.value) for row in w['Formulas originales'] for c in row)==21
    assert not w._external_links
    assert not any(c.data_type=='e' or (c.data_type=='f' and '#REF!' in str(c.value)) for t in w for row in t for c in row)
    assert not any(c.data_type=='e' for t in v for row in t for c in row)
    assert all(s[a].data_type=='f' for a in CELDAS_OBJETIVO)
    assert v.active['G210'].value is None and v.active['G211'].value is None
    assert v.active['AL98'].value==100.25 and v.active['AL122'].value==20.15
    assert SECCIONES[42][0]==s['C42'].value
    assert SECCIONES[56][0]==s['C56'].value


def test_f92_no_aplica_cero_historico():
    assert candidato_fg({'fila':92,'formula_F':'=VLOOKUP(C92,[2]TOTALES!A:B,2,0)-F90','formula_G':None},123,45,'CAET/CANT',{'cantidad_operaciones':2})==(None,None,None)
