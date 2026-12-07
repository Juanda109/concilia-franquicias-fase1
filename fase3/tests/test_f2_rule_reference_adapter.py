from dataclasses import replace
from copy import deepcopy
from datetime import date
import json

import pytest

from recon360.reconciliation_service import DiagnosticRecord
from recon360.f2_rule_reference_adapter import (
    load_references, relate_host,
)


def host(account="299095302", source="HA22"):
    return DiagnosticRecord(
        journey_id=6961,
        source_type=source,
        file_id=6174,
        file_version=1,
        source_line=1,
        fields={"account": account},
    )


def test_siete_referencias():
    refs = load_references()
    assert len(refs) == 7
    assert len({r.rule_id for r in refs}) == 7


def test_tres_referencias_host():
    refs = load_references()
    linked = [r for r in refs if r.host_account]
    assert {r.rule_id for r in linked} == {
        "F2-016-02", "F2-016-05", "F2-016-06"
    }
    assert all(r.host_account == "299095302" for r in linked)


def test_nunca_autoriza():
    assert all(
        not r.operationally_authorized
        for r in load_references()
    )


def test_preserva_evidencias():
    refs = load_references()
    ref = next(r for r in refs if r.rule_id == "F2-016-02")
    assert "TR-F2-001" in ref.evidence_ids
    assert ref.pending


def test_relaciones_host_documentales():
    result = relate_host(
        [host()],
        load_references(),
        {"299095302": {"proceso_cuadre": "CANJE_ELECTRONICO_CREDITO"}},
    )
    assert len(result) == 3
    assert all(not r.certified for r in result)


def test_no_relaciona_fuente_no_documentada():
    result = relate_host(
        [host(source="HA26")],
        load_references(),
        {"299095302": {}},
    )
    assert result == []


def test_no_relaciona_cuenta_no_homologada():
    assert relate_host([host()], load_references(), {}) == []


def test_rechaza_referencia_autorizada_artificial():
    refs = load_references()
    refs[1] = replace(refs[1], operationally_authorized=True)
    with pytest.raises(PermissionError):
        relate_host([host()], refs, {"299095302": {}})


def test_rechaza_registro_certificado():
    with pytest.raises(ValueError):
        relate_host(
            [replace(host(), certified=True)],
            load_references(),
            {"299095302": {}},
        )


def test_rechaza_contradiccion(tmp_path):
    from recon360.f2_rule_reference_adapter import BASE

    a = json.loads(
        (BASE / "matriz_propuesta_credibanco.json").read_text(
            encoding="utf-8-sig"
        )
    )
    b = json.loads(
        (BASE / "matriz_evidencias_credibanco.json").read_text(
            encoding="utf-8-sig"
        )
    )

    b = deepcopy(b)
    b["reglas"][0]["tx"] = "99"

    pa = tmp_path / "propuesta.json"
    pb = tmp_path / "evidencias.json"

    pa.write_text(json.dumps(a), encoding="utf-8")
    pb.write_text(json.dumps(b), encoding="utf-8")

    with pytest.raises(ValueError, match="Contradiccion"):
        load_references(pa, pb)


def test_rechaza_catalogo_autorizado_sin_movimientos():
    refs = load_references()
    refs[0] = replace(
        refs[0],
        operationally_authorized=True,
    )

    with pytest.raises(PermissionError):
        relate_host([], refs, {})
