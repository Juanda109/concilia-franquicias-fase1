"""F3-INC016: clasificacion diagnostica sin conciliacion."""

from collections import Counter, defaultdict


HOST = frozenset(("HA22", "HA26", "HA32"))


def classify_exceptions(diagnostic: dict) -> dict:
    if (
        diagnostic.get("certified") is not False
        or diagnostic.get("operationally_authorized") is not False
    ):
        raise PermissionError("Diagnostico no autorizado")

    journey_id = diagnostic["journey_id"]
    mappings = diagnostic["functional_mappings"]
    candidates = diagnostic["candidates"]
    decisions = diagnostic["functional_decisions"]
    report = diagnostic["diagnostic_report"]

    if report["certified"] is not False:
        raise PermissionError("Informe certificado inesperado")

    if report["total_records"] != diagnostic["total_records"]:
        raise ValueError("Conteo inconsistente")

    if any(c.get("certified") is not False for c in candidates):
        raise PermissionError("Candidato certificado")

    if any(
        d.get("approved") is not False
        or d.get("executable") is not False
        or d.get("certified") is not False
        for d in decisions
    ):
        raise PermissionError("Regla autorizada inesperadamente")

    # Un candidato puede relacionar varios movimientos.
    # No se presupone correspondencia uno a uno.
    by_host = defaultdict(list)

    for candidate in candidates:
        if candidate["journey_id"] != journey_id:
            raise ValueError("Jornada de candidato inconsistente")

        key = (
            candidate["host_source"],
            candidate["host_file_id"],
            candidate["host_line"],
        )
        by_host[key].append(candidate)

    exceptions = []
    seen = set()

    for item in mappings:
        if item["journey_id"] != journey_id:
            raise ValueError("Jornada de mapeo inconsistente")

        if item["host_source"] not in HOST:
            raise ValueError("Fuente Host inesperada")

        key = (
            item["host_source"],
            item["host_file_id"],
            item["host_line"],
        )

        if key in seen:
            raise ValueError("Mapeo Host duplicado")

        seen.add(key)

        if item.get("certified") is not False:
            raise PermissionError("Mapeo certificado")

        status = item["status"]
        matches = by_host.get(key, [])

        if status == "SIN_HOMOLOGACION":
            reason = "SIN_HOMOLOGACION"
        elif status == "PENDIENTE_MAPEO_FUNCIONAL":
            reason = "PENDIENTE_MAPEO_FUNCIONAL"
        else:
            raise ValueError(f"Estado funcional inesperado: {status}")

        exceptions.append({
            "journey_id": journey_id,
            "source_type": item["host_source"],
            "file_id": item["host_file_id"],
            "file_version": item["host_file_version"],
            "source_line": item["host_line"],
            "account": item["host_account"],
            "process": item["reconciliation_process"],
            "reason": reason,
            "candidate_count": len(matches),
            "candidate_status": (
                "SIN_CANDIDATO_DIAGNOSTICO"
                if not matches else
                "CANDIDATOS_MULTIPLES"
                if len(matches) > 1 else
                "CANDIDATO_UNICO_NO_CERTIFICADO"
            ),
            "certified": False,
        })

    blocked_rules = []

    for decision in decisions:
        blocked_rules.append({
            "rule_id": decision["rule_id"],
            "formula_cell": decision["formula_cell"],
            "reason": "REGLA_FUNCIONAL_BLOQUEADA",
            "blocking_status": decision["blocking_status"],
            "pending_validation": decision["pending_validation"],
            "certified": False,
        })

    return {
        "journey_id": journey_id,
        "report_type": "RECON360_EXCEPCIONES_DIAGNOSTICAS",
        "certified": False,
        "operationally_authorized": False,
        "total_host_exceptions": len(exceptions),
        "exception_counts": dict(sorted(
            Counter(x["reason"] for x in exceptions).items()
        )),
        "candidate_counts": dict(sorted(
            Counter(x["candidate_status"] for x in exceptions).items()
        )),
        "exceptions": exceptions,
        "blocked_rules": blocked_rules,
    }
