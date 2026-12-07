"""Pruebas estaticas. No conectan a PostgreSQL."""

from dataclasses import replace

import pytest

from recon360.sql_validation import (
    prepare_ddl,
    _read_source,
    SCHEMA,
)


def test_preparacion_exitosa():
    result = prepare_ddl()

    assert result.schema == SCHEMA
    assert result.source_hash
    assert result.prepared_hash


def test_hashes_distintos():
    result = prepare_ddl()
    assert result.source_hash != result.prepared_hash


def test_no_quedan_tablas_public_recon():
    result = prepare_ddl()
    assert "public.recon_" not in result.sql


def test_esquema_destino_presente():
    result = prepare_ddl()
    assert f"{SCHEMA}.recon_regla" in result.sql


def test_rechaza_tabla_ajena():
    source = _read_source()
    source += "\nCREATE TABLE public.tabla_ajena(id INT);"

    with pytest.raises(ValueError):
        prepare_ddl(source)


def test_rechaza_operacion_destructiva():
    source = _read_source()
    source += "\nDROP TABLE public.con_jornada;"

    with pytest.raises(ValueError):
        prepare_ddl(source)


def test_rechaza_ddl_vacio():
    with pytest.raises(ValueError):
        prepare_ddl("")


def test_no_contiene_commit():
    result = prepare_ddl()
    assert "\nCOMMIT;" not in result.sql


def test_no_contiene_begin_externo():
    result = prepare_ddl()
    assert "\nBEGIN;" not in result.sql


def test_rechaza_rollback_externo():
    source = _read_source()

    source = source.replace(
        "COMMIT;",
        "ROLLBACK;\nCOMMIT;",
        1,
    )

    with pytest.raises(ValueError):
        prepare_ddl(source)
