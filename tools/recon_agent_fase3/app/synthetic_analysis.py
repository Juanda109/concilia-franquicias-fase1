"""Deterministic synthetic cases for local agent development.

The fixtures are invented solely to exercise API/UI behavior. They are not
derived from Concilia production data and must never be treated as evidence.
"""
from copy import deepcopy
from decimal import Decimal
from uuid import uuid4


class UnknownScenario(ValueError):
    pass


_SCENARIOS = {
    "amount_mismatch": {
        "title": "Importes diferentes entre fuentes",
        "synthetic_inputs": {"source_amount": "1250.00", "host_amount": "1220.00", "currency": "COP (solo ejemplo)"},
        "scenario_note": "Dos importes creados para probar el flujo de análisis.",
        "checks": ["Verificar la regla de homologación de cuenta y concepto.", "Revisar fecha contable, moneda, signo y archivos fuente.", "Confirmar si existen reversos o ajustes relacionados."],
        "missing": ["Regla aprobada de homologación", "Detalle de movimientos y referencias", "Regla de tolerancia aprobada"],
        "interpretation": "Los importes del escenario no coinciden; la causa raíz no queda demostrada.",
        "hypothesis_id": "H_AMOUNT_MAPPING",
        "hypothesis": "La diferencia podría relacionarse con mapeo, periodo, signo o reversos; el fixture no permite escoger una causa.",
        "kind": "amounts",
    },
    "missing_host_evidence": {
        "title": "Falta evidencia Host en el escenario",
        "synthetic_inputs": {"source_amount": "480.00", "host_evidence": None, "currency": "COP (solo ejemplo)"},
        "scenario_note": "El ejemplo no contiene un registro Host asociado.",
        "checks": ["Confirmar que se cargaron HA22, HA26 y HA32 de la jornada.", "Buscar por llaves de negocio aprobadas y revisar el estado de ingesta.", "Verificar ventanas de fecha y archivos de origen."],
        "missing": ["Resultado de búsqueda por llave aprobada", "Estado de carga y trazabilidad del archivo Host"],
        "interpretation": "No hay evidencia Host en este ejemplo. Ausencia de evidencia no equivale a importe cero.",
        "hypothesis_id": "H_HOST_EVIDENCE",
        "hypothesis": "La evidencia Host podría estar ausente o no asociada; el fixture no identifica cuál explicación aplica.",
        "kind": "missing",
    },
    "opposite_sign": {
        "title": "Signos opuestos en los importes del escenario",
        "synthetic_inputs": {"source_amount": "500.00", "host_amount": "-500.00", "currency": "COP (solo ejemplo)"},
        "scenario_note": "El ejemplo usa signos opuestos para ejercitar la explicación y abstención.",
        "checks": ["Consultar la convención de signos documentada para cada fuente.", "Revisar tipo de movimiento, reversos y anulaciones.", "No invertir ni netear importes sin una regla aprobada."],
        "missing": ["Convención de signos por fuente", "Tipo de movimiento y vínculo de reverso"],
        "interpretation": "La representación tiene signos opuestos; no se infiere que sea un error contable.",
        "hypothesis_id": "H_SIGN_CONVENTION",
        "hypothesis": "La convención de signos o un reverso podría explicar la presentación; falta evidencia para confirmarlo.",
        "kind": "amounts",
    },
    "duplicate_reference": {
        "title": "Referencia repetida en la evidencia sintética",
        "synthetic_inputs": {"reference": "REF-SINTETICA-0042", "occurrences": 2},
        "scenario_note": "Referencia y ocurrencias ficticias para probar tratamiento de duplicados.",
        "checks": ["Comparar archivo, secuencia, fecha y tipo de movimiento.", "Distinguir reenvío técnico, reverso y transacción válida repetida.", "Aplicar idempotencia solo con la llave aprobada."],
        "missing": ["Llave de idempotencia acordada", "Trazabilidad de origen de cada ocurrencia"],
        "interpretation": "La repetición es una señal para revisar; no prueba duplicidad económica.",
        "hypothesis_id": "H_REPEATED_REFERENCE",
        "hypothesis": "La referencia repetida podría ser reenvío, reverso o duplicidad; las ocurrencias no se pueden homologar con este fixture.",
        "kind": "duplicate",
    },
    "equal_amounts": {
        "title": "Importes iguales en el escenario",
        "synthetic_inputs": {"source_amount": "800.00", "host_amount": "800.00", "currency": "COP (solo ejemplo)"},
        "scenario_note": "Importes inventados para probar el caso de coincidencia aritmética.",
        "checks": ["Verificar llave de negocio, periodo, moneda y concepto.", "Confirmar que no se está comparando una partida con un resumen de cuenta."],
        "missing": ["Regla de cruce funcional aprobada", "Evidencia de procedencia y estado de ambas fuentes"],
        "interpretation": "Los importes del ejemplo son iguales; esto no demuestra conciliación ni certifica un cruce.",
        "hypothesis_id": "H_ARITHMETIC_MATCH_ONLY",
        "hypothesis": "La igualdad aritmética es compatible con coincidencia de montos, pero no confirma llave, periodo ni procedencia.",
        "kind": "amounts",
    },
}


