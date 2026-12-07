"""F3-INC025: orquestacion IA multifuente, sin autorizacion operativa.

No consulta BD, no recupera reglas por inferencia y no realiza llamadas
externas salvo que se inyecte explicitamente un cliente habilitado.
"""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any

from .agent_multisource_inc023 import AgentCase, build_agent_context
from .azure_openai_client_inc024 import AIClientError


class AgentInputError(ValueError):
    pass


def _safe_evidence(context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Envía solo referencias documentales, sin cuentas ni texto libre."""
    return [
        {
            'source_type': item['source_type'],
            'file_id': item['file_id'],
            'file_version': item['file_version'],
            'source_line': item['source_line'],
        }
        for item in context['evidence']
    ]


def _safe_context(context: Mapping[str, Any]) -> str:
    # No se envian cuenta, concepto, referencia, montos ni PII al proveedor.
    payload = {
        'journey_id': context['journey_id'],
        'franchise': context['franchise'],
        'status': 'PENDIENTE_VALIDACION_FUNCIONAL',
        'evidence': _safe_evidence(context),
        'certified': False,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def orchestrate_agent(case: AgentCase, *, client=None, allow_ai: bool = False,
                      external_data_approved: bool = False) -> dict[str, Any]:
    """Compone evidencias. IA solo con consentimiento tecnico explicito.

    La salida del modelo es texto no confiable y nunca modifica estado,
    diferencia, elegibilidad ni autorizaciones.
    """
    context = build_agent_context(case)
    if type(allow_ai) is not bool or type(external_data_approved) is not bool:
        raise AgentInputError('Indicadores de habilitacion invalidos')

    result = {
        'journey_id': context['journey_id'],
        'franchise': context['franchise'],
        'account': context['account'],
        'status': context['status'],
        'evidence': context['evidence'],
        'difference': None,
        'hypotheses': [],
        'recommendations': [],
        'analysis': None,
        'ai_generated': False,
        'certified': False,
        'operationally_authorized': False,
        'agent_status': 'MODELO_NO_HABILITADO',
        'audit': None,
    }
    if not allow_ai:
        return result
    if not external_data_approved:
        result['agent_status'] = 'DATOS_EXTERNOS_NO_AUTORIZADOS'
        return result
    if client is None:
        result['agent_status'] = 'CLIENTE_NO_CONFIGURADO'
        return result

    try:
        response = client.explain(_safe_context(context))
        if (not isinstance(response, Mapping)
            or response.get('ai_generated') is not True
            or response.get('certified') is not False
            or response.get('operationally_authorized') is not False
            or not isinstance(response.get('analysis'), str)
            or not response['analysis'].strip()
            or not isinstance(response.get('audit'), Mapping)):
            raise AIClientError('RESPUESTA_AGENTE_INVALIDA')
        audit = response['audit']
        required = ('deployment', 'purpose', 'input_tokens', 'output_tokens',
                    'estimated_usd', 'cost_status')
        if (any(key not in audit for key in required)
            or audit['purpose'] != 'chat'
            or type(audit['input_tokens']) is not int
            or type(audit['output_tokens']) is not int
            or audit['input_tokens'] < 0 or audit['output_tokens'] < 0):
            raise AIClientError('AUDITORIA_AGENTE_INVALIDA')
        result['analysis'] = response['analysis']
        result['ai_generated'] = True
        result['agent_status'] = 'ANALISIS_NO_CERTIFICADO'
        result['audit'] = {key: audit[key] for key in required}
    except (AIClientError, ValueError, TypeError, KeyError, AttributeError):
        result['agent_status'] = 'MODELO_NO_DISPONIBLE'
    return result
