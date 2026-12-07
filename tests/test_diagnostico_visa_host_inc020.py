"""Contrato HTTP INC020. La BD se simula solo en estas pruebas unitarias."""
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import OperationalError
import pytest
from app.api import diagnostico_visa_host_inc020 as api
from app.services.fase2.visa_host_inc020 import catalogo_visa, proyectar_host, confirmar_trm, ConfiguracionVSS
from test_f2_visa_host_inc020 import evidencia_host, cuentas, estado_trm, FECHA
from test_f2_ref_visa_vss120 import muestra

app = FastAPI()
app.include_router(api.router)
RUTA='/api/v1/jornadas/1/visa/diagnostico-host'


def contexto(estado='HOST_DISPONIBLE',trm=None):
    return dict(id_jornada=1,fecha_contable=FECHA,contenido=muestra(),
                control_vss=dict(id_archivo=2,estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA',certificado=False),
                trm_confirmada=trm,host=proyectar_host(evidencia_host(estado),catalogo_visa(*cuentas())))


def ejecutar(ctx):
    with patch.object(api,'consultar_contexto',return_value=ctx), TestClient(app) as cliente:
        return cliente.get(RUTA)


def test_cobertura_insuficiente():
    r=ejecutar(contexto('HOST_SIN_DETALLE_HISTORICO'))
    assert r.status_code==200
    d=r.json()
    assert d['estado']=='COBERTURA_HOST_VISA_INSUFICIENTE'
    assert d['estado_host']=='HOST_SIN_DETALLE_HISTORICO'
    assert all(not x['cuentas'] for x in d['host'].values())
    assert d['diferencia_contable'] is None and d['certificado'] is False


def test_cobertura_completa_no_homologa():
    r=ejecutar(contexto());assert r.status_code==200
    d=r.json();assert d['estado']=='PENDIENTE_HOMOLOGACION'
    assert len(d['cuentas_candidatas'])==8
    assert d['diferencia_contable'] is None and d['conciliado_host'] is d['homologado_contablemente'] is d['certificado'] is False


def test_inc020_trm_confirmada():
    r=ejecutar(contexto(trm=confirmar_trm(1,FECHA,estado_trm())))
    assert r.status_code==200
    d=r.json();assert d['visa']['resumen_monetario']['liquidacion_neta_cop']=='312734.24'
    assert d['trm_estado']=='TRM_CONFIRMADA' and d['diferencia_contable'] is None


def test_jornada_invalida():
    with patch.object(api,'consultar_contexto') as leer,TestClient(app) as cliente:
        assert cliente.get('/api/v1/jornadas/0/visa/diagnostico-host').status_code==422
    leer.assert_not_called()


@pytest.mark.parametrize('exc,status',[(OperationalError('simulado'),503),(LookupError('ausente'),404),
    (ValueError('VSS no vigente'),409),(KeyError('campo'),409),(ConfiguracionVSS('root'),503),(PermissionError('root'),403)])
def test_inc020_errores_controlados(exc,status):
    with patch.object(api,'consultar_contexto',side_effect=exc),TestClient(app) as cliente:
        assert cliente.get(RUTA).status_code==status


def test_inc020_documento_incompleto():
    r=ejecutar({**contexto(),'contenido':'VSS incompleto'})
    assert r.status_code==409 and 'resumen_monetario' not in r.json()


def test_inc020_consultar_host_adaptador():
    h=contexto()['host']
    with patch.object(api,'consultar_host_detalle',return_value=h):
        assert api.consultar_host(1)==(h['host'],h['cobertura'],True)
