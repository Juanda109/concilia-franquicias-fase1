"""F3-INC030: lectura documental de las 29 cuentas de Fase 2.

No autoriza matching, ni calcula diferencias, ni certifica conciliacion.
"""
from collections import Counter
from typing import Callable, Mapping

FRANCHISES = frozenset({'CREDIBANCO', 'REDEBAN', 'VISA'})
EXPECTED_STATUS = 'PENDIENTE_VALIDACION_MONETARIA'


def _normalize_catalog(catalog: Mapping) -> dict:
    if not isinstance(catalog, Mapping) or len(catalog) != 29:
        raise ValueError('Inventario documental debe contener 29 cuentas')
    result = {}
    for key, row in catalog.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(row, Mapping):
            raise ValueError('Cuenta o fila invalida')
        if row.get('cuenta_contable') != key:
            raise ValueError('Identidad de cuenta inconsistente')
        if row.get('estado_homologacion') != EXPECTED_STATUS:
            raise PermissionError('Estado de homologacion inesperado')
        raw = row.get('franquicia_relacionada')
        if not isinstance(raw, str):
            raise ValueError('Franquicia invalida')
        labels = raw.split('|')
        if any(not label or label != label.strip() or label != label.upper() for label in labels):
            raise ValueError('Etiquetas de franquicia invalidas')
        if len(labels) != len(set(labels)):
            raise ValueError('Franquicia duplicada')
        if not set(labels) <= (FRANCHISES | {'AMEX'}):
            raise ValueError('Franquicia desconocida')
        if not set(labels) & FRANCHISES:
            raise ValueError('Cuenta sin franquicia funcional')
        for field in ('evidencia', 'certeza', 'proceso_cuadre'):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f'Campo documental incompleto: {field}')
        result[key] = (row, tuple(labels))
    return result


def build_documentary_catalog(*, loader: Callable | None = None) -> dict:
    """Carga F2 sin SQL; AMEX queda como etiqueta documental, no como insumo."""
    if loader is None:
        from app.services.fase2.homologacion_franquicias import cargar_homologaciones
        loader = cargar_homologaciones
    catalog = _normalize_catalog(loader())
    accounts = []
    counts = Counter()
    for account, (row, labels) in sorted(catalog.items()):
        functional = [label for label in labels if label in FRANCHISES]
        counts.update(functional)
        accounts.append({
            'account': account,
            'center': row.get('centro'),
            'process': row['proceso_cuadre'],
            'documentary_franchises': list(labels),
            'functional_franchises': functional,
            'evidence': row['evidencia'],
            'certainty': row['certeza'],
            'homologation_status': EXPECTED_STATUS,
            'host_source': None,
            'monetary_operand': None,
            'sign': None,
            'tolerance': None,
            'operationally_authorized': False,
            'certified': False,
        })
    return {
        'report_type': 'RECON360_CATALOGO_DOCUMENTAL_INC030',
        'total_accounts': len(accounts),
        'franchise_memberships': dict(sorted(counts.items())),
        'accounts': accounts,
        'operationally_authorized': False,
        'certified': False,
    }


def find_account(account: str, franchise: str, *, loader: Callable | None = None) -> dict:
    if not isinstance(account, str) or not account.strip():
        raise ValueError('Cuenta invalida')
    if franchise not in FRANCHISES:
        raise ValueError('Franquicia funcional invalida')
    report = build_documentary_catalog(loader=loader)
    match = next((row for row in report['accounts'] if row['account'] == account.strip()), None)
    if match is None:
        status = 'CUENTA_NO_DOCUMENTADA'
    elif franchise not in match['functional_franchises']:
        status = 'FRANQUICIA_NO_DOCUMENTADA_PARA_CUENTA'
    else:
        status = 'RELACION_DOCUMENTADA_PENDIENTE_VALIDACION_MONETARIA'
    return {
        'account': account.strip(), 'franchise': franchise,
        'status': status,
        'documentary_evidence': match if status.startswith('RELACION_') else None,
        'monetary_difference': None,
        'operationally_authorized': False,
        'certified': False,
        'ai_generated': False,
    }
