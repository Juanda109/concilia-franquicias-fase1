"""F3-INC010: referencias funcionales Credibanco, solo diagnostico."""

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
import json

from .reconciliation_service import DiagnosticRecord

BASE = (
    Path(__file__).resolve().parents[2]
    / "backend" / "app" / "services" / "fase2"
)

# El repositorio tiene backend en la raiz, no dentro de fase3.
ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "backend" / "app" / "services" / "fase2"

COMMON = (
    "id_regla", "tipo_insumo", "tx", "tipo",
    "cuenta_franquicia", "estado_regla", "habilitada",
)

HOST_TYPES = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class RuleReference:
    rule_id: str
    source: str
    tx: str
    movement_type: str
    franchise_account: str
    host_account: str | None
    host_sources: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    pending: tuple[str, ...]
    status: str = "PENDIENTE_VALIDACION"
    operationally_authorized: bool = False


@dataclass(frozen=True)
class HostRuleReference:
    journey_id: int
    file_id: int
    file_version: int
    source_type: str
    source_line: int
    account: str
    rule_id: str
    status: str = "REFERENCIA_HOST_CANDIDATA"
    certified: bool = False


def _read(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Matriz invalida")
    rules = data.get("reglas")
    if not isinstance(rules, list):
        raise ValueError("Lista de reglas invalida")
    result = {}
    for rule in rules:
        if not isinstance(rule, dict):
            raise ValueError("Regla invalida")
        rid = rule.get("id_regla")
        if not isinstance(rid, str) or not rid or rid in result:
            raise ValueError("ID de regla ausente o duplicado")
        result[rid] = rule
    return result


def load_references(proposal=None, evidence=None):
    proposal = (
        proposal if proposal is not None
        else BASE / "matriz_propuesta_credibanco.json"
    )
    evidence = (
        evidence if evidence is not None
        else BASE / "matriz_evidencias_credibanco.json"
    )

    proposed = _read(proposal)
    documented = _read(evidence)

    expected = {f"F2-016-{n:02d}" for n in range(1, 8)}
    if set(proposed) != expected or set(documented) != expected:
        raise ValueError("Inventario de siete reglas inconsistente")

    result = []
    for rid in sorted(expected):
        a, b = proposed[rid], documented[rid]

        if any(a.get(key) != b.get(key) for key in COMMON):
            raise ValueError(f"Contradiccion documental: {rid}")

        if (
            a["estado_regla"] != "PENDIENTE_VALIDACION"
            or a["habilitada"] is not False
        ):
            raise PermissionError(f"Regla no permitida: {rid}")

        for key in ("fuente_host", "cuenta_host", "centro_host",
                    "campo_host", "campo_franquicia",
                    "factor_signo", "tolerancia"):
            if a.get(key) is not None:
                raise ValueError(f"Operando inesperado: {rid}/{key}")

        for key in ("campo_host", "campo_franquicia",
                    "factor_signo", "tolerancia", "centro_host"):
            if b.get(key) is not None:
                raise ValueError(f"Operando inesperado: {rid}/{key}")

        host_account = b.get("cuenta_host_candidata")
        sources = b.get("fuente_host_candidata", [])

        if not isinstance(sources, list):
            raise ValueError(f"Fuentes Host invalidas: {rid}")
        if len(sources) != len(set(sources)):
            raise ValueError(f"Fuentes Host duplicadas: {rid}")
        if any(s not in HOST_TYPES for s in sources):
            raise ValueError(f"Fuente Host desconocida: {rid}")

        if host_account is not None:
            if (
                not isinstance(host_account, str)
                or not host_account.strip()
                or not sources
            ):
                raise ValueError(f"Referencia Host incompleta: {rid}")
        elif sources:
            raise ValueError(f"Fuentes sin cuenta Host: {rid}")

        ev = b.get("evidencias", [])
        pending = b.get("pendientes", [])
        if not isinstance(ev, list) or not isinstance(pending, list):
            raise ValueError(f"Evidencias invalidas: {rid}")

        evidence_ids = []
        for item in ev:
            if not isinstance(item, dict):
                raise ValueError(f"Evidencia invalida: {rid}")
            identifier = item.get("identificador")
            if not isinstance(identifier, str) or not identifier.strip():
                raise ValueError(f"Identificador evidencia invalido: {rid}")
            evidence_ids.append(identifier)

        if any(not isinstance(x, str) or not x.strip() for x in pending):
            raise ValueError(f"Pendientes invalidos: {rid}")

        result.append(RuleReference(
            rule_id=rid,
            source=a["tipo_insumo"],
            tx=a["tx"],
            movement_type=a["tipo"],
            franchise_account=a["cuenta_franquicia"],
            host_account=host_account,
            host_sources=tuple(sources),
            evidence_ids=tuple(evidence_ids),
            pending=tuple(pending),
        ))

    return result


def relate_host(
    records: list[DiagnosticRecord],
    references: list[RuleReference],
    homologations: Mapping,
) -> list[HostRuleReference]:
    if any(
        ref.operationally_authorized
        for ref in references
    ):
        raise PermissionError(
            "Catalogo con autorizacion operativa no verificada"
        )

    results = []
    seen = set()

    for record in records:
        if record.source_type not in HOST_TYPES:
            continue
        if record.certified:
            raise ValueError("Registro certificado no permitido")

        account = record.fields.get("account")
        if not isinstance(account, str) or not account.strip():
            continue
        account = account.strip()

        if account not in homologations:
            continue

        for ref in references:
            if ref.operationally_authorized:
                raise PermissionError("Autorizacion operativa inesperada")

            if (
                ref.host_account != account
                or record.source_type not in ref.host_sources
            ):
                continue

            key = (
                record.journey_id, record.file_id,
                record.file_version, record.source_line,
                ref.rule_id,
            )
            if key in seen:
                raise ValueError("Referencia Host duplicada")
            seen.add(key)

            results.append(HostRuleReference(
                journey_id=record.journey_id,
                file_id=record.file_id,
                file_version=record.file_version,
                source_type=record.source_type,
                source_line=record.source_line,
                account=account,
                rule_id=ref.rule_id,
            ))

    return results
