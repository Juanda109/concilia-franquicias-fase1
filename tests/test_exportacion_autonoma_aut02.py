from io import BytesIO
from pathlib import Path
from openpyxl import load_workbook
from app.services.fase2 import exportacion_maestra_v13 as exp
from test_exportacion_maestra_fix03 import datos

def test_exportacion_sin_lectura_excel(monkeypatch):
    original = Path.open
    def guard(self, *args, **kwargs):
        if self.suffix.lower() in ('.xlsx', '.xls', '.xlsm'):
            raise AssertionError('Lectura de plantilla prohibida')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', guard)
    raw = exp.generar(datos())
    w = load_workbook(BytesIO(raw), data_only=True)
    assert w.active['AL98'].value == 100.25
    assert w.active['G211'].value is None
    assert not w._external_links
