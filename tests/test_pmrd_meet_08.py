from app.services.fase2.pmrd_meet_08 import contrastar
from app.api.batch_integrado_v10 import construir
from copy import deepcopy

def rows():
    f=dict(total='100',descuento='2',intercambio='98',iva='0')
    s=dict(reporte='MRLS7801',fecha_canje='2026-11-30',detalles=[dict(cantidad=2,grupo='A',concepto='P',linea_origen=1,**f)],totales=[dict(grupo='A',**{k:str(-int(v)) for k,v in f.items()})])
    d=dict(reporte='MRLS7802',fecha_canje='2026-11-30',detalles=[dict(bin='454100',tx='04',cantidad=2,**f)])
    return [(1,'MRLS7801','v','PROCESADO',s),(5,'MRLS7802','v','PROCESADO',d)]

def test_integrado():
    r=construir(rows(),{},'2026-11-30')['controles'][-1]
    assert r['estado']=='COINCIDE_MAGNITUD_AGREGADA' and r['operaciones_detalle']==2
    assert r['certificado'] is False and r['ajuste'] is None and r['diferencia'] is None

def test_diferencia():
    r=rows();r[1][4]['detalles'][0]['total']='101'
    assert contrastar(r)['diferencias']['total']=='-1'
    assert contrastar(r)['estado']=='DIFERENCIA_AGREGADA'

def test_faltante(): assert contrastar(rows()[:1])['estado']=='SIN_EVIDENCIA'
def test_duplicado(): assert contrastar(rows()+rows()[1:])['estado']=='AMBIGUO'
def test_fecha(): assert contrastar(rows(),'2026-12-01')['estado']=='FECHA_NO_VALIDADA'
def test_grupo_duplicado():
    r=rows();r[1][4]['detalles']*=2
    assert contrastar(r)['estado']=='AMBIGUO'
