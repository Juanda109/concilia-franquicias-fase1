from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from psycopg import sql

from recon360.read_adapter import ConciliaReadAdapter


@pytest.mark.parametrize(
    "fuente",
    ["CAIT", "DESCONOCIDA", "", "con_jornada"]
)
def test_rechaza_fuentes_no_permitidas(fuente):
    with pytest.raises(ValueError, match="Fuente no permitida"):
        ConciliaReadAdapter().read_authorized(6961, fuente, 1)


@pytest.mark.parametrize(
    "archivo",
    [0, -1, True, "123", None]
)
def test_rechaza_id_archivo_invalido(archivo):
    with pytest.raises(ValueError, match="file_id invalido"):
        ConciliaReadAdapter().read_authorized(6961, "CAET", archivo)


@pytest.mark.parametrize(
    "limite,offset",
    [(0, 0), (1001, 0), (100, -1)]
)
def test_rechaza_paginacion_invalida(limite, offset):
    with pytest.raises(ValueError):
        ConciliaReadAdapter().read_authorized(
            6961, "CAET", 1, limit=limite, offset=offset
        )


@contextmanager
def conexion_simulada(filas):
    cursor = MagicMock()
    cursor.fetchone.return_value = {"numero_version": 1}
    cursor.fetchall.return_value = filas

    conexion = MagicMock()

    # El primer WITH debe devolver la misma conexion.
    conexion.__enter__.return_value = conexion

    # El segundo WITH debe devolver el cursor configurado.
    conexion.cursor.return_value.__enter__.return_value = cursor

    yield conexion, cursor


def test_lectura_cant_conserva_importe_y_procedencia():
    importe = Decimal("123456789.1234")

    filas = [{
        "id_canje_detalle": 50,
        "id_archivo": 77,
        "linea_origen": 12,
        "tipo_archivo": "CANT",
        "vl_total": importe,
    }]

    with conexion_simulada(filas) as (conexion, cursor):
        with patch(
            "recon360.read_adapter.connection",
            return_value=conexion,
        ):
            registros = ConciliaReadAdapter().read_authorized(
                6961, "CANT", 77, limit=10
            )

    assert len(registros) == 1

    registro = registros[0]

    assert registro.source_type == "CANT"
    assert registro.file_id == 77
    assert registro.source_line == 12
    assert registro.fields["vl_total"] == importe
    assert isinstance(registro.fields["vl_total"], Decimal)

    llamadas = cursor.execute.call_args_list

    assert len(llamadas) == 3
    assert "REPEATABLE READ READ ONLY" in llamadas[0].args[0]

    consulta = llamadas[2].args[0]
    parametros = llamadas[2].args[1]

    assert isinstance(consulta, sql.Composed)
    assert parametros == [77, "CANT", 10, 0]


def test_lectura_host_conserva_json_original():
    campos = {
        "cuenta": "196095001838",
        "debe": "100.0000",
        "haber": "0.0000",
    }

    filas = [{
        "id_detalle": 9,
        "id_archivo": 81,
        "linea_origen": 4,
        "campos_origen": campos,
    }]

    with conexion_simulada(filas) as (conexion, cursor):
        with patch(
            "recon360.read_adapter.connection",
            return_value=conexion,
        ):
            registros = ConciliaReadAdapter().read_authorized(
                6961, "HA32", 81
            )

    assert registros[0].fields["campos_origen"] == campos
    assert registros[0].source_type == "HA32"

    parametros = cursor.execute.call_args_list[2].args[1]
    assert parametros == [81, 100, 0]
