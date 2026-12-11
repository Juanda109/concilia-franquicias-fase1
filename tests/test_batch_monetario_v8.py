from decimal import Decimal
import pytest
from app.services.fase2.batch_monetario_v8 import evaluar, diferencia_residual

@pytest.mark.parametrize('reporte,neto',[('MPLS5434',Decimal(4865)),('MPLS5435',None)])
def test_incidencias(reporte,neto):
    r=evaluar(reporte,dict(reporte=reporte,detalles=[dict(codigo_incidencia=c,importe=v) for c,v in [('05','8290'),('05','8290'),('25','11715')]]),'PROCESADO')
    assert r['bruto']==28295 and r['neto_candidato_830']==neto and r['ajuste'] is None

def test_ausente():
    assert evaluar('MRLS7801',None,'ERROR')['diferencia'] is None

def test_residual():
    a=dict(homologado=True,incorporado=False,id_evidencia=1,importe='40')
    assert diferencia_residual('50',[a])==10
    with pytest.raises(ValueError): diferencia_residual('50',[a,a])
    with pytest.raises(ValueError): diferencia_residual('50',[dict(a,homologado=False)])

def test_mrd():
    r=evaluar('MRLS7801',dict(reporte='MRLS7801',fecha_canje='2026-11-30',detalles=[],totales=[dict(grupo='A',total='-994240142',descuento='-23109',intercambio='-994217033',iva='0')]),'PROCESADO')
    assert r['controles'][0]['diferencia']==0 and r['compensado'] is None
