"""Vista "Mastercard - Formato PMD": filas del PMD como vienen en la hoja."""
from decimal import Decimal

from app.repositories.cierre_redeban import filas_pmd_formato


def _fila(**extra):
    base = {"numero_linea": 7, "PRODUCTO_SERVICIO": "COMPRAS NACIONALES", "NIVEL": "1",
            "ES_CONTROL": False, "DEBITO_CANTIDAD": 3, "DEBITO_VALOR": Decimal("1500.2500"),
            "DEBITO_COMISION_INTERCAMBIO": Decimal("12.0000"), "DEBITO_COMISION_ADMIN": None,
            "DEBITO_NETO": Decimal("1488.2500"), "CREDITO_CANTIDAD": 0, "CREDITO_VALOR": Decimal("0"),
            "CREDITO_COMISION_INTERCAMBIO": None, "CREDITO_COMISION_ADMIN": None,
            "CREDITO_NETO": None, "TOTAL": Decimal("1488.2500")}
    return {**base, **extra}


def test_conserva_decimales_y_no_convierte_vacios_en_cero():
    (f,) = filas_pmd_formato([_fila()])
    assert f["producto_servicio"] == "COMPRAS NACIONALES" and f["nivel"] == "1"
    assert f["debito_valor"] == "1500.2500"
    assert f["debito_cantidad"] == "3"
    assert f["credito_valor"] == "0"          # cero explicito se mantiene
    assert f["debito_comision_admin"] is None  # vacio no es cero
    assert f["info"] is None


def test_marca_filas_de_control():
    (f,) = filas_pmd_formato([_fila(PRODUCTO_SERVICIO="TOTAL PRODUCTOS PMD", ES_CONTROL=True)])
    assert f["info"] == "CONTROL"


def test_respeta_el_orden_y_sin_pmd_devuelve_lista_vacia():
    filas = filas_pmd_formato([_fila(numero_linea=1), _fila(numero_linea=2)])
    assert [f["numero_linea"] for f in filas] == [1, 2]
    assert filas_pmd_formato([]) == []
