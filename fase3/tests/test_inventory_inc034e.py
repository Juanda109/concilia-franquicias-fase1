"""F3-INC034E: functional inventory regression."""

import pytest

from fase3.api import recon360_diagnostic as api
from recon360 import real_evidence_inc026 as evidence
from recon360.read_adapter import TABLAS_PERMITIDAS
from recon360.agent_multisource_inc023 import FRANCHISE_SOURCES


EXPECTED = frozenset({
    "HA22", "HA26", "HA32",
    "CAET", "CANT", "DEPO",
    "CARTA_COMPENSACION",
    "PMD", "VSS",
})

ADDITIONAL = frozenset({
    "VISA_SS_INTERNATIONAL",
})


def test_nine_operational_sources():
    assert api.FUNCTIONAL_SOURCES == EXPECTED
    assert evidence.FUNCTIONAL_SOURCES == EXPECTED
    assert api.MAX_FUNCTIONAL_FILES == 9


def test_documentary_sources():
    assert api.DOCUMENTARY_SOURCES == ADDITIONAL
    assert evidence.TECHNICAL_ADDITIONAL == ADDITIONAL
    assert api.MAX_FILES == 10


def test_read_adapter_inventory():
    assert set(TABLAS_PERMITIDAS) == EXPECTED | ADDITIONAL


def test_redeban_only_pmd():
    assert FRANCHISE_SOURCES["REDEBAN"] == frozenset({"PMD"})


@pytest.mark.parametrize("source", ["MEP", "CAIT"])
def test_excluded_operational_sources(source):
    assert source not in api.ALLOWED_SOURCES
    assert source not in evidence.FUNCTIONAL_SOURCES
    assert source not in TABLAS_PERMITIDAS
    assert all(
        source not in sources
        for sources in FRANCHISE_SOURCES.values()
    )


@pytest.mark.parametrize("source", ["MEP", "CAIT"])
def test_excluded_source_rejected_by_evidence_bridge(source):

    def unexpected_read(*args, **kwargs):
        pytest.fail("Excluded source reached the read engine")

    with pytest.raises(ValueError, match="Fuente no admitida"):
        evidence.build_real_evidence_context(
            1,
            [(source, 1)],
            integrate=unexpected_read,
        )
