"""Validacion de la captura manual de la Plantilla Maestra (sin BD)."""
from decimal import Decimal

import pytest

from app.repositories.plantilla_captura import CapturaPlantillaInvalida, validar_captura_plantilla


def test_claves_fila_lado_y_borrado():
    r = validar_captura_plantilla({"4c": "47049982797", "4D": "522,383,445", "29D": "", "5C": None})
    assert r == {(4, "C"): Decimal("47049982797"), (4, "D"): Decimal("522383445"),
                 (29, "D"): None, (5, "C"): None}


def test_filas_del_cuadre_canje_manual():
    assert validar_captura_plantilla({"42D": "1500", "54C": "-20.5", "48D": ""}) == \
        {(42, "D"): Decimal("1500"), (54, "C"): Decimal("-20.5"), (48, "D"): None}


def test_refe_de_devolucion_de_ventas():
    assert validar_captura_plantilla({"18R": "251126", "16R": "031126", "17R": ""}) == \
        {(18, "R"): Decimal("251126"), (16, "R"): Decimal("31126"), (17, "R"): None}


@pytest.mark.parametrize("valores, error", [
    ({}, "CAPTURA_VACIA"),
    ({"15R": "251126"}, "CELDA_NO_CAPTURABLE"),
    ({"24R": "251126"}, "CELDA_NO_CAPTURABLE"),
    ({"18R": "321126"}, "REFE_INVALIDA"),
    ({"18R": "25.11"}, "REFE_INVALIDA"),
    ({"18R": 251126.0}, "REFE_INVALIDA"),
    ({"3D": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"30C": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"41D": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"55D": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"48R": "251126"}, "CELDA_NO_CAPTURABLE"),
    ({"4X": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"4D": 1.5}, "VALOR_INVALIDO"),
    ({"4D": "abc"}, "VALOR_INVALIDO"),
    ({"4D": "NaN"}, "VALOR_INVALIDO"),
    ({"4D": "1.12345"}, "DEMASIADOS_DECIMALES"),
])
def test_rechaza_capturas_invalidas(valores, error):
    with pytest.raises(CapturaPlantillaInvalida, match=error):
        validar_captura_plantilla(valores)
