"""Test-only sample selection; never substitute historical evidence."""
import os
from pathlib import Path

import pytest


def _validar_ruta(valor, variable):
    ruta = Path(valor).expanduser()
    if not ruta.is_file():
        pytest.fail(f"{variable}: archivo configurado no existe", pytrace=False)
    return str(ruta)


def ruta_historica():
    valor = os.getenv("CARTA_SAMPLE")
    if not valor:
        motivo = "Carta historica no disponible: CARTA_SAMPLE no configurado"
        if os.getenv("CARTA_HISTORICA_OBLIGATORIA") == "1":
            pytest.fail(motivo, pytrace=False)
        pytest.skip(motivo)
    return _validar_ruta(valor, "CARTA_SAMPLE")


def ruta_operativa():
    valor = os.getenv("CARTA_SAMPLE_AUTO")
    if valor:
        return _validar_ruta(valor, "CARTA_SAMPLE_AUTO")
    valor = os.getenv("CARTA_SAMPLE")
    if valor:
        return _validar_ruta(valor, "CARTA_SAMPLE")
    pytest.skip("Carta operativa no disponible: CARTA_SAMPLE_AUTO no configurado")
