"""F3-INC031: diagnostico integrado, exclusivamente lectura y no certificado."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .account_link_inc028 import link_account_evidence
from .agent_multisource_inc023 import AgentCase, EvidenceRef, FRANCHISE_SOURCES, HOST
from .agent_orchestrator_inc025 import orchestrate_agent
from .catalog_homologation_inc030 import find_account
from .functional_link_inc029 import evaluate_functional_links
from .real_evidence_inc026 import build_real_evidence_context


def diagnose_account_journey(
    journey_id: int,
    franchise: str,
    account: str,
    sources: Sequence[tuple[str, int]],
    *,
    integrate: Callable[..., dict[str, Any]] | None = None,
    catalog_loader: Callable | None = None,
) -> dict[str, Any]:
    """Integra evidencias y catalogo. Nunca atribuye VSS a una cuenta por importe."""
    if type(journey_id) is not int or journey_id <= 0:
        raise ValueError('Jornada invalida')
    if franchise not in FRANCHISE_SOURCES:
        raise ValueError('Franquicia invalida')
    if not isinstance(account, str) or not account.strip():
        raise ValueError('Cuenta invalida')
    account = account.strip()
    # Validar el catalogo antes de consultar fuentes.
    catalog = find_account(account, franchise, loader=catalog_loader)
    if catalog['certified'] is not False or catalog['operationally_authorized'] is not False:
        raise PermissionError('Catalogo no diagnostico')
    # La misma funcion de lectura utilizada por INC026 proporciona el diagnostico
    # que requieren INC028 e INC029. No se duplica una consulta a PostgreSQL.
    real_read = integrate is None
    if integrate is None:
        from .diagnostic_orchestrator import integrate_journey
        integrate = integrate_journey
    captured: list[dict[str, Any]] = []

    def read_once(j: int, s: Sequence[tuple[str, int]], *, page_size: int):
        result = integrate(j, s, page_size=page_size)
        captured.append(result)
        return result

    context = build_real_evidence_context(journey_id, sources, integrate=read_once)
    if len(captured) != 1:
        raise RuntimeError('Lectura inconsistente')
    diagnostic = captured[0]
    direct = link_account_evidence(diagnostic, franchise=franchise, account=account)
    functional = evaluate_functional_links(diagnostic, franchise=franchise, account=account)
    if any(result.get('certified') is not False or
           result.get('operationally_authorized') is not False
           for result in (context, direct, functional)):
        raise PermissionError('Resultado autorizado inesperado')
    if functional['direct_evidence'] != direct['evidence']:
        raise ValueError('Evidencia funcional inconsistente')
    # Comprobar que las referencias directas realmente existen en la lectura.
    physical = {
        (e['source_type'], e['file_id'], e['file_version'], e['source_line'])
        for e in context['evidence']
    }
    refs = []
    for evidence in direct['evidence']:
        key = tuple(evidence[k] for k in
                    ('source_type', 'file_id', 'file_version', 'source_line'))
        if key not in physical:
            raise ValueError('Referencia fuera del diagnostico')
        refs.append(EvidenceRef(*key, account=account))

    # INC025 exige al menos una evidencia de franquicia. Si solo existe Host,
    # no se fabrica un caso ni se invoca el agente.
    franchise_refs = [ref for ref in refs if ref.source_type in FRANCHISE_SOURCES[franchise]]
    agent = None
    if franchise_refs:
        agent = orchestrate_agent(
            AgentCase(journey_id, franchise, account, tuple(refs)),
            allow_ai=False,
        )
        if agent['certified'] is not False or agent['ai_generated'] is not False:
            raise PermissionError('Agente no diagnostico')

    from .monetary_evidence_inc035 import account_projection
    from .analysis_inc038 import explain, propose
    monetary = account_projection(diagnostic, direct['evidence'])
    from .complement_inc036_039 import candidate_summary, aggregate_ai
    from .documentary_inc040 import documentary
    documents = documentary(journey_id, franchise, sources) if real_read else None
    return {
        'journey_documentary_monetary': documents,
        'account_candidates': candidate_summary(diagnostic, direct['evidence']),
        'aggregate_ai': aggregate_ai(monetary),
        'monetary_evidence': monetary,
        'monetary_diagnostic': explain(monetary, direct['status'], functional['functional_status']),
        'rule_proposals': propose(monetary),
        'journey_id': journey_id,
        'franchise': franchise,
        'account': account,
        'report_type': 'RECON360_DIAGNOSTICO_CUENTA_INC031',
        'catalog_status': catalog['status'],
        'documentary_evidence': catalog['documentary_evidence'],
        'direct_link_status': direct['status'],
        'functional_status': functional['functional_status'],
        'evidence': direct['evidence'],
        'evidence_count': len(refs),
        'journey_source_counts': context['source_counts'],
        'agent_status': agent['agent_status'] if agent else ('EVIDENCIA_DOCUMENTAL_DISPONIBLE_VINCULACION_PENDIENTE' if catalog['status'] == 'RELACION_DOCUMENTADA_PENDIENTE_VALIDACION_MONETARIA' else 'SIN_EVIDENCIA_FRANQUICIA_PARA_AGENTE'),
        'analysis': None,
        'difference': None,
        'matching_authorized': False,
        'operationally_authorized': False,
        'certified': False,
        'ai_generated': False,
    }
