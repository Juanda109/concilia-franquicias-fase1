import pytest

from recon360.matching_engine import evaluate_pair
from test_matching_engine import host, franchise, contexts, rule


def test_bloquea_regla_aprobada_sin_proveedor():
    hc, fc = contexts()

    with pytest.raises(
        PermissionError,
        match="autorizacion independiente",
    ):
        evaluate_pair(
            host(),
            franchise(),
            host_context=hc,
            franchise_context=fc,
            rules=[rule("APROBADA")],
        )


def test_regla_propuesta_no_habilita_comparacion():
    hc, fc = contexts()

    result = evaluate_pair(
        host(),
        franchise(),
        host_context=hc,
        franchise_context=fc,
        rules=[rule("PROPUESTA")],
    )

    assert result.status == "NO_ELEGIBLE"
    assert result.certified is False


def test_sin_reglas_no_habilita_comparacion():
    hc, fc = contexts()

    result = evaluate_pair(
        host(),
        franchise(),
        host_context=hc,
        franchise_context=fc,
        rules=[],
    )

    assert result.status == "NO_ELEGIBLE"
    assert result.certified is False
