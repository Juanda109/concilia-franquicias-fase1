"""RECON360: API diagnostica aislada. No registrar en app.main."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row

from app.repositories.database import connection
from recon360.diagnostic_orchestrator import integrate_journey

router = APIRouter(prefix="/api/recon360", tags=["RECON360 diagnostico"])

# Solo estas fuentes se pueden leer desde este endpoint.
# F3-INC034: inventario funcional y documental.
# F3-INC034E: MEP and CAIT excluded.
FUNCTIONAL_SOURCES = frozenset({
    "HA22", "HA26", "HA32",
    "CAET", "CANT", "DEPO",
    "CARTA_COMPENSACION",
    "PMD", "VSS",
})

DOCUMENTARY_SOURCES = frozenset({
    "VISA_SS_INTERNATIONAL",
})

ALLOWED_SOURCES = FUNCTIONAL_SOURCES | DOCUMENTARY_SOURCES
MAX_FUNCTIONAL_FILES = len(FUNCTIONAL_SOURCES)
MAX_FILES = len(ALLOWED_SOURCES)


def require_recon360_access() -> None:
    """Fail-closed: sustituir solo tras verificar autorizacion corporativa."""
    raise HTTPException(status_code=403, detail="RECON360 no habilitado")


def load_journey_sources(journey_id: int) -> list[tuple[str, int]]:
    """Obtiene archivos vigentes y procesados; no acepta IDs del cliente."""
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            cur.execute("""
                SELECT a.tipo_archivo AS source_type, a.id_archivo AS file_id,
                       v.numero_version, v.estado_version, a.estado AS estado_archivo
                FROM public.con_insumo_esperado e
                JOIN public.con_insumo_archivo_version v
                  ON v.id_insumo_esperado = e.id_insumo_esperado
                JOIN public.con_archivo_carga a ON a.id_archivo = v.id_archivo
                WHERE e.id_jornada = %s
                  AND v.estado_version = 'VIGENTE'
                  AND a.estado = 'PROCESADO'
                ORDER BY a.tipo_archivo, a.id_archivo
            """, (journey_id,))
            rows = cur.fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Sin archivos disponibles")
    if len(rows) > MAX_FILES:
        raise HTTPException(status_code=409, detail="Inventario excede limite")
    sources: list[tuple[str, int]] = []
    seen_types: set[str] = set()
    for row in rows:
        source = row["source_type"]
        file_id = row["file_id"]
        if source not in ALLOWED_SOURCES or type(file_id) is not int or file_id <= 0:
            raise HTTPException(status_code=409, detail="Inventario no autorizado")
        if source in seen_types:
            raise HTTPException(status_code=409, detail="Fuente duplicada o ambigua")
        seen_types.add(source)
        sources.append((source, file_id))
    return sources


@router.get("/jornadas/{journey_id}/diagnostico", dependencies=[Depends(require_recon360_access)])
def get_diagnostic(journey_id: int = Path(ge=1)):
    sources = load_journey_sources(journey_id)
    # El orquestador solo lee. Nunca devolver el payload contable crudo.
    result = integrate_journey(journey_id, sources, page_size=100)
    if result.get("certified") is not False or result.get("operationally_authorized") is not False:
        raise HTTPException(status_code=409, detail="Estado diagnostico invalido")
    decisions = result.get("functional_decisions", [])
    if any(d.get("approved") or d.get("executable") or d.get("certified") for d in decisions):
        raise HTTPException(status_code=409, detail="Regla no autorizada")
    return jsonable_encoder({
        "journey_id": journey_id,
        "report_type": "RECON360_DIAGNOSTICO_INTEGRADO",
        "certified": False,
        "operationally_authorized": False,
        "total_records": result["total_records"],
        "host_records": result["host_records"],
        "source_summary": result["source_summary"],
        "status_counts": result["status_counts"],
        "homologation_count": len(result["homologations"]),
        "functional_mapping_count": len(result["functional_mappings"]),
        "candidate_count": len(result["candidates"]),
        "blocked_rules": [
            {"rule_id": d["rule_id"], "status": d["blocking_status"]}
            for d in decisions
        ],
    })


@router.get(
    "/jornadas/{journey_id}/excepciones",
    dependencies=[Depends(require_recon360_access)],
)
def get_exception_report(journey_id: int = Path(ge=1)):
    """Reporte consolidado, exclusivamente diagnostico."""
    from recon360.exception_classifier import classify_exceptions
    from recon360.exception_report_inc017 import build_exception_report

    sources = load_journey_sources(journey_id)

    diagnostic = integrate_journey(
        journey_id,
        sources,
        page_size=100,
    )

    if (
        diagnostic.get("certified") is not False
        or diagnostic.get("operationally_authorized") is not False
    ):
        raise HTTPException(
            status_code=409,
            detail="Diagnostico no autorizado",
        )

    try:
        classified = classify_exceptions(diagnostic)
        report = build_exception_report(classified)
    except (ValueError, PermissionError, KeyError, TypeError):
        raise HTTPException(
            status_code=409,
            detail="Reporte diagnostico inconsistente",
        ) from None

    if (
        report.get("certified") is not False
        or report.get("operationally_authorized") is not False
        or report.get("monetary_difference") is not None
    ):
        raise HTTPException(
            status_code=409,
            detail="Resultado no autorizado",
        )

    return jsonable_encoder({
        "journey_id": journey_id,
        "report_type": report["report_type"],
        "certified": False,
        "operationally_authorized": False,
        "total_host_records": report["total_host_records"],
        "total_groups": report["total_groups"],
        "exception_counts": report["exception_counts"],
        "candidate_counts": report["candidate_counts"],
        "groups": report["groups"],
        "blocked_rules": report["blocked_rules"],
        "monetary_difference": None,
    })


from fastapi import Query as ReconQuery


@router.get(
    "/jornadas/{journey_id}/cuentas/{account}/diagnostico",
    dependencies=[Depends(require_recon360_access)],
)
def get_account_diagnostic_inc032(
    journey_id: int = Path(ge=1),
    account: str = Path(min_length=1),
    franquicia: str = ReconQuery(...),
):
    """Diagnostico documental por cuenta, sin certificacion."""
    from recon360.account_diagnosis_inc031 import (
        diagnose_account_journey,
    )

    if franquicia not in ("VISA", "CREDIBANCO", "REDEBAN"):
        raise HTTPException(
            status_code=422,
            detail="Franquicia no admitida",
        )

    if (
        not account.isascii()
        or not account.isdecimal()
        or len(account) > 20
    ):
        raise HTTPException(
            status_code=422,
            detail="Cuenta invalida",
        )

    try:
        sources = load_journey_sources(journey_id)

        result = diagnose_account_journey(
            journey_id=journey_id,
            franchise=franquicia,
            account=account,
            sources=sources,
        )
    except (ValueError, KeyError, TypeError, PermissionError):
        raise HTTPException(
            status_code=409,
            detail="Diagnostico documental no disponible",
        ) from None

    if (
        result.get("journey_id") != journey_id
        or result.get("franchise") != franquicia
        or result.get("account") != account
        or result.get("certified") is not False
        or result.get("operationally_authorized") is not False
        or result.get("ai_generated") is not False
        or result.get("matching_authorized") is not False
        or result.get("difference") is not None
        or result.get("analysis") is not None
    ):
        raise HTTPException(
            status_code=409,
            detail="Resultado diagnostico inconsistente",
        )

    return jsonable_encoder({
        "journey_id": journey_id,
        "franchise": franquicia,
        "account": account,
        "report_type": result["report_type"],
        "catalog_status": result["catalog_status"],
        "documentary_evidence": result["documentary_evidence"],
        "direct_link_status": result["direct_link_status"],
        "functional_status": result["functional_status"],
        "agent_status": result["agent_status"],
        "journey_documentary_monetary": result.get("journey_documentary_monetary"),
        "account_candidates": result.get("account_candidates", []),
        "aggregate_ai": result.get("aggregate_ai"),
        "monetary_evidence": result.get("monetary_evidence", []),
        "monetary_diagnostic": result.get("monetary_diagnostic"),
        "rule_proposals": result.get("rule_proposals", []),
        "evidence": result["evidence"],
        "evidence_count": result["evidence_count"],
        "journey_source_counts": result["journey_source_counts"],
        "analysis": None,
        "difference": None,
        "matching_authorized": False,
        "certified": False,
        "operationally_authorized": False,
        "ai_generated": False,
    })
