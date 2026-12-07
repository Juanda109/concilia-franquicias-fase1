"""F3-INC013: pruebas de cobertura CANT."""

from dataclasses import replace
from pathlib import Path
import json

import pytest

from recon360.reconciliation_service import DiagnosticRecord
from recon360.cant_coverage_inc013 import evaluate_coverage


JOURNEY = 6961
FILE = 6183
VERSION = 1


def record(tx, movement_type, detail=1148, line=1):
    return DiagnosticRecord(
        journey_id=JOURNEY,
        source_type="CANT",
        file_id=FILE,
        file_version=VERSION,
        source_line=line,
        fields={
            "id_canje_detalle": detail,
            "tx": tx,
            "tipo": movement_type,
        },
    )


def evaluate(records):
    return evaluate_coverage(
        records,
        journey_id=JOURNEY,
        file_id=FILE,
        file_version=VERSION,
    )


def test_sin_muestra_compatible():
    result = evaluate([record("02", "DEBITO")])

    assert len(result) == 3
    assert all(r.matching_records == 0 for r in result)
    assert all(
        r.coverage_status == "SIN_MUESTRA_TRANSACCIONAL_COMPATIBLE"
        for r in result
    )


def test_muestra_compatible_no_certifica():
    result = evaluate([record("04", "CREDITO")])

    matched = next(
        r for r in result if r.rule_id == "F2-016-02"
    )

    assert matched.matching_records == 1
    assert matched.matching_details == (1148,)
    assert matched.coverage_status == "MUESTRA_TRANSACCIONAL_COMPATIBLE"
    assert not matched.executable
    assert not matched.certified


def test_tx08_distingue_tipo():
    result = evaluate([
        record("08", "CREDITO", 1148, 1),
        record("08", "DEBITO", 1149, 2),
    ])

    counts = {r.rule_id: r.matching_records for r in result}

    assert counts["F2-016-02"] == 0
    assert counts["F2-016-05"] == 1
    assert counts["F2-016-06"] == 1


def test_rechaza_detalle_duplicado():
    with pytest.raises(ValueError, match="duplicado"):
        evaluate([
            record("02", "DEBITO", 1148, 1),
            record("02", "DEBITO", 1148, 2),
        ])


def test_rechaza_archivo_incorrecto():
    with pytest.raises(ValueError, match="Origen"):
        evaluate([replace(record("02", "DEBITO"), file_id=9999)])


def test_rechaza_version_incorrecta():
    with pytest.raises(ValueError, match="Origen"):
        evaluate([replace(record("02", "DEBITO"), file_version=2)])


def test_rechaza_jornada_incorrecta():
    with pytest.raises(ValueError, match="Origen"):
        evaluate([replace(record("02", "DEBITO"), journey_id=9999)])


def test_rechaza_registro_certificado():
    with pytest.raises(PermissionError):
        evaluate([replace(record("02", "DEBITO"), certified=True)])


def test_rechaza_tx_invalida():
    with pytest.raises(ValueError, match="TX"):
        evaluate([record("2", "DEBITO")])


def test_rechaza_tipo_desconocido():
    with pytest.raises(ValueError, match="Tipo"):
        evaluate([record("02", "DESCONOCIDO")])


def test_sin_registros_no_equivale_a_cero_monetario():
    result = evaluate([])

    assert len(result) == 3
    assert all(r.matching_records == 0 for r in result)
    assert all(not r.executable for r in result)


def test_evidencia_real_inc006():
    path = Path(
        "artifacts/recon360/inc006/jornada_6961_diagnostico.json"
    )

    if not path.is_file():
        pytest.skip("Evidencia local INC006 no disponible")

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["journey_id"] == JOURNEY
    assert data["certified"] is False

    records = []

    for item in data["report"]["records"]:
        p = item["payload"]

        if p["source_type"] != "CANT":
            continue

        records.append(DiagnosticRecord(
            journey_id=p["journey_id"],
            source_type=p["source_type"],
            file_id=p["file_id"],
            file_version=p["file_version"],
            source_line=p["source_line"],
            fields=dict(p["fields"]),
            status=p["status"],
            certified=p["certified"],
        ))

    assert len(records) == 5

    result = evaluate(records)

    assert all(r.matching_records == 0 for r in result)
    assert all(not r.certified for r in result)
