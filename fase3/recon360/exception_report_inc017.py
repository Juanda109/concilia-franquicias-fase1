"""F3-INC017: reporte consolidado de excepciones, no certificado."""

from collections import Counter
from typing import Any, Mapping


GROUP_FIELDS = (
    "source_type",
    "account",
    "process",
    "reason",
    "candidate_status",
)


def build_exception_report(
    classified: Mapping[str, Any],
) -> dict[str, Any]:
    if (
        classified.get("certified") is not False
        or classified.get("operationally_authorized") is not False
    ):
        raise PermissionError("Reporte de origen no autorizado")

    journey_id = classified["journey_id"]
    details = classified["exceptions"]
    blocked = classified["blocked_rules"]

    if type(journey_id) is not int or journey_id <= 0:
        raise ValueError("Jornada invalida")

    if len(details) != classified["total_host_exceptions"]:
        raise ValueError("Conteo de excepciones inconsistente")

    identities = set()
    groups = Counter()
    reasons = Counter()
    candidate_states = Counter()

    for item in details:
        if (
            item.get("journey_id") != journey_id
            or item.get("certified") is not False
        ):
            raise ValueError("Movimiento diagnostico invalido")

        identity = (
            item["source_type"],
            item["file_id"],
            item["file_version"],
            item["source_line"],
        )

        if identity in identities:
            raise ValueError("Movimiento duplicado")

        identities.add(identity)

        key = tuple(item.get(field) for field in GROUP_FIELDS)

        if any(value is not None and not isinstance(value, str)
               for value in key):
            raise ValueError("Dimension de agrupacion invalida")

        if item["candidate_count"] < 0:
            raise ValueError("Cantidad de candidatos invalida")

        expected = (
            "SIN_CANDIDATO_DIAGNOSTICO"
            if item["candidate_count"] == 0 else
            "CANDIDATO_UNICO_NO_CERTIFICADO"
            if item["candidate_count"] == 1 else
            "CANDIDATOS_MULTIPLES"
        )

        if item["candidate_status"] != expected:
            raise ValueError("Estado de candidatos inconsistente")

        groups[key] += 1
        reasons[item["reason"]] += 1
        candidate_states[item["candidate_status"]] += 1

    if dict(reasons) != classified["exception_counts"]:
        raise ValueError("Conteo por motivo inconsistente")

    if dict(candidate_states) != classified["candidate_counts"]:
        raise ValueError("Conteo por candidato inconsistente")

    rule_ids = set()

    for rule in blocked:
        if rule.get("certified") is not False:
            raise PermissionError("Regla certificada")

        rule_id = rule["rule_id"]

        if rule_id in rule_ids:
            raise ValueError("Regla bloqueada duplicada")

        rule_ids.add(rule_id)

        if rule.get("reason") != "REGLA_FUNCIONAL_BLOQUEADA":
            raise ValueError("Estado de regla inesperado")

    grouped = []

    for key, count in sorted(
        groups.items(),
        key=lambda pair: tuple(
            "" if value is None else value
            for value in pair[0]
        ),
    ):
        row = dict(zip(GROUP_FIELDS, key))
        row["records"] = count
        grouped.append(row)

    return {
        "journey_id": journey_id,
        "report_type": "RECON360_REPORTE_EXCEPCIONES",
        "certified": False,
        "operationally_authorized": False,
        "total_host_records": len(details),
        "total_groups": len(grouped),
        "exception_counts": dict(sorted(reasons.items())),
        "candidate_counts": dict(sorted(candidate_states.items())),
        "groups": grouped,
        "details": [dict(item) for item in details],
        "blocked_rules": [dict(rule) for rule in blocked],
        "monetary_difference": None,
    }
