"""Validacion de la captura manual de la Plantilla Maestra (sin BD)."""
from decimal import Decimal

import pytest

from app.repositories.plantilla_captura import CapturaPlantillaInvalida, validar_captura_plantilla


def test_claves_fila_lado_y_borrado():
    r = validar_captura_plantilla({"4c": "47049982797", "4D": "522,383,445", "29D": "", "5C": None})
    assert r == {(4, "C"): Decimal("47049982797"), (4, "D"): Decimal("522383445"),
                 (29, "D"): None, (5, "C"): None}


@pytest.mark.parametrize("valores, error", [
    ({}, "CAPTURA_VACIA"),
    ({"3D": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"30C": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"48D": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"4X": "1"}, "CELDA_NO_CAPTURABLE"),
    ({"4D": 1.5}, "VALOR_INVALIDO"),
    ({"4D": "abc"}, "VALOR_INVALIDO"),
    ({"4D": "NaN"}, "VALOR_INVALIDO"),
    ({"4D": "1.12345"}, "DEMASIADOS_DECIMALES"),
])
def test_rechaza_capturas_invalidas(valores, error):
    with pytest.raises(CapturaPlantillaInvalida, match=error):
        validar_captura_plantilla(valores)
