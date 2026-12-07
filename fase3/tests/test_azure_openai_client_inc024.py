from decimal import Decimal
import pytest
from recon360.azure_openai_contract_inc023 import AzureModelConfig
from recon360.azure_openai_client_inc024 import (AIClientError, ClientSettings, Recon360AzureClient, settings_from_env, https_transport)


def config():
    return ClientSettings(AzureModelConfig('https://example.openai.azure.com/', 'chat-dev', '2024-02-01', 'chat'), AzureModelConfig('https://example.openai.azure.com/', 'embed-dev', '2024-02-01', 'embeddings'))


def test_no_network_default():
    with pytest.raises(AIClientError, match='TRANSPORTE_NO_HABILITADO'):
        Recon360AzureClient(config()).embed('hola')


def test_embed_mock():
    calls = []
    def fake(cfg, payload):
        calls.append((cfg.purpose, payload))
        return {'data': [{'embedding': [0.1, 0.2]}], 'usage': {'prompt_tokens': 20, 'total_tokens': 20}}
    r = Recon360AzureClient(config(), transport=fake, rates={'embeddings': ('0.10', '0')}).embed('hola')
    assert r['dimensions'] == 2 and r['audit']['input_tokens'] == 20
    assert Decimal(r['audit']['estimated_usd']) == Decimal('0.000002')
    assert calls[0][0] == 'embeddings'


def test_chat_mock():
    def fake(cfg, payload):
        assert cfg.purpose == 'chat'
        assert payload['messages'][0]['role'] == 'system'
        return {'choices': [{'message': {'content': 'Sin homologacion acreditada.'}}], 'usage': {'prompt_tokens': 100, 'completion_tokens': 15}}
    r = Recon360AzureClient(config(), transport=fake).explain('Evidencia documental')
    assert r['ai_generated'] and not r['certified'] and not r['operationally_authorized']
    assert r['audit']['estimated_usd'] is None


def test_mask_identifiers():
    def fake(cfg, payload):
        assert 'correo@ejemplo.com' not in payload['input']
        assert '1234567890' not in payload['input']
        return {'data': [{'embedding': [0.1]}], 'usage': {'prompt_tokens': 1}}
    Recon360AzureClient(config(), transport=fake).embed('correo@ejemplo.com 1234567890')


def test_reject_invalid_endpoint():
    s = ClientSettings(AzureModelConfig('http://example.com', 'x', 'v', 'chat'), config().embeddings)
    with pytest.raises(ValueError):
        s.validate()


def test_reject_bad_purpose():
    s = ClientSettings(config().embeddings, config().chat)
    with pytest.raises(ValueError):
        s.validate()


def test_reject_no_credential_network():
    with pytest.raises(AIClientError, match='CREDENCIAL'):
        Recon360AzureClient(config(), enable_network=True)


def test_reject_network_with_mock():
    with pytest.raises(ValueError):
        Recon360AzureClient(config(), transport=lambda a,b: {}, enable_network=True, api_key='x')


def test_reject_missing_usage():
    with pytest.raises(AIClientError, match='CONSUMO'):
        Recon360AzureClient(config(), transport=lambda a,b: {'data': [{'embedding': [1]}]}).embed('hola')


def test_reject_bad_embedding():
    with pytest.raises(AIClientError, match='EMBEDDING'):
        Recon360AzureClient(config(), transport=lambda a,b: {'data': [{'embedding': []}], 'usage': {'prompt_tokens': 1}}).embed('hola')


def test_reject_bad_chat():
    with pytest.raises(AIClientError, match='CHAT'):
        Recon360AzureClient(config(), transport=lambda a,b: {'choices': [], 'usage': {'prompt_tokens': 1}}).explain('hola')


def test_reject_nan_rate():
    with pytest.raises(AIClientError, match='CONSUMO'):
        Recon360AzureClient(config(), transport=lambda a,b: {'data': [{'embedding': [1]}], 'usage': {'prompt_tokens': 1}}, rates={'embeddings': ('NaN', '0')}).embed('hola')


def test_env_missing():
    with pytest.raises(ValueError):
        settings_from_env({})


def test_env_valid():
    env = {'RECON360_AZURE_ENDPOINT': 'https://example.openai.azure.com/', 'RECON360_AZURE_CHAT_DEPLOYMENT': 'chat', 'RECON360_AZURE_EMBED_DEPLOYMENT': 'embed', 'RECON360_AZURE_CHAT_API_VERSION': '2024-02-01', 'RECON360_AZURE_EMBED_API_VERSION': '2024-02-01'}
    assert settings_from_env(env).chat.purpose == 'chat'


def test_no_secret_in_error():
    with pytest.raises(AIClientError) as exc:
        https_transport(config().chat, {}, api_key='')
    assert 'secret' not in str(exc.value)


def test_reject_oversized_input():
    with pytest.raises(ValueError):
        Recon360AzureClient(config()).explain('x' * 12001)
