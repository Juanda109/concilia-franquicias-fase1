from decimal import Decimal

import pytest

from recon360.reconciliation_service import DiagnosticRecord
from recon360.reconciliation_report import build_report


def record(amount="1250.0000"):
    return DiagnosticRecord(
        journey_id=6961,
        source_type="CANT",
        file_id=6183,
        file_version=1,
        source_line=12,
        fields={"amount": Decimal(amount)},
    )


def test_informe_determinista():
    a = build_report([record()])
    b = build_report([record()])

    assert a == b
    assert a["certified"] is False
    assert a["total_records"] == 1


def test_conserva_precision_decimal():
    report = build_report([record("1250.0000")])

    assert (
        report["records"][0]["payload"]["fields"]["amount"]
        == "1250.0000"
    )


def test_rechaza_certificacion():
    from dataclasses import replace

    certified = replace(
        record(),
        certified=True,
    )

    with pytest.raises(ValueError):
        build_report([certified])


def test_hash_cambia_con_importe():
    a = build_report([record("100.0000")])
    b = build_report([record("101.0000")])

    assert (
        a["records"][0]["content_hash"]
        != b["records"][0]["content_hash"]
    )
