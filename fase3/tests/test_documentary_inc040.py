from recon360.documentary_inc040 import documentary
import pytest


def test_visa_reuses_conversion():
    def visa(j):
        return dict(id_jornada=j,id_archivo=8,certificado=False,resumen_monetario=dict(liquidacion_neta_usd='2',interchange_neto_usd='1',clearing_ventas_cop='5',liquidacion_neta_cop='8000',estado_conversion='CONVERSION_DOCUMENTAL',trm_version=3))
    r=documentary(1,'VISA',[('VSS',8)],visa=visa)
    assert r['rows'][-1]['amount']=='8000'
    assert r['rows'][-1]['trm_version']==3
    assert r['certified'] is False
    with pytest.raises(ValueError): documentary(1,'VISA',[('VSS',9)],visa=visa)


def test_carta_preserves_null():
    def carta(j):
        return dict(id_jornada=j,certificado=False,estado='SNAPSHOT_PENDIENTE',filas=[dict(destino='G9',valor=None,estado='PENDIENTE',cuenta='123',evidencia_cantidad=0)])
    r=documentary(1,'CREDIBANCO',[('CARTA_COMPENSACION',8)],carta=carta)
    assert r['rows'][0]['amount'] is None
    assert r['rows'][0]['file_id'] is None


def test_no_source():
    assert documentary(1,'REDEBAN',[('PMD',8)])['rows']==[]
