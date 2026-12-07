from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal

import pytest

from recon360.normalizer import (
    NormalizedAmount,
    NormalizedSourceRecord,
)
from recon360.host_adapter import HostNormalizedRecord
from recon360.unified_movement import (
    UnifiedMovement,
    from_canje,
    from_host,
)


def canje():
    return NormalizedSourceRecord(
        journey_id=6961,
        file_id=6170,
        file_version=2,
        source_type="CAET",
        source_line=12,
        accounting_date=date(2026, 11, 19),
        account="299095303",
        amounts=(
            NormalizedAmount(
                "vl_total",
                Decimal("1250.0000"),
            ),
            NormalizedAmount(
                "vl_interc",
                Decimal("25.5000"),
            ),
        ),
    )


def host():
    return HostNormalizedRecord(
        journey_id=6961,
        file_id=6174,
        file_version=1,
        source_type="HA22",
        source_line=4,
        host_result_id=900,
        accounting_date=date(2026, 11, 19),
        account="196095001838",
        center="17",
        reference=None,
        concept=None,
        debit=Decimal("1250.00"),
        credit=Decimal("25.50"),
        balance=None,
        normalized_value=Decimal("1224.50"),
        correlation_id="test-host",
    )


def test_canje_conserva_conceptos():
    movimientos = from_canje(canje())

    assert len(movimientos) == 2

    valores = {
        m.concept: m.amount for m in movimientos
    }

    assert valores["vl_total"] == Decimal("1250.0000")
    assert valores["vl_interc"] == Decimal("25.5000")
    assert all(not m.eligible_for_matching for m in movimientos)


def test_host_conserva_importes():
    movimientos = from_host(host())

    valores = {
        m.concept: m.amount for m in movimientos
    }

    assert valores["valor_debe"] == Decimal("1250.00")
    assert valores["valor_haber"] == Decimal("25.50")
    assert valores["valor_normalizado"] == Decimal("1224.50")
    assert "valor_saldo" not in valores


def test_identificador_determinista():
    primero = from_canje(canje())
    segundo = from_canje(canje())

    assert [m.movement_id for m in primero] == [
        m.movement_id for m in segundo
    ]


def test_conceptos_tienen_identidad_diferente():
    movimientos = from_canje(canje())

    assert movimientos[0].movement_id != movimientos[1].movement_id


def test_no_homologa_cuentas():
    movimientos = from_host(host())

    assert all(m.currency is None for m in movimientos)
    assert all(m.nature is None for m in movimientos)
    assert all(not m.eligible_for_matching for m in movimientos)


def test_modelo_inmutable():
    movimiento = from_canje(canje())[0]

    with pytest.raises(FrozenInstanceError):
        movimiento.amount = Decimal("0")


def test_no_recalcula_importe_normalizado():
    movimientos = from_host(host())

    normalizado = next(
        m for m in movimientos
        if m.concept == "valor_normalizado"
    )

    assert normalizado.amount == Decimal("1224.50")
