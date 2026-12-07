from datetime import date

from recon360.reconciliation_service import DiagnosticRecord
from recon360.candidate_engine import identify_candidates


def record(source, file_id, account, day, line=1):
    return DiagnosticRecord(
        journey_id=6961,
        source_type=source,
        file_id=file_id,
        file_version=1,
        source_line=line,
        fields={
            "account": account,
            "accounting_date": day,
        },
    )


def test_identifica_candidato():
    records = [
        record("HA22", 6174, "196095001838", date(2026, 11, 19)),
        DiagnosticRecord(
            journey_id=6961,
            source_type="CAET",
            file_id=6170,
            file_version=2,
            source_line=1,
            fields={
                "cuenta": "196095001838",
                "fecha_contable": date(2026, 11, 19),
            },
        ),
    ]

    result = identify_candidates(records)

    assert len(result) == 1
    assert result[0].criterion == "MISMA_CUENTA_Y_FECHA"
    assert result[0].certified is False


def test_no_relaciona_cuentas_distintas():
    records = [
        record("HA22", 6174, "100", date(2026, 11, 19)),
        record("CANT", 6183, "200", date(2026, 11, 19)),
    ]

    assert identify_candidates(records) == []


def test_no_relaciona_fechas_distintas():
    records = [
        record("HA22", 6174, "100", date(2026, 11, 19)),
        DiagnosticRecord(
            journey_id=6961,
            source_type="CAET",
            file_id=6170,
            file_version=2,
            source_line=1,
            fields={
                "cuenta": "100",
                "fecha_contable": date(2026, 11, 18),
            },
        ),
    ]

    assert identify_candidates(records) == []


def test_no_relaciona_fuentes_host_entre_si():
    records = [
        record("HA22", 6174, "100", date(2026, 11, 19)),
        record("HA32", 6176, "100", date(2026, 11, 19)),
    ]

    assert identify_candidates(records) == []


def test_candidato_con_campos_reales_caet():
    registros = [
        record("HA22", 6174, "196095001838", date(2026, 11, 19)),
        DiagnosticRecord(
            journey_id=6961,
            source_type="CAET",
            file_id=6170,
            file_version=2,
            source_line=1,
            fields={
                "cuenta": "196095001838",
                "fecha_contable": date(2026, 11, 19),
            },
        ),
    ]

    candidatos = identify_candidates(registros)

    assert len(candidatos) == 1
    assert candidatos[0].certified is False


def test_no_infiere_cuenta_de_carta():
    registros = [
        record("HA22", 6174, "196095001838", date(2026, 11, 19)),
        DiagnosticRecord(
            journey_id=6961,
            source_type="CARTA_COMPENSACION",
            file_id=6172,
            file_version=1,
            source_line=1,
            fields={
                "fecha_contable": date(2026, 11, 19),
                "id_carta_detalle": 441,
            },
        ),
    ]

    assert identify_candidates(registros) == []
