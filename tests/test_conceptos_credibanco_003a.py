from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import reporte_credibanco_productivo as api
from app.services.fase2 import reporte_credibanco_productivo as servicio
from app.services.fase2 import carta_integracion_v6 as carta
from test_reporte_credibanco_productivo import base, catalogo_test


def test_api_conceptos(monkeypatch):
    informe = base()
    informe['totales_diagnosticos'] = [{'A':'017-CANJE RECIBIDO TARJETA CREDITO','B':8,'C':'0','D':'1','insumos':['CAET']}]
    informe['depo_agregados_crudos'] = [dict(concepto='017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS', concepto_persistido='literal DEPO', cuenta_host_candidata='196095001838', cantidad=2)]
    monkeypatch.setattr(servicio, 'ejecutar_v67', lambda _: informe)
    monkeypatch.setattr(servicio, '_cargar_catalogo', catalogo_test)
    monkeypatch.setattr(carta, 'consultar', lambda _: {'filas':[{'cuenta':'299095107','destino':'F6','evidencia':[{'hoja_origen':'CAI160A','concepto':'literal Carta'}, {'hoja_origen':'CAI160A','concepto':'control','es_control':True}]}]})
    app=FastAPI(); app.include_router(api.router)
    client=TestClient(app)
    r=client.get('/api/v1/jornadas/2590/conciliacion-credibanco')
    assert r.status_code==200
    data=r.json(); rows=data['conceptos_detalle']
    assert any(x['concepto']=='017-CANJE RECIBIDO TARJETA CREDITO' and x['cantidad_operaciones']==8 and x['insumo']=='CAET' for x in rows)
    assert any(x['concepto']=='literal DEPO' and x['cantidad_operaciones']==2 for x in rows)
    assert any(x['concepto']=='literal Carta' and x['cantidad_operaciones'] is None and x['estado_concepto']=='EVIDENCIA_CANDIDATA_NO_SUMAR' for x in rows)
    assert not any(x['concepto']=='control' for x in rows)
    assert any(x['estado_concepto']=='CATALOGO_SIN_MOVIMIENTOS' and x['cantidad_operaciones'] is None for x in rows)
    assert data['filas']==servicio.construir(informe,catalogo_test())['filas']
    assert client.get('/api/v1/jornadas/0/conciliacion-credibanco').status_code==422


def test_no_asignar_depo_sin_cuenta():
    from app.services.fase2.conceptos_credibanco import construir_conceptos
    assert construir_conceptos([],[],[{'concepto':'017-OP CNBS','cantidad':3}])==[]
