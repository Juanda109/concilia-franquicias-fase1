from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from recon360.host_adapter import ConciliaHostReadAdapter
from recon360.read_adapter import LecturaNoAutorizada


def conexion_simulada(autorizado, filas):
    cursor = MagicMock()
    cursor.fetchone.return_value = autorizado
    cursor.fetchall.return_value = filas

    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor

    return conn, cursor


@pytest.mark.parametrize("fuente", [
    "CAET", "CANT", "MEP", "CAIT", "DESCONOCIDA"
])
def test_rechaza_fuentes_no_host(fuente):
    with pytest.raises(ValueError):
        ConciliaHostReadAdapter().read_host_normalized(
            6961, fuente, 6174
        )


@pytest.mark.parametrize("jornada,archivo", [
    (0, 6174), (-1, 6174), (6961, 0),
    (6961, -1), (True, 6174)
])
def test_rechaza_identificadores_invalidos(jornada, archivo):
    with pytest.raises(ValueError):
        ConciliaHostReadAdapter().read_host_normalized(
            jornada, "HA22", archivo
        )


@pytest.mark.parametrize("limite,offset", [
    (0, 0), (1001, 0), (100, -1)
])
def test_rechaza_paginacion_invalida(limite, offset):
    with pytest.raises(ValueError):
        ConciliaHostReadAdapter().read_host_normalized(
            6961, "HA22", 6174,
            limit=limite, offset=offset
        )


def test_rechaza_archivo_no_autorizado():
    conn, cursor = conexion_simulada(None, [])

    with patch(
        "recon360.host_adapter.connection",
        return_value=conn,
    ):
        with pytest.raises(LecturaNoAutorizada):
            ConciliaHostReadAdapter().read_host_normalized(
                6961, "HA22", 6174
            )

    assert cursor.execute.call_count == 2
    cursor.fetchall.assert_not_called()


@pytest.mark.parametrize("tipo,archivo", [
    ("HA22", 6174),
    ("HA26", 6175),
    ("HA32", 6176),
])
def test_conserva_importes_y_procedencia(tipo, archivo):
    fila = {
        "id_host_resultado": 900,
        "id_archivo": archivo,
        "fecha_contable": date(2026, 11, 19),
        "tx_host": tipo,
        "cuenta": "196095001838",
        "centro": "17",
        "referencia": None,
        "concepto": None,
        "valor_debe": Decimal("1250.00"),
        "valor_haber": Decimal("25.50"),
        "valor_saldo": None,
        "valor_normalizado": Decimal("1224.50"),
        "linea_origen": 12,
        "correlation_id": "test-host",
        "numero_version": 1,
    }

    conn, cursor = conexion_simulada(
        {"numero_version": 1},
        [fila],
    )

    with patch(
        "recon360.host_adapter.connection",
        return_value=conn,
    ):
        resultado = ConciliaHostReadAdapter().read_host_normalized(
            6961, tipo, archivo
        )

    assert len(resultado) == 1
    registro = resultado[0]

    assert registro.source_type == tipo
    assert registro.file_id == archivo
    assert registro.file_version == 1
    assert registro.source_line == 12
    assert registro.debit == Decimal("1250.00")
    assert registro.credit == Decimal("25.50")
    assert registro.normalized_value == Decimal("1224.50")
    assert registro.correlation_id == "test-host"
    assert not registro.eligible_for_matching

    assert cursor.execute.call_count == 3
    assert "REPEATABLE READ READ ONLY" in (
        cursor.execute.call_args_list[0].args[0]
    )


def test_rechaza_version_inconsistente():
    fila = {
        "numero_version": 2,
    }

    conn, cursor = conexion_simulada(
        {"numero_version": 1},
        [fila],
    )

    with patch(
        "recon360.host_adapter.connection",
        return_value=conn,
    ):
        with pytest.raises(
            ValueError, match="Version Host inconsistente"
        ):
            ConciliaHostReadAdapter().read_host_normalized(
                6961, "HA22", 6174
            )
