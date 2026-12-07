from recon360.reconciliation_service import DiagnosticRecord
from recon360.functional_mapping import build_functional_mapping


def host(account):
    return DiagnosticRecord(
        journey_id=6961,
        source_type="HA22",
        file_id=6174,
        file_version=1,
        source_line=1,
        fields={"account": account},
    )


def test_mapeo_documentado_pendiente():
    result = build_functional_mapping([
        host("196095001838")
    ])

    assert len(result) == 1
    item = result[0]

    assert item.documented_franchise == "CREDIBANCO"
    assert item.reconciliation_process == "DEPO_NACIONAL"
    assert item.status == "PENDIENTE_MAPEO_FUNCIONAL"
    assert item.related_source is None
    assert item.rule_id is None
    assert item.certified is False


def test_sin_homologacion():
    result = build_functional_mapping([
        host("999999999")
    ])

    assert result[0].status == "SIN_HOMOLOGACION"
    assert result[0].related_source is None


def test_no_inventa_campo_monetario():
    result = build_functional_mapping([
        host("299095302")
    ])

    assert result[0].monetary_field is None


def test_no_certifica():
    result = build_functional_mapping([
        host("299095408")
    ])

    assert all(not r.certified for r in result)


def test_no_clasifica_franquicia_como_host():
    fran = DiagnosticRecord(
        journey_id=6961,
        source_type="CAET",
        file_id=6170,
        file_version=2,
        source_line=1,
        fields={"cuenta": "196095001838"},
    )

    assert build_functional_mapping([fran]) == []