def list_scenarios() -> list[dict]:
    return [{"id": scenario_id, "title": data["title"], "classification": "SINTÉTICO; no representa un caso real"}
            for scenario_id, data in _SCENARIOS.items()]


def analyze_scenario(scenario_id: str) -> dict:
    data = _SCENARIOS.get(scenario_id)
    if data is None:
        raise UnknownScenario(scenario_id)
    case = deepcopy(data)
    facts = []
    delta = None
    if case["kind"] == "amounts":
        source = Decimal(case["synthetic_inputs"]["source_amount"])
        host = Decimal(case["synthetic_inputs"]["host_amount"])
        delta = format(source - host, "f")
        facts.append(f"Diferencia aritmética sintética (origen − Host): {delta}.")
        if source * host < 0:
            facts.append("Los signos de origen y Host son opuestos en el ejemplo.")
        elif source == host:
            facts.append("Los importes del ejemplo son iguales en valor absoluto y signo.")
    elif case["kind"] == "missing":
        facts.append("El ejemplo no incluye evidencia Host; no se asigna un valor de cero.")
    else:
        facts.append("El ejemplo contiene una referencia repetida; no se valida identidad económica.")
    return {
        "status": "synthetic_analysis",
        "mode": "synthetic_local",
        "model_called": False,
        "tokens": None,
        "cost_usd": None,
        "scenario_id": scenario_id,
        "title": case["title"],
        "classification": "SINTÉTICO — escenario inventado; no es análisis de la jornada ni de la fila seleccionada.",
        "scenario_note": case["scenario_note"],
        "synthetic_inputs": case["synthetic_inputs"],
        "facts": facts,
        "hypotheses": [{"id":case["hypothesis_id"], "text":case["hypothesis"], "status":"PENDING_HUMAN_REVIEW", "cause_confirmed":False}],
        "interpretation": case["interpretation"],
        "difference_source_minus_host": delta,
        "missing_evidence": case["missing"],
        "recommended_checks": case["checks"],
        "decision": "No concilia, no certifica, no contabiliza y no modifica datos.",
        "traceability": {"evidence_origin": "fixture sintético local", "cause_confirmed": False, "business_rules_applied": False},
    }


def create_leveling_preview(scenario_id: str, hypothesis_id: str) -> dict:
    case = _SCENARIOS.get(scenario_id)
    if case is None:
        raise UnknownScenario(scenario_id)
    if case["hypothesis_id"] != hypothesis_id:
        raise UnknownScenario(hypothesis_id)
    return {
        "draft_id": uuid4().hex,
        "status": "synthetic_leveling_preview",
        "mode": "synthetic_local",
        "scenario_id": scenario_id,
        "hypothesis_id": hypothesis_id,
        "agreement_recorded_in_simulation": True,
        "proposed_operation": "Borrador de solicitud de nivelación para revisión humana",
        "target_account": None,
        "amount": None,
        "currency": None,
        "amount_status": "not_calculated_business_rule_required",
        "required_before_real_action": [
            "Confirmar hipótesis con evidencia real y fuentes trazables.",
            "Definir regla aprobada de nivelación, cuenta, moneda, signo y periodo.",
            "Validar rol, permisos y aprobaciones requeridas por el proceso contable.",
            "Revisar el impacto antes de enviar al workflow autorizado.",
        ],
        "requires_authorized_human_approval": True,
        "execution_allowed": False,
        "writes_performed": False,
        "persistence": "none; borrador solo en memoria del proceso local",
    }


def confirm_leveling_preview(draft: dict) -> dict:
    return {
        "status": "synthetic_confirmation_recorded",
        "mode": "synthetic_local",
        "draft_id": draft["draft_id"],
        "confirmation_simulated": True,
        "authorization_verified": False,
        "execution": "NOT_EXECUTED",
        "writes_performed": False,
        "message": "Se simuló la confirmación humana. No se niveló ni modificó ninguna conciliación.",
    }
