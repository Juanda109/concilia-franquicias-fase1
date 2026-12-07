"""F3-INC029: evaluate rule provenance for direct account evidence, fail closed.

A caller-provided rule is NEVER proof of authorization. This module only reports
rule status and does not enable matching, AI, or operational certification.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .account_link_inc028 import link_account_evidence
from .agent_multisource_inc023 import FRANCHISE_SOURCES, HOST


class FunctionalLinkError(ValueError):
    pass


def _rule_view(rule: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(rule, Mapping):
        raise FunctionalLinkError('Regla invalida')
    required = ('rule_id', 'franchise', 'account', 'host_source', 'host_account', 'status', 'provenance')
    if any(not isinstance(rule.get(k), str) or not rule[k].strip() for k in required):
        raise FunctionalLinkError('Regla incompleta')
    if rule['franchise'] not in FRANCHISE_SOURCES or rule['host_source'] not in HOST:
        raise FunctionalLinkError('Fuente de regla invalida')
    if rule['status'] not in ('PENDIENTE', 'APROBADA', 'RECHAZADA'):
        raise FunctionalLinkError('Estado de regla invalido')
    if type(rule.get('verified_by_authority')) is not bool:
        raise FunctionalLinkError('Verificacion de autoridad ausente')
    return {k: rule[k] for k in required} | {'verified_by_authority': rule['verified_by_authority']}


def evaluate_functional_links(
    diagnostic: Mapping[str, Any], *, franchise: str, account: str,
    rules: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Reports status only; no caller-provided boolean grants authorization.

    rules must be supplied from a reviewed catalog; the function cannot validate
    the source's authenticity, so it never authorizes matching, even if approved.
    """
    direct = link_account_evidence(diagnostic, franchise=franchise, account=account)
    checked = [_rule_view(r) for r in rules]
    ids = [r['rule_id'] for r in checked]
    if len(ids) != len(set(ids)):
        raise FunctionalLinkError('Regla duplicada')
    applicable = [r for r in checked if r['franchise'] == franchise and r['account'] == account]
    if len(applicable) > 1:
        status = 'REGLAS_CONTRADICTORIAS_O_AMBIGUAS'
    elif not applicable:
        status = 'SIN_REGLA_FUNCIONAL_ACREDITADA'
    else:
        rule = applicable[0]
        if rule['status'] == 'APROBADA' and rule['verified_by_authority']:
            status = 'APROBACION_DECLARADA_NO_VERIFICABLE_EN_INC029'
        elif rule['status'] == 'APROBADA':
            status = 'APROBACION_NO_VERIFICADA'
        elif rule['status'] == 'RECHAZADA':
            status = 'REGLA_RECHAZADA'
        else:
            status = 'HOMOLOGACION_PENDIENTE'
    # Never promote a rule solely because a caller asserted it was approved.
    return {
        'journey_id': direct['journey_id'], 'franchise': franchise, 'account': direct['account'],
        'direct_link_status': direct['status'], 'functional_status': status,
        'direct_evidence': direct['evidence'], 'rules_considered': applicable,
        'rule_count': len(applicable), 'matching_authorized': False,
        'operationally_authorized': False, 'certified': False,
        'difference': None, 'ai_generated': False,
    }
