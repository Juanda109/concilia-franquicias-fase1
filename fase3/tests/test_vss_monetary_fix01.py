"""Regression tests for incomplete VSS monetary evidence."""

import pytest

from recon360.monetary_evidence_inc035 import project


@pytest.mark.parametrize("fields", [
    {},
    {"valores": ["100"]},
    {"signos": ["+"]},
    {"valores": ["100"], "signos": []},
    {"valores": {"total": "100"}, "signos": ["+"]},
])
def test_vss_documentary_evidence_preserved(fields):

    payload = {
        "journey_id": 999001,
        "source_type": "VSS",
        "file_id": 1,
        "file_version": 1,
        "source_line": 17,
        "fields": fields,
    }

    rows = project(payload)

    assert len(rows) == 1

    row = rows[0]

    assert row["amount"] is None
    assert row["sign"] is None
    assert row["comparable"] is False

    assert row["status"] == (
        "OPERANDOS_VSS_INCONSISTENTES"
    )

    assert row["file_id"] == 1
    assert row["source_line"] == 17
    assert row["source_type"] == "VSS"


def test_vss_valid_operands_preserved():

    payload = {
        "journey_id": 999001,
        "source_type": "VSS",
        "file_id": 1,
        "file_version": 1,
        "source_line": 17,
        "fields": {
            "valores": ["125.50"],
            "signos": ["+"],
        },
    }

    rows = project(payload)

    assert len(rows) == 1
    assert rows[0]["amount"] == "125.50"
    assert rows[0]["sign"] == "+"
    assert rows[0]["comparable"] is False
    assert rows[0]["status"] == (
        "SIGNO_Y_CONCEPTO_PENDIENTES"
    )
