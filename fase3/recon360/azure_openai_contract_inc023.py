"""F3-INC023: contratos de Azure OpenAI, sin conexiones externas."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, Mapping, Any


@dataclass(frozen=True)
class AzureModelConfig:
    endpoint: str
    deployment: str
    api_version: str
    purpose: str  # embeddings | chat

    def validate(self) -> None:
        if not self.endpoint.startswith('https://') or not self.deployment or not self.api_version:
            raise ValueError('Configuracion incompleta')
        if self.purpose not in ('embeddings', 'chat'):
            raise ValueError('Proposito desconocido')


@dataclass(frozen=True)
class UsageAudit:
    deployment: str
    purpose: str
    input_tokens: int
    output_tokens: int
    estimated_usd: str | None


def audit_usage(config: AzureModelConfig, usage: Mapping[str, Any], *,
                input_usd_per_million: Decimal | None = None,
                output_usd_per_million: Decimal | None = None) -> UsageAudit:
    config.validate()
    inp = usage.get('prompt_tokens', usage.get('input_tokens'))
    out = usage.get('completion_tokens', usage.get('output_tokens', 0))
    if type(inp) is not int or type(out) is not int or inp < 0 or out < 0:
        raise ValueError('Tokens no verificables')
    cost = None
    if input_usd_per_million is not None and output_usd_per_million is not None:
        if min(input_usd_per_million, output_usd_per_million) < 0:
            raise ValueError('Tarifa invalida')
        cost = str((Decimal(inp) * input_usd_per_million +
                    Decimal(out) * output_usd_per_million) / Decimal(1_000_000))
    return UsageAudit(config.deployment, config.purpose, inp, out, cost)


class AzureOpenAIAdapter:
    """El transporte debe inyectarse tras aprobacion corporativa; nunca lee secretos."""
    def __init__(self, config: AzureModelConfig, transport: Callable | None = None):
        config.validate()
        self.config = config
        self.transport = transport

    def invoke(self, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        if self.transport is None:
            raise RuntimeError('TRANSPORTE_NO_CONFIGURADO')
        if not isinstance(payload, Mapping):
            raise TypeError('Payload invalido')
        return self.transport(self.config, dict(payload))
