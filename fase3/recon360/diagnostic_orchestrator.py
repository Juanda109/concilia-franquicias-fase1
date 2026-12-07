"""RECON360: integracion diagnostica, sin matching certificado."""

from dataclasses import asdict
from collections import Counter

from .reconciliation_service import ReconciliationService
from .reconciliation_report import build_report
from .candidate_engine import identify_candidates
from .f2_homologation_adapter import classify_host
from .functional_mapping import build_functional_mapping
from .functional_decisions_inc015 import build_decisions


HOST = frozenset(("HA22", "HA26", "HA32"))


def integrate_journey(journey_id, sources, *, service=None, page_size=100):
    if type(journey_id) is not int or journey_id <= 0:
        raise ValueError("Jornada invalida")

    if type(page_size) is not int or not 1 <= page_size <= 1000:
        raise ValueError("Tamano de pagina invalido")

    if not sources:
        raise ValueError("Sin archivos")

    service = service if service is not None else ReconciliationService()

    records = []
    identities = set()
    source_keys = set()
    source_summary = []

    for source_type, file_id in sources:
        if not isinstance(source_type, str) or not source_type:
            raise ValueError("Fuente invalida")

        if type(file_id) is not int or file_id <= 0:
            raise ValueError("Archivo invalido")

        key = (source_type, file_id)

        if key in source_keys:
            raise ValueError("Archivo repetido")

        source_keys.add(key)

        offset = 0
        count = 0
        versions = set()

        while True:
            page = service.diagnose_file(
                journey_id=journey_id,
                source_type=source_type,
                file_id=file_id,
                limit=page_size,
                offset=offset,
            )

            if len(page) > page_size:
                raise ValueError("Paginacion invalida")

            if not page:
                break

            for record in page:
                if (
                    record.journey_id != journey_id
                    or record.source_type != source_type
                    or record.file_id != file_id
                ):
                    raise ValueError("Origen inconsistente")

                if (
                    type(record.file_version) is not int
                    or record.file_version <= 0
                    or type(record.source_line) is not int
                    or record.source_line <= 0
                ):
                    raise ValueError("Identidad invalida")

                if record.certified or record.status != "SIN_EVALUAR":
                    raise PermissionError("Estado diagnostico inesperado")

                if source_type == "CARTA_COMPENSACION":
                    detail = record.fields.get("id_carta_detalle")

                    if type(detail) is not int or detail <= 0:
                        raise ValueError("Identidad fisica Carta invalida")

                    physical = ("DETALLE", detail)
                else:
                    physical = ("LINEA", record.source_line)

                identity = (
                    journey_id,
                    source_type,
                    file_id,
                    record.file_version,
                    physical,
                )

                if identity in identities:
                    raise ValueError("Movimiento duplicado")

                identities.add(identity)
                versions.add(record.file_version)
                records.append(record)

            count += len(page)
            offset += len(page)

            if len(page) < page_size:
                break

        if len(versions) > 1:
            raise ValueError("Multiples versiones por archivo")

        source_summary.append({
            "source_type": source_type,
            "file_id": file_id,
            "file_version": next(iter(versions), None),
            "records": count,
        })

    report = build_report(records)
    homologations = classify_host(records)
    mappings = build_functional_mapping(records)
    candidates = identify_candidates(records)
    decisions = build_decisions()

    if report["certified"]:
        raise PermissionError("Informe certificado inesperado")

    if report["total_records"] != len(records):
        raise ValueError("Conteo de informe inconsistente")

    if len(homologations) != len(mappings):
        raise ValueError("Clasificacion Host inconsistente")

    if any(c.certified for c in candidates):
        raise PermissionError("Candidato certificado")

    if any(
        d.approved or d.executable or d.certified
        for d in decisions
    ):
        raise PermissionError("Decision autorizada")

    return {
        "journey_id": journey_id,
        "report_type": "RECON360_DIAGNOSTICO_INTEGRADO",
        "certified": False,
        "operationally_authorized": False,
        "total_records": len(records),
        "host_records": sum(
            r.source_type in HOST for r in records
        ),
        "source_summary": source_summary,
        "status_counts": dict(Counter(r.status for r in records)),
        "homologations": [asdict(h) for h in homologations],
        "functional_mappings": [asdict(m) for m in mappings],
        "candidates": [asdict(c) for c in candidates],
        "functional_decisions": [asdict(d) for d in decisions],
        "diagnostic_report": report,
    }
