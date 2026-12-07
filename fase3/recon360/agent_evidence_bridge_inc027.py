"""F3-INC027: puente de evidencias verificadas al agente, sin inferir cuentas."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from .agent_multisource_inc023 import AgentCase, EvidenceRef, FRANCHISE_SOURCES, HOST
from .agent_orchestrator_inc025 import orchestrate_agent
from .real_evidence_inc026 import build_real_evidence_context


class AccountLinkNotVerified(ValueError):
    """No se puede asociar un movimiento a una cuenta por mera coincidencia."""


def integrate_agent_evidence(
    journey_id: int,
    sources: Sequence[tuple[str, int]],
    *,
    franchise: str,
    account: str,
    verified_references: Sequence[tuple[str, int, int, int]] = (),
    integrate: Callable[..., dict[str, Any]] | None = None,
    client=None,
    allow_ai: bool = False,
    external_data_approved: bool = False,
) -> dict[str, Any]:
    """Conecta INC026/INC025; requiere vinculacion cuenta-evidencia ya verificada.

    verified_references deben provenir de una homologacion o consulta de cuenta
    autorizada aguas arriba; esta funcion NO verifica tal autorizacion.
    Por ello el resultado nunca certifica ni habilita matching.
    """
    if franchise not in FRANCHISE_SOURCES:
        raise ValueError('Franquicia invalida')
    if not isinstance(account, str) or not account.strip():
        raise ValueError('Cuenta invalida')
    if type(allow_ai) is not bool or type(external_data_approved) is not bool:
        raise ValueError('Indicadores invalidos')
    # No hay un repositorio de vinculaciones acreditadas en este incremento.
    # Prohibimos activar IA aun cuando el llamador proporcione referencias.
    if allow_ai:
        raise PermissionError('IA deshabilitada hasta verificar vinculacion de cuenta')

    context = build_real_evidence_context(journey_id, sources, integrate=integrate)
    refs = {
        (e['source_type'], e['file_id'], e['file_version'], e['source_line']): e
        for e in context['evidence']
    }
    selected = []
    seen = set()
    for ref in verified_references:
        if not isinstance(ref, (tuple, list)) or len(ref) != 4:
            raise ValueError('Referencia invalida')
        key = tuple(ref)
        if key in seen:
            raise ValueError('Referencia duplicada')
        seen.add(key)
        if key not in refs:
            raise ValueError('Referencia ajena a la jornada')
        if key[0] not in FRANCHISE_SOURCES[franchise] | HOST:
            raise ValueError('Fuente incompatible')
        selected.append(refs[key])

    if not selected or not any(e['source_type'] in FRANCHISE_SOURCES[franchise] for e in selected):
        return {
            'journey_id': journey_id, 'franchise': franchise, 'account': account,
            'agent_status': 'VINCULACION_CUENTA_NO_ACREDITADA',
            'evidence_count': context['total_records'],
            'selected_evidence_count': len(selected),
            'analysis': None, 'ai_generated': False,
            'certified': False, 'operationally_authorized': False,
            'difference': None, 'audit': None,
        }

    case = AgentCase(
        journey_id=journey_id, franchise=franchise, account=account,
        evidence=tuple(EvidenceRef(e['source_type'], e['file_id'], e['file_version'], e['source_line']) for e in selected),
    )
    result = orchestrate_agent(case, client=client, allow_ai=False, external_data_approved=False)
    result['agent_status'] = 'EVIDENCIA_SELECCIONADA_SIN_HOMOLOGACION'
    result['evidence_count'] = context['total_records']
    result['selected_evidence_count'] = len(selected)
    result['source_counts'] = context['source_counts']
    return result
