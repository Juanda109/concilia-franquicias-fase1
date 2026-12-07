from decimal import Decimal

from app.services.fase2.motor_correspondencias import evaluate
from test_matching_engine import contexts, rule


def evaluar(importe, tolerancia="0"):
    host, fran = contexts()

    fran["vl_total"] = Decimal(importe)

    regla = rule()
    regla["tolerancia"] = Decimal(tolerancia)

    return evaluate(host, fran, [regla])


def test_f2_coincidencia_exacta():
    result = evaluar("1224.50")

    assert result["estado"] == "COINCIDE"
    assert Decimal(result["diferencia"]) == Decimal("0")


def test_f2_diferencia_monetaria():
    result = evaluar("1200.00")

    assert result["estado"] == "DIFERENCIA"
    assert Decimal(result["diferencia"]) == Decimal("24.50")


def test_f2_tolerancia_explicita():
    result = evaluar("1224.49", tolerancia="0.01")

    assert result["estado"] == "COINCIDE"
    assert Decimal(result["diferencia"]) == Decimal("0.01")


def test_f2_regla_propuesta_no_aplica():
    host, fran = contexts()

    result = evaluate(
        host,
        fran,
        [rule("PROPUESTA")],
    )

    assert result["estado"] == "SIN_MAPEO"


def test_f2_origen_no_verificado():
    host, fran = contexts(verified=False)

    result = evaluate(
        host,
        fran,
        [rule()],
    )

    assert result["estado"] == "ORIGEN_NO_VERIFICADO"


def test_f2_reglas_ambiguas():
    host, fran = contexts()

    result = evaluate(
        host,
        fran,
        [rule(), rule()],
    )

    assert result["estado"] == "MAPEO_AMBIGUO"
