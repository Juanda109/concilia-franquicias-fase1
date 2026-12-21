from io import BytesIO
import pytest
from openpyxl import load_workbook
from test_exportacion_maestra_fix03 import datos
from app.services.fase2.exportacion_maestra_v13 import generar
from app.services.fase2.partidas_maestra_fix05 import construir
from app.services.fase2.cierre_meet_09_11 import calcular

def test_proyeccion():
    d=datos()
    cierre=calcular(construir(d)['dependencias_inc021'])
    d['cierre_monetario_qa']=cierre
    w=load_workbook(BytesIO(generar(d)),data_only=True)
    rows=list(w['REPORTE MAESTRO'].values)
    i=next(i for i,r in enumerate(rows) if r[0]=='CIERRE PYTHON QA - NO HOMOLOGADO')
    assert [r[:4] for r in rows[i+2:]]==[(f['celda'],f['estado'],f['importe'],', '.join(f['faltantes']) or None) for f in cierre['filas']]
    assert w.active['G212'].value is None

def test_rechaza_cierre_alterado():
    d=datos(); d['cierre_monetario_qa']={'filas':[]}
    with pytest.raises(ValueError,match='Cierre monetario incompatible'):
        generar(d)
