from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Sequence

from app.services.fase2.motor_correspondencias import evaluate

from .host_adapter import HostNormalizedRecord
from .normalizer import NormalizedSourceRecord


HOST = frozenset(("HA22", "HA26", "HA32"))
CANJE = frozenset(("CAET", "CANT"))

ESTADOS_F2 = {
    "COINCIDE": "CANDIDATO",
    "DIFERENCIA": "DIFERENCIA",
    "SIN_MAPEO": "NO_ELEGIBLE",
    "MAPEO_AMBIGUO": "NO_ELEGIBLE",
    "ORIGEN_NO_VERIFICADO": "NO_ELEGIBLE",
    "BLOQUEADO_SINTETICO": "NO_ELEGIBLE",
    "DATOS_INSUFICIENTES": "NO_ELEGIBLE",
}


@dataclass(frozen=True)
class MatchingEvaluation:
    journey_id: int
    host_file_id: int
    franchise_file_id: int
    host_source_line: int
    franchise_source_line: int
    status: str
    f2_status: str
    rule_id: str | None
    difference: Decimal | None
    certified: bool
    f2_result: dict[str, Any]


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None

    if type(value) is not str:
        raise ValueError("Diferencia F2 debe ser texto decimal")

    result = Decimal(value)

    if not result.is_finite():
        raise ValueError("Diferencia no finita")

    return result


def evaluate_pair(
    host: HostNormalizedRecord,
    franchise: NormalizedSourceRecord,
    *,
    host_context: Mapping[str, Any],
    franchise_context: Mapping[str, Any],
    rules: Sequence[Mapping[str, Any]],
) -> MatchingEvaluation:

    if host.source_type not in HOST:
        raise ValueError("Fuente Host invalida")

    if franchise.source_type not in CANJE:
        raise ValueError("Fuente franquicia invalida")

    if host.journey_id != franchise.journey_id:
        raise ValueError("Jornadas incompatibles")

    if host.accounting_date != franchise.accounting_date:
        raise ValueError("Fechas contables incompatibles")

    for record in (host, franchise):
        if type(record.file_version) is not int or record.file_version <= 0:
            raise ValueError("Version no autorizada")

    if type(host_context) is not dict:
        raise ValueError("Contexto Host invalido")

    if type(franchise_context) is not dict:
        raise ValueError("Contexto franquicia invalido")

    h = dict(host_context)
    f = dict(franchise_context)

    # Los identificadores y atributos comprobables no pueden
    # ser sustituidos por el contexto proporcionado.
    required_host = {
        "id_archivo": host.file_id,
        "id_host_resultado": host.host_result_id,
        "tx_host": host.source_type,
        "cuenta": host.account,
        "fecha_contable": host.accounting_date,
        "centro": host.center,
        "concepto": host.concept,
        "valor_debe": host.debit,
        "valor_haber": host.credit,
        "valor_saldo": host.balance,
        "valor_normalizado": host.normalized_value,
    }

    required_franchise = {
        "id_archivo": franchise.file_id,
        "tipo_archivo": franchise.source_type,
        "cuenta": franchise.account,
        "fecha_contable": franchise.accounting_date,
    }

    for key, expected in required_host.items():
        if h.get(key) != expected:
            raise ValueError(f"Host inconsistente: {key}")

    for key, expected in required_franchise.items():
        if f.get(key) != expected:
            raise ValueError(f"Franquicia inconsistente: {key}")

    if h.get("linea_origen") != host.source_line:
        raise ValueError("Linea Host inconsistente")

    if f.get("linea_origen") != franchise.source_line:
        raise ValueError("Linea franquicia inconsistente")

    # Comprobar que el contexto monetario corresponde
    # exactamente a los conceptos ya normalizados.
    amounts = {item.concept: item.value for item in franchise.amounts}

    if len(amounts) != len(franchise.amounts):
        raise ValueError("Conceptos franquicia duplicados")

    for concept, value in amounts.items():
        if f.get(concept) != value:
            raise ValueError(f"Importe franquicia inconsistente: {concept}")

    # Solo se acepta un valor booleano explicitamente
    # verificado por un componente externo.
    if type(h.get("origen_verificado")) is not bool:
        raise ValueError("Falta verificacion explicita de origen")

    if h["origen_verificado"] is not True:
        # F2 devolvera ORIGEN_NO_VERIFICADO.
        pass

    if not isinstance(rules, (list, tuple)):
        raise ValueError("Reglas invalidas")

    reglas = [dict(rule) for rule in rules]

    # No convertir reglas propuestas o inactivas en aprobadas.
    for rule in reglas:
        if rule.get("estado_regla") not in (
            "PROPUESTA", "APROBADA", "INACTIVA"
        ):
            raise ValueError("Estado de regla invalido")

    # F3-INC004A: no existe proveedor operativo de
    # aprobaciones verificadas. Bloqueo por defecto.
    if any(r["estado_regla"] == "APROBADA" for r in reglas):
        raise PermissionError(
            "Regla aprobada sin autorizacion independiente"
        )

    result = evaluate(h, f, reglas)

    f2_status = result.get("estado")

    if f2_status not in ESTADOS_F2:
        raise ValueError(f"Estado F2 desconocido: {f2_status}")

    return MatchingEvaluation(
        journey_id=host.journey_id,
        host_file_id=host.file_id,
        franchise_file_id=franchise.file_id,
        host_source_line=host.source_line,
        franchise_source_line=franchise.source_line,
        status=ESTADOS_F2[f2_status],
        f2_status=f2_status,
        rule_id=result.get("id_regla"),
        difference=_decimal(result.get("diferencia")),
        certified=False,
        f2_result=result,
    )
