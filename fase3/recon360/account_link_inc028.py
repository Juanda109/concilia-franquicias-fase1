"""F3-INC028: enlaces de cuenta sustentados en campos directos; sin homologacion inferida."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .agent_multisource_inc023 import FRANCHISE_SOURCES, HOST
from .real_evidence_inc026 import FUNCTIONAL_SOURCES


class AccountLinkError(ValueError):
    pass


def link_account_evidence(diagnostic: Mapping[str, Any], *, franchise: str, account: str) -> dict[str, Any]:
    """Solo asocia evidencia con campo explicito account/cuenta; no vincula VSS por importe."""
    if franchise not in FRANCHISE_SOURCES:
        raise AccountLinkError('Franquicia no admitida')
    if not isinstance(account, str) or not account.strip():
        raise AccountLinkError('Cuenta invalida')
    account = account.strip()
    journey = diagnostic.get('journey_id')
    if type(journey) is not int or journey <= 0:
        raise AccountLinkError('Jornada invalida')
    if diagnostic.get('certified') is not False or diagnostic.get('operationally_authorized') is not False:
        raise PermissionError('Diagnostico no autorizado')
    report = diagnostic['diagnostic_report']
    if report.get('certified') is not False:
        raise PermissionError('Informe certificado')
    records = report['records']
    if report['total_records'] != len(records) or diagnostic['total_records'] != len(records):
        raise AccountLinkError('Conteo inconsistente')
    found = []
    seen = set()
    for wrapper in records:
        if wrapper.get('certified') is True:
            raise PermissionError('Registro certificado')
        if 'certified' in wrapper and wrapper['certified'] is not False:
            raise ValueError('Estado de certificacion invalido')
            raise PermissionError('Registro certificado')
        payload = wrapper['payload']
        source = payload['source_type']
        if source not in FUNCTIONAL_SOURCES:
            continue
        if payload.get('journey_id') != journey:
            raise AccountLinkError('Jornada de registro inconsistente')
        if source not in FRANCHISE_SOURCES[franchise] | HOST:
            continue
        fields = payload['fields']
        if not isinstance(fields, dict):
            raise AccountLinkError('Campos invalidos')
        direct = [str(fields[k]).strip() for k in ('account', 'cuenta') if fields.get(k) is not None]
        if len(set(direct)) > 1:
            raise AccountLinkError('Cuenta contradictoria')
        if not direct or direct[0] != account:
            continue
        file_id, version, line = (payload[k] for k in ('file_id', 'file_version', 'source_line'))
        if any(type(v) is not int or v <= 0 for v in (file_id, version, line)):
            raise AccountLinkError('Identidad invalida')
        physical = fields.get('id_carta_detalle') if source == 'CARTA_COMPENSACION' else None
        if source == 'CARTA_COMPENSACION' and (type(physical) is not int or physical <= 0):
            raise AccountLinkError('Carta sin identidad fisica')
        identity = (source, file_id, version, ('DETALLE', physical) if physical is not None else ('LINEA', line))
        if identity in seen:
            raise AccountLinkError('Movimiento duplicado')
        seen.add(identity)
        found.append({'source_type': source, 'file_id': file_id, 'file_version': version,
                      'source_line': line, 'physical_id': physical, 'account': account,
                      'link_basis': 'CAMPO_CUENTA_EXPLICITO', 'link_approved': False})
    franchise_refs = [x for x in found if x['source_type'] in FRANCHISE_SOURCES[franchise]]
    host_refs = [x for x in found if x['source_type'] in HOST]
    if not franchise_refs:
        status = 'SIN_VINCULO_FRANQUICIA_ACREDITADO'
    elif not host_refs:
        status = 'SIN_CONTRAPARTIDA_HOST_ACREDITADA'
    else:
        status = 'CUENTAS_DIRECTAS_SIN_HOMOLOGACION'
    return {'journey_id': journey, 'franchise': franchise, 'account': account,
            'status': status, 'evidence': found, 'franchise_evidence_count': len(franchise_refs),
            'host_evidence_count': len(host_refs), 'link_approved': False,
            'matching_authorized': False, 'difference': None, 'certified': False,
            'operationally_authorized': False, 'ai_generated': False}
