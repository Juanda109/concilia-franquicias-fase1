"""F3-INC026: evidence bridge, read-only and never certified."""
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

# F3-INC034E: MEP and CAIT excluded.
FUNCTIONAL_SOURCES = frozenset({
    "HA22", "HA26", "HA32",
    "CAET", "CANT", "DEPO",
    "CARTA_COMPENSACION",
    "PMD", "VSS",
})
TECHNICAL_ADDITIONAL = frozenset({'VISA_SS_INTERNATIONAL'})
PHYSICAL_IDS = ('id_carta_detalle', 'id_canje_detalle', 'id_detalle', 'host_result_id')


def build_real_evidence_context(
    journey_id: int,
    sources: Sequence[tuple[str, int]],
    *,
    integrate: Callable[..., dict[str, Any]] | None = None,
    page_size: int = 100,
) -> dict[str, Any]:
    """Build evidence-only context; does not authorize matching or invoke AI."""
    if type(journey_id) is not int or journey_id <= 0:
        raise ValueError('Jornada invalida')
    if type(page_size) is not int or not 1 <= page_size <= 1000:
        raise ValueError('Paginacion invalida')
    if not sources:
        raise ValueError('Fuentes vacias')
    if len(set(sources)) != len(sources):
        raise ValueError('Fuente duplicada')
    for source, file_id in sources:
        if source not in FUNCTIONAL_SOURCES | TECHNICAL_ADDITIONAL:
            raise ValueError('Fuente no admitida')
        if type(file_id) is not int or file_id <= 0:
            raise ValueError('Archivo invalido')
    if integrate is None:
        from .diagnostic_orchestrator import integrate_journey
        integrate = integrate_journey
    diagnostic = integrate(journey_id, sources, page_size=page_size)
    if diagnostic.get('journey_id') != journey_id:
        raise ValueError('Jornada inconsistente')
    if diagnostic.get('certified') is not False or diagnostic.get('operationally_authorized') is not False:
        raise PermissionError('Diagnostico autorizado o certificado')
    report = diagnostic['diagnostic_report']
    if report.get('certified') is not False:
        raise PermissionError('Informe certificado')
    records = report['records']
    if report['total_records'] != len(records) or diagnostic['total_records'] != len(records):
        raise ValueError('Conteo inconsistente')
    allowed = set(sources)
    seen = set()
    evidences = []
    for wrapper in records:
        if wrapper.get('certified') is True:
            raise PermissionError('Registro certificado')
        if 'certified' in wrapper and wrapper['certified'] is not False:
            raise ValueError('Estado de certificacion invalido')
            raise PermissionError('Registro certificado')
        payload = wrapper['payload']
        if payload.get('journey_id') != journey_id:
            raise ValueError('Jornada de registro inconsistente')
        source = payload['source_type']
        file_id = payload['file_id']
        version = payload['file_version']
        line = payload['source_line']
        if (source, file_id) not in allowed:
            raise ValueError('Origen no solicitado')
        if any(type(n) is not int or n <= 0 for n in (file_id, version, line)):
            raise ValueError('Identidad invalida')
        fields = payload['fields']
        if not isinstance(fields, dict):
            raise ValueError('Campos invalidos')
        physical = {name: fields[name] for name in PHYSICAL_IDS if fields.get(name) is not None}
        if source == 'CARTA_COMPENSACION' and 'id_carta_detalle' not in physical:
            raise ValueError('Carta sin identidad fisica')
        identity = (source, file_id, version, ('DETALLE', physical['id_carta_detalle']) if source == 'CARTA_COMPENSACION' else ('LINEA', line))
        if identity in seen:
            raise ValueError('Registro duplicado')
        seen.add(identity)
        # Never forward free text, amounts or personal fields by default.
        evidences.append({
            'source_type': source, 'file_id': file_id, 'file_version': version,
            'source_line': line, 'physical_ids': physical,
            'group': 'HOST' if source in {'HA22', 'HA26', 'HA32'} else 'FRANQUICIA',
            'functional_input': source in FUNCTIONAL_SOURCES,
            'certified': False,
        })
    counts = Counter(e['source_type'] for e in evidences)
    return {
        'journey_id': journey_id,
        'report_type': 'RECON360_EVIDENCIAS_REALES_INC026',
        'certified': False, 'operationally_authorized': False,
        'ai_generated': False, 'matching_authorized': False,
        'monetary_difference': None, 'reconciliation_status': 'SIN_EVALUAR',
        'total_records': len(evidences),
        'source_counts': dict(sorted(counts.items())),
        'evidence': evidences,
        'ai_context': {
            'journey_id': journey_id,
            'source_counts': dict(sorted(counts.items())),
            'evidence_references': [
                {k: e[k] for k in ('source_type', 'file_id', 'file_version', 'source_line')}
                for e in evidences
            ],
            'status': 'EVIDENCIA_SIN_HOMOLOGACION',
        },
    }
