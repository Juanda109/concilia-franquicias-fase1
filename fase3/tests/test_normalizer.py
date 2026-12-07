from datetime import date
from decimal import Decimal

import pytest

from recon360.read_adapter import SourceRecord
from recon360.normalizer import normalize_source


def registro(tipo="CAET", **campos):
    datos = {
        "id_archivo": 6170,
        "linea_origen": 12,
        "fecha_contable": date(2026, 11, 19),
        "tipo_archivo": tipo,
        "vl_total": Decimal("1250.0000"),
        "vl_interc": Decimal("25.5000"),
    }
    datos.update(campos)

    return SourceRecord(
        source_type=tipo,
        file_id=6170,
        source_line=12,
        fields=datos,
        journey_id=6961,
        version=2,
    )


def test_conserva_importes_originales():
    result = normalize_source(registro())

    valores = {a.concept: a.value for a in result.amounts}

    assert valores["vl_total"] == Decimal("1250.0000")
    assert valores["vl_interc"] == Decimal("25.5000")
    assert not result.eligible_for_matching


def test_no_convierte_nulo_en_cero():
    result = normalize_source(registro(vl_interc=None))

    assert "vl_interc" not in {
        a.concept for a in result.amounts
    }


def test_conserva_cero_explicito():
    result = normalize_source(
        registro(vl_interc=Decimal("0.0000"))
    )

    valores = {a.concept: a.value for a in result.amounts}
    assert valores["vl_interc"] == Decimal("0.0000")


@pytest.mark.parametrize("valor", [1.25, True, "1250.00"])
def test_rechaza_tipos_monetarios_no_autorizados(valor):
    with pytest.raises(ValueError):
        normalize_source(registro(vl_total=valor))


def test_rechaza_tipo_canje_incompatible():
    with pytest.raises(ValueError):
        normalize_source(registro(tipo_archivo="CANT"))


def test_host_conserva_procedencia_sin_inventar_importes():
    source = SourceRecord(
        source_type="HA32",
        file_id=6176,
        source_line=4,
        fields={
            "id_archivo": 6176,
            "linea_origen": 4,
            "fecha_contable": date(2026, 11, 19),
            "campos_origen": {"cuenta": "196095001838"},
        },
        journey_id=6961,
        version=1,
    )

    result = normalize_source(source)

    assert result.source_type == "HA32"
    assert result.file_id == 6176
    assert result.amounts == ()
    assert not result.eligible_for_matching


def test_rechaza_registro_sin_version():
    source = registro()
    source = SourceRecord(
        source_type=source.source_type,
        file_id=source.file_id,
        source_line=source.source_line,
        fields=source.fields,
        journey_id=source.journey_id,
        version=None,
    )

    with pytest.raises(ValueError):
        normalize_source(source)
