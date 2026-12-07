import pytest
from decimal import Decimal
from recon360.agent_multisource_inc023 import (
    AgentCase, EvidenceRef, build_agent_context, summarize_without_ai,
)
from recon360.azure_openai_contract_inc023 import (
    AzureModelConfig, AzureOpenAIAdapter, audit_usage,
)

@pytest.mark.parametrize('franchise,source', [
    ('CREDIBANCO','CANT'), ('CREDIBANCO','CAET'),
    ('CREDIBANCO','DEPO'), ('CREDIBANCO','CARTA_COMPENSACION'),
    ('REDEBAN','PMD'), ('VISA','VSS'),
])
def test_fuentes(franchise, source):
    case = AgentCase(6961, franchise, '259095341', (
        EvidenceRef(source, 1, 1, 1), EvidenceRef('HA22', 2, 1, 2)))
    result = build_agent_context(case)
    assert not result['certified'] and result['difference'] is None
    assert summarize_without_ai(result)['diagnosis'] is None


def test_rechaza_cait():
    with pytest.raises(ValueError):
        build_agent_context(AgentCase(6961, 'CREDIBANCO', '1', (EvidenceRef('CAIT',1,1,1),)))


def test_rechaza_duplicado():
    e = EvidenceRef('VSS', 1, 1, 1)
    with pytest.raises(ValueError, match='duplicada'):
        build_agent_context(AgentCase(6961, 'VISA', '1', (e, e)))


def test_rechaza_autorizacion_externa():
    with pytest.raises(PermissionError):
        build_agent_context(AgentCase(6961, 'VISA', '1', (EvidenceRef('VSS',1,1,1),)), approved_rule=True)


def test_sin_transporte_no_llama_api():
    cfg = AzureModelConfig('https://example.openai.azure.com', 'deployment', '2024-02-01', 'embeddings')
    with pytest.raises(RuntimeError, match='TRANSPORTE'):
        AzureOpenAIAdapter(cfg).invoke({'input': 'prueba'})


def test_auditoria_sin_tarifas_no_inventa_costo():
    cfg = AzureModelConfig('https://example.openai.azure.com', 'deployment', '2024-02-01', 'chat')
    audit = audit_usage(cfg, {'prompt_tokens': 120, 'completion_tokens': 30})
    assert audit.estimated_usd is None
    audit2 = audit_usage(cfg, {'prompt_tokens': 120, 'completion_tokens': 30},
                         input_usd_per_million=Decimal('1'), output_usd_per_million=Decimal('2'))
    assert audit2.estimated_usd == '0.00018'


def test_transporte_inyectado():
    cfg = AzureModelConfig('https://example.openai.azure.com', 'deployment', '2024-02-01', 'chat')
    adapter = AzureOpenAIAdapter(cfg, transport=lambda config, payload: {'ok': payload['test']})
    assert adapter.invoke({'test': True}) == {'ok': True}
