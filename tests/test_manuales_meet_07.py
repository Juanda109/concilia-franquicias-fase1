import pytest
from app.services.fase2.manuales_meet_07 import validar, agregar_hoja
from openpyxl import Workbook

def ev(**kw):
    return dict(importe='12.50',referencia='=1+1',fecha='2026-12-10',moneda='COP',**kw)

def test_valido():
    assert validar('2026-12-10',{'posicion_neta':ev()})['imputado'] is False

@pytest.mark.parametrize('datos',[{}, {'otro':ev()}, {'trm_trading':ev()}, {'visa_usd':ev()}])
def test_invalido(datos):
    with pytest.raises(ValueError): validar('2026-12-10',datos)

def test_exportacion_texto():
    w=Workbook();w.active['A1']='=1+2'; agregar_hoja(w,[dict(revision=1,fecha_contable='2026-12-10',actor='QA',fecha_registro='UTC',datos={'posicion_neta':ev()})]); assert w.active['A1'].value=='=1+2'; assert w['MANUALES MEET 07']['H2'].data_type=='s'
