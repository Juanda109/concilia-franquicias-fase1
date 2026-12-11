from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.confirmar_trm_visa_inc017 import router

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('DB_NAME', 'concilia_test')
    monkeypatch.setenv('CONCILIA_TRM_LOCAL_SIN_AUTH', '1')
    app = FastAPI()
    app.include_router(router)
    with TestClient(app, client=('127.0.0.1', 50000)) as c:
        yield c

def simulated_connection(responses):
    ctx = MagicMock()
    cur = ctx.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = responses
    return ctx, cur

URL = '/api/v1/jornadas/7462/trm-visa/confirmar'
PAYLOAD = {'modo': 'manual', 'trm_aplicada': '3326.9600'}
MODULE = 'app.repositories.trm_visa_inc017.connection'

def test_confirmacion_manual_llega_al_insert(client):
    ctx, cur = simulated_connection([(date(2026, 11, 30), 'PENDIENTE'), (0,), (101,)])
    with patch(MODULE, return_value=ctx):
        r = client.post(URL, json=PAYLOAD)
    assert r.status_code == 200, r.text
    assert r.json()['version'] == 1
    assert r.json()['trm_aplicada'] == '3326.9600'
    assert r.json()['certificado'] is False
    insert = [c.args for c in cur.execute.call_args_list if 'INSERT INTO' in c.args[0]]
    assert len(insert) == 1
    values = insert[0][1]
    assert values[0:4] == (7462, date(2026, 11, 30), 1, None)
    assert values[4] == Decimal('3326.9600')
    assert values[5] == 'MANUAL_USUARIO'
    assert values[7] is True
    assert isinstance(values[8], str) and values[8].strip()
    assert values[9] == 'PRUEBA_LOCAL_SIN_AUTENTICACION'

@pytest.mark.parametrize('responses, detail', [
    ([(date(2026, 11, 30), 'COMPLETADA')], 'Estado de jornada no autorizado para TRM'),
    ([(date(2026, 11, 30), 'PENDIENTE'), (1,)], 'La jornada ya tiene TRM confirmada'),
])
def test_no_permite_reapertura_ni_duplicacion(client, responses, detail):
    ctx, cur = simulated_connection(responses)
    with patch(MODULE, return_value=ctx):
        r = client.post(URL, json=PAYLOAD)
    assert r.status_code == 409
    assert r.json()['detail'] == detail
    assert not any('INSERT INTO' in c.args[0] for c in cur.execute.call_args_list)

@pytest.mark.parametrize('valor', ['0', '-1', '3326.96001'])
def test_trm_invalida_no_escribe(client, valor):
    with patch(MODULE) as db:
        r = client.post(URL, json={'modo': 'manual', 'trm_aplicada': valor})
    assert r.status_code == 422
    db.assert_not_called()
