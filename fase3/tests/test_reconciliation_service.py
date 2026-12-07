from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from recon360.reconciliation_service import (
    ReconciliationService,
)
from recon360.read_adapter import LecturaNoAutorizada


def test_diagnostico_host():
    host = MagicMock()

    host.read_host_normalized.return_value = [
        MagicMock(
            journey_id=6961,
            source_type="HA22",
            file_id=6174,
            file_version=1,
            source_line=12,
            account="196095001838",
            debit=Decimal("1250.00"),
            credit=Decimal("25.50"),
            balance=None,
            normalized_value=Decimal("1224.50"),
            accounting_date=date(2026, 11, 19),
            correlation_id="host-12",
        )
    ]

    service = ReconciliationService(
        source_adapter=MagicMock(),
        host_adapter=host,
    )

    result = service.diagnose_file(
        6961, "HA22", 6174
    )

    assert len(result) == 1
    assert result[0].fields["normalized_value"] == Decimal("1224.50")
    assert result[0].certified is False
    assert result[0].status == "SIN_EVALUAR"


def test_rechaza_archivo_no_autorizado():
    source = MagicMock()
    source.read_authorized.side_effect = LecturaNoAutorizada(
        "Archivo no autorizado"
    )

    service = ReconciliationService(
        source_adapter=source,
        host_adapter=MagicMock(),
    )

    with pytest.raises(LecturaNoAutorizada):
        service.diagnose_file(
            6961, "CANT", 9999
        )
