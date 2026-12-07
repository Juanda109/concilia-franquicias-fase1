"""F3-INC023: contrato multifuente, solo diagnostico y sin escrituras."""
from dataclasses import dataclass, asdict
from typing import Any, Mapping

SOURCES = frozenset({
    'HA22', 'HA26', 'HA32', 'CAET', 'CANT', 'DEPO',
    'CARTA_COMPENSACION', 'PMD', 'VSS',
})
FRANCHISE_SOURCES = {
    'CREDIBANCO': frozenset({'CAET', 'CANT', 'DEPO', 'CARTA_COMPENSACION'}),
    'REDEBAN': frozenset({'PMD'}),
    'VISA': frozenset({'VSS'}),
}
HOST = frozenset({'HA22', 'HA26', 'HA32'})


@dataclass(frozen=True)
class EvidenceRef:
    source_type: str
    file_id: int
    file_version: int
    source_line: int
    account: str | None = None
    concept: str | None = None


@dataclass(frozen=True)
class AgentCase:
    journey_id: int
    franchise: str
    account: str
    evidence: tuple[EvidenceRef, ...]
    status: str = 'PENDIENTE_VALIDACION_FUNCIONAL'


def build_agent_context(case: AgentCase, *, approved_rule: bool = False) -> dict[str, Any]:
    """Arma contexto de evidencia sin inferir diferencias ni homologaciones."""
    if type(case.journey_id) is not int or case.journey_id <= 0:
        raise ValueError('Jornada invalida')
    if case.franchise not in FRANCHISE_SOURCES or not case.account.strip():
        raise ValueError('Franquicia o cuenta invalida')
    if approved_rule is not False:
        raise PermissionError('Autorizaciones externas no se aceptan en INC023')
    if not case.evidence:
        raise ValueError('Sin evidencias')
    identities = set()
    franchise_found = False
    for ref in case.evidence:
        if ref.source_type not in SOURCES:
            raise ValueError('Insumo fuera del alcance')
        if ref.source_type not in HOST | FRANCHISE_SOURCES[case.franchise]:
            raise ValueError('Fuente incompatible con franquicia')
        if any(type(n) is not int or n <= 0 for n in
               (ref.file_id, ref.file_version, ref.source_line)):
            raise ValueError('Trazabilidad invalida')
        identity = (ref.source_type, ref.file_id, ref.file_version, ref.source_line)
        if identity in identities:
            raise ValueError('Evidencia duplicada')
        identities.add(identity)
        franchise_found |= ref.source_type in FRANCHISE_SOURCES[case.franchise]
    if not franchise_found:
        raise ValueError('Sin evidencia de franquicia')
    return {
        'journey_id': case.journey_id,
        'franchise': case.franchise,
        'account': case.account,
        'status': case.status,
        'evidence': [asdict(ref) for ref in case.evidence],
        'difference': None,
        'certified': False,
        'operationally_authorized': False,
        'ai_generated': False,
        'agent_status': 'MODELO_NO_CONECTADO',
    }


def summarize_without_ai(context: Mapping[str, Any]) -> dict[str, Any]:
    if context.get('certified') is not False or context.get('operationally_authorized') is not False:
        raise PermissionError('Contexto no diagnostico')
    return {
        'journey_id': context['journey_id'],
        'franchise': context['franchise'],
        'account': context['account'],
        'status': context['status'],
        'evidence': list(context['evidence']),
        'diagnosis': None,
        'ai_generated': False,
        'certified': False,
        'operationally_authorized': False,
        'agent_status': 'MODELO_NO_CONECTADO',
    }
