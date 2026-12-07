from datetime import date
from decimal import Decimal

import pytest

from recon360.host_adapter import HostNormalizedRecord
from recon360.normalizer import (
    NormalizedAmount,
    NormalizedSourceRecord,
)
from recon360.matching_engine import evaluate_pair


FECHA = date(2026, 11, 19)


def host():
    return HostNormalizedRecord(
        journey_id=6961,
        file_id=6174,
        file_version=1,
        source_type="HA22",
        source_line=4,
        host_result_id=900,
        accounting_date=FECHA,
        account="196095001838",
        center="17",
        reference=None,
        concept=None,
        debit=Decimal("1250.00"),
        credit=Decimal("25.50"),
        balance=None,
        normalized_value=Decimal("1224.50"),
        correlation_id="test-host",
    )


def franchise():
    return NormalizedSourceRecord(
        journey_id=6961,
        file_id=6170,
        file_version=2,
        source_type="CAET",
        source_line=12,
        accounting_date=FECHA,
        account="299095303",
        amounts=(
            NormalizedAmount(
                "vl_total", Decimal("1224.50")
            ),
        ),
    )


def contexts(verified=True):
    h = host()
    f = franchise()

    return (
        {
            "id_archivo": h.file_id,
            "id_host_resultado": h.host_result_id,
            "tx_host": h.source_type,
            "cuenta": h.account,
            "fecha_contable": h.accounting_date,
            "linea_origen": h.source_line,
            "centro": h.center,
            "concepto": h.concept,
            "valor_debe": h.debit,
            "valor_haber": h.credit,
            "valor_saldo": h.balance,
            "valor_normalizado": h.normalized_value,
            "origen_verificado": verified,
        },
        {
            "id_archivo": f.file_id,
            "tipo_archivo": f.source_type,
            "cuenta": f.account,
            "fecha_contable": f.accounting_date,
            "linea_origen": f.source_line,
            "vl_total": Decimal("1224.50"),
        },
    )


def rule(status="APROBADA"):
    return {
        "id_regla": "TEST-F3-004",
        "estado_regla": status,
        "fuente_host": "HA22",
        "tipo_insumo": "CAET",
        "cuenta_host": "196095001838",
        "cuenta_franquicia": "299095303",
        "campo_host": "valor_normalizado",
        "campo_franquicia": "vl_total",
        "factor_signo": Decimal("1"),
        "tolerancia": Decimal("0"),
    }


def run(rules, verified=True):
    hc, fc = contexts(verified)

    return evaluate_pair(
        host(),
        franchise(),
        host_context=hc,
        franchise_context=fc,
        rules=rules,
    )


def test_coincidencia_es_candidata_no_certificada():
    with pytest.raises(
        PermissionError, match="autorizacion independiente"
    ):
        run([rule()])


def test_regla_propuesta_no_habilita_cruce():
    result = run([rule("PROPUESTA")])

    assert result.status == "NO_ELEGIBLE"
    assert result.f2_status == "SIN_MAPEO"


def test_sin_regla_no_elegible():
    result = run([])

    assert result.status == "NO_ELEGIBLE"


def test_origen_no_verificado():
    with pytest.raises(
        PermissionError, match="autorizacion independiente"
    ):
        run([rule()], verified=False)


def test_reglas_ambiguas():
    with pytest.raises(
        PermissionError, match="autorizacion independiente"
    ):
        run([rule(), rule()])


def test_diferencia_no_certificada():
    hc, fc = contexts()
    fc["vl_total"] = Decimal("1200.00")

    f = franchise()
    from dataclasses import replace

    f = replace(
        f,
        amounts=(
            NormalizedAmount(
                "vl_total", Decimal("1200.00")
            ),
        ),
    )

    with pytest.raises(
        PermissionError, match="autorizacion independiente"
    ):
        evaluate_pair(
            host(),
            f,
            host_context=hc,
            franchise_context=fc,
            rules=[rule()],
        )


def test_rechaza_importe_contexto_alterado():
    hc, fc = contexts()
    fc["vl_total"] = Decimal("999.00")

    with pytest.raises(ValueError, match="Importe franquicia"):
        evaluate_pair(
            host(),
            franchise(),
            host_context=hc,
            franchise_context=fc,
            rules=[rule()],
        )


def test_rechaza_origen_no_declarado():
    hc, fc = contexts()
    hc.pop("origen_verificado")

    with pytest.raises(ValueError, match="verificacion explicita"):
        evaluate_pair(
            host(),
            franchise(),
            host_context=hc,
            franchise_context=fc,
            rules=[rule()],
        )
