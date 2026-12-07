from dataclasses import replace
import json
import pytest

from recon360.agent_multisource_inc023 import AgentCase, EvidenceRef
from recon360.agent_orchestrator_inc025 import orchestrate_agent, AgentInputError
from recon360.azure_openai_client_inc024 import AIClientError


SOURCES = {'CREDIBANCO': 'CANT', 'REDEBAN': 'PMD', 'VISA': 'VSS'}


def case(franchise='VISA'):
    return AgentCase(6961, franchise, '259095341', (
        EvidenceRef(SOURCES[franchise], 6180, 1, 17, '259095341', 'TOTAL ORIGINAL SALE'),
        EvidenceRef('HA22', 6174, 1, 2, '259095341'),
    ))


class FakeClient:
    def __init__(self, response=None, error=False):
        self.calls = []
        self.response = response or {
            'analysis': 'Falta homologacion acreditada.', 'ai_generated': True,
            'certified': False, 'operationally_authorized': False,
            'audit': {'deployment': 'chat-test', 'purpose': 'chat',
                      'input_tokens': 15, 'output_tokens': 5,
                      'estimated_usd': None, 'cost_status': 'TARIFA_NO_CONFIGURADA'},
        }
        self.error = error

    def explain(self, text):
        self.calls.append(text)
        if self.error:
            raise AIClientError('AZURE_TRANSPORTE_NO_DISPONIBLE')
        return self.response


@pytest.mark.parametrize('franchise', list(SOURCES))
def test_multifuente_sin_llamada(franchise):
    client = FakeClient()
    result = orchestrate_agent(case(franchise), client=client)
    assert result['franchise'] == franchise
    assert result['agent_status'] == 'MODELO_NO_HABILITADO'
    assert result['analysis'] is None and not client.calls
    assert result['certified'] is False


def test_requiere_aprobacion_datos():
    client = FakeClient()
    result = orchestrate_agent(case(), client=client, allow_ai=True)
    assert result['agent_status'] == 'DATOS_EXTERNOS_NO_AUTORIZADOS'
    assert not client.calls


def test_sin_cliente():
    assert orchestrate_agent(case(), allow_ai=True, external_data_approved=True)['agent_status'] == 'CLIENTE_NO_CONFIGURADO'


def test_analisis_inyectado_y_minimizacion():
    client = FakeClient()
    result = orchestrate_agent(case(), client=client, allow_ai=True, external_data_approved=True)
    assert result['ai_generated'] is True
    assert result['certified'] is False
    assert result['difference'] is None
    assert result['audit']['input_tokens'] == 15
    assert result['agent_status'] == 'ANALISIS_NO_CERTIFICADO'
    sent = json.loads(client.calls[0])
    assert sent['franchise'] == 'VISA'
    assert '259095341' not in client.calls[0]
    assert 'TOTAL ORIGINAL SALE' not in client.calls[0]
    assert 'account' not in sent


def test_error_transporte_no_inventa_diagnostico():
    result = orchestrate_agent(case(), client=FakeClient(error=True), allow_ai=True, external_data_approved=True)
    assert result['agent_status'] == 'MODELO_NO_DISPONIBLE'
    assert result['analysis'] is None and result['audit'] is None


@pytest.mark.parametrize('bad', [
    {'certified': True}, {'operationally_authorized': True},
    {'ai_generated': False}, {'analysis': ''}, {'audit': None},
])
def test_rechaza_respuestas_no_confiables(bad):
    client = FakeClient(response={**FakeClient().response, **bad})
    result = orchestrate_agent(case(), client=client, allow_ai=True, external_data_approved=True)
    assert result['agent_status'] == 'MODELO_NO_DISPONIBLE'
    assert not result['ai_generated']


def test_rechaza_auditoria_invalida():
    response = FakeClient().response
    response['audit'] = {**response['audit'], 'input_tokens': -1}
    result = orchestrate_agent(case(), client=FakeClient(response), allow_ai=True, external_data_approved=True)
    assert result['agent_status'] == 'MODELO_NO_DISPONIBLE'


def test_rechaza_fuente_ajena():
    with pytest.raises(ValueError, match='incompatible'):
        orchestrate_agent(replace(case(), evidence=(EvidenceRef('PMD', 1, 1, 1),)))


def test_rechaza_habilitacion_no_booleana():
    with pytest.raises(AgentInputError):
        orchestrate_agent(case(), allow_ai=1)
