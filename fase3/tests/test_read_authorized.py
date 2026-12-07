from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from recon360.read_adapter import (
    ConciliaReadAdapter,
    LecturaNoAutorizada,
)


@contextmanager
def conexion_simulada(autorizado, filas):
    cursor = MagicMock()
    cursor.fetchone.return_value = autorizado
    cursor.fetchall.return_value = filas

    conexion = MagicMock()
    conexion.__enter__.return_value = conexion
    conexion.cursor.return_value.__enter__.return_value = cursor

    yield conexion, cursor


@pytest.mark.parametrize(
    "fuente",
    ["CAIT", "MEP", "DESCONOCIDA", ""],
)
def test_fuentes_excluidas(fuente):
    with pytest.raises(ValueError):
        ConciliaReadAdapter().read_authorized(
            1, fuente, 2
        )


@pytest.mark.parametrize(
    "jornada,archivo",
    [(0, 1), (1, 0), (-1, 1), (1, -1), (True, 1)],
)
def test_identificadores_invalidos(jornada, archivo):
    with pytest.raises(ValueError):
        ConciliaReadAdapter().read_authorized(
            jornada, "CANT", archivo
        )


def test_lectura_directa_bloqueada():
    with pytest.raises(LecturaNoAutorizada):
        ConciliaReadAdapter().read_file("CANT", 77)


def test_version_no_autorizada():
    with conexion_simulada(None, []) as (conn, cursor):
        with patch(
            "recon360.read_adapter.connection",
            return_value=conn,
        ):
            with pytest.raises(LecturaNoAutorizada):
                ConciliaReadAdapter().read_authorized(
                    6961, "CANT", 77
                )

    assert cursor.execute.call_count == 2
    assert cursor.fetchall.call_count == 0


def test_lectura_autorizada_conserva_importe():
    importe = Decimal("123456789.1234")

    filas = [{
        "id_archivo": 77,
        "linea_origen": 12,
        "tipo_archivo": "CANT",
        "vl_total": importe,
    }]

    with conexion_simulada(
        {"numero_version": 2},
        filas,
    ) as (conn, cursor):
        with patch(
            "recon360.read_adapter.connection",
            return_value=conn,
        ):
            resultado = ConciliaReadAdapter().read_authorized(
                6961, "CANT", 77
            )

    assert len(resultado) == 1

    registro = resultado[0]

    assert registro.journey_id == 6961
    assert registro.file_id == 77
    assert registro.version == 2
    assert registro.source_type == "CANT"
    assert registro.source_line == 12
    assert registro.fields["vl_total"] == importe
    assert isinstance(registro.fields["vl_total"], Decimal)

    llamadas = cursor.execute.call_args_list
    assert len(llamadas) == 3
    assert "REPEATABLE READ READ ONLY" in llamadas[0].args[0]
    assert cursor.fetchone.call_count == 1
    assert cursor.fetchall.call_count == 1
