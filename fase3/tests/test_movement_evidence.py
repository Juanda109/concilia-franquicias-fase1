from dataclasses import replace
from decimal import Decimal

from recon360.unified_movement import from_canje
from recon360.movement_evidence import evidencia_movimiento

from test_unified_movement import canje


def test_evidencia_determinista():
    movimiento = from_canje(canje())[0]

    a = evidencia_movimiento(movimiento)
    b = evidencia_movimiento(movimiento)

    assert a["content_hash"] == b["content_hash"]
    assert a["movement_id"] == b["movement_id"]


def test_cambio_importe_cambia_hash():
    movimiento = from_canje(canje())[0]

    modificado = replace(
        movimiento,
        amount=Decimal("9999.0000"),
    )

    a = evidencia_movimiento(movimiento)
    b = evidencia_movimiento(modificado)

    assert a["movement_id"] == b["movement_id"]
    assert a["content_hash"] != b["content_hash"]


def test_decimal_no_pierde_precision():
    movimiento = from_canje(canje())[0]
    evidencia = evidencia_movimiento(movimiento)

    assert evidencia["payload"]["amount"] == "1250.0000"


def test_fecha_serializada():
    movimiento = from_canje(canje())[0]
    evidencia = evidencia_movimiento(movimiento)

    assert evidencia["payload"]["accounting_date"] == "2026-11-19"
