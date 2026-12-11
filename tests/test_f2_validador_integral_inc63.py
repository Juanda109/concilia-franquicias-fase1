from decimal import Decimal
import pytest
from app.services.fase2.validador_integral_inc63 import _agrupar, _comparar_filas, _decimal


def fila(n, nivel, db, cr, neto):
    return {'fila_excel': n, 'nivel_1': nivel, 'codigo_operacion': None,
            'debito': db, 'credito': cr, 'neto': neto}


def test_agrupacion_y_control_por_fila():
    grupos, sin_nivel, errores = _agrupar([fila(4, '1.1', 100, -20, 80), fila(5, '1.1', 2, -1, 2)])
    assert grupos['1.1']['neto'] == Decimal(82)
    assert len(errores) == 1
    assert not sin_nivel


def test_vacios_y_duplicados():
    grupos, sin_nivel, _ = _agrupar([fila(4, None, None, 0, None)])
    assert sin_nivel[0]['debito_original'] is None
    with pytest.raises(ValueError, match='duplicada'):
        _agrupar([fila(4, '1.1', 0, 0, 0), fila(4, '1.1', 0, 0, 0)])


def test_comparacion_normaliza_niveles_vacios():
    r = _comparar_filas([fila(4, None, 0, 0, 0)], [fila(4, '', 0.0, 0.0, 0.0)])
    assert r['niveles_diferentes_normalizados'] == 0
    assert r['filas_monetarias_diferentes'] == 0


def test_decimal_invalido():
    with pytest.raises(ValueError):
        _decimal('NaN')
