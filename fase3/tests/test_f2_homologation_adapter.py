from recon360.reconciliation_service import DiagnosticRecord
from recon360.f2_homologation_adapter import classify_host


def host(account):
    return DiagnosticRecord(
        journey_id=6961,
        source_type="HA22",
        file_id=6174,
        file_version=1,
        source_line=1,
        fields={"account": account},
    )


def test_homologacion_documentada():
    result = classify_host([host("196095001838")])

    assert len(result) == 1
    assert result[0].franchise == "CREDIBANCO"
    assert result[0].reconciliation_process == "DEPO_NACIONAL"
    assert result[0].status == "HOMOLOGACION_DOCUMENTADA"
    assert not result[0].certified


def test_cuenta_sin_homologacion():
    result = classify_host([host("999999999")])

    assert result[0].status == "SIN_HOMOLOGACION"
    assert result[0].franchise is None


def test_no_clasifica_franquicias():
    record = DiagnosticRecord(
        journey_id=6961,
        source_type="CAET",
        file_id=6170,
        file_version=2,
        source_line=1,
        fields={"cuenta": "196095001838"},
    )

    assert classify_host([record]) == []


def test_no_certifica():
    result = classify_host([host("299095302")])

    assert result[0].certified is False
