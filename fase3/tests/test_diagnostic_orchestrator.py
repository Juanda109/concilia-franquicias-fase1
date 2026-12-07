"""Pruebas del orquestador diagnostico RECON360."""

from dataclasses import replace

import pytest

from recon360.diagnostic_orchestrator import integrate_journey
from recon360.reconciliation_service import DiagnosticRecord


def record(source="HA22", file_id=1, line=1, fields=None):
    return DiagnosticRecord(
        journey_id=6961,
        source_type=source,
        file_id=file_id,
        file_version=1,
        source_line=line,
        fields=fields or {"account": "999999999"},
    )


class FakeService:
    def __init__(self, records):
        self.records = records

    def diagnose_file(
        self, journey_id, source_type, file_id, *,
        limit=100, offset=0
    ):
        selected = [
            r for r in self.records
            if r.source_type == source_type and r.file_id == file_id
        ]
        return selected[offset:offset + limit]


def test_integracion_diagnostica():
    result = integrate_journey(
        6961,
        [("HA22", 1)],
        service=FakeService([record()]),
    )

    assert result["total_records"] == 1
    assert result["host_records"] == 1
    assert result["certified"] is False
    assert result["operationally_authorized"] is False
    assert len(result["functional_decisions"]) == 3


def test_paginacion():
    records = [
        record(line=1),
        record(line=2),
        record(line=3),
    ]

    result = integrate_journey(
        6961,
        [("HA22", 1)],
        service=FakeService(records),
        page_size=2,
    )

    assert result["total_records"] == 3


def test_rechaza_duplicados():
    with pytest.raises(ValueError, match="duplicado"):
        integrate_journey(
            6961,
            [("HA22", 1)],
            service=FakeService([
                record(line=1),
                record(line=1),
            ]),
        )


def test_identidad_fisica_carta():
    records = [
        record(
            "CARTA_COMPENSACION", 2, 1,
            {"id_carta_detalle": 441},
        ),
        record(
            "CARTA_COMPENSACION", 2, 1,
            {"id_carta_detalle": 442},
        ),
    ]

    result = integrate_journey(
        6961,
        [("CARTA_COMPENSACION", 2)],
        service=FakeService(records),
    )

    assert result["total_records"] == 2


def test_rechaza_carta_duplicada():
    records = [
        record(
            "CARTA_COMPENSACION", 2, 1,
            {"id_carta_detalle": 441},
        ),
        record(
            "CARTA_COMPENSACION", 2, 1,
            {"id_carta_detalle": 441},
        ),
    ]

    with pytest.raises(ValueError, match="duplicado"):
        integrate_journey(
            6961,
            [("CARTA_COMPENSACION", 2)],
            service=FakeService(records),
        )


def test_rechaza_certificacion():
    with pytest.raises(PermissionError):
        integrate_journey(
            6961,
            [("HA22", 1)],
            service=FakeService([
                replace(record(), certified=True)
            ]),
        )


def test_rechaza_jornada_incorrecta():
    with pytest.raises(ValueError):
        integrate_journey(
            0,
            [("HA22", 1)],
            service=FakeService([]),
        )


def test_rechaza_archivo_repetido():
    with pytest.raises(ValueError, match="repetido"):
        integrate_journey(
            6961,
            [("HA22", 1), ("HA22", 1)],
            service=FakeService([]),
        )
