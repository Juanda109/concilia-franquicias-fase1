"""Controles de independencia de calculo INC021 (sin Excel externo ni DB)."""
from decimal import Decimal
import pytest
from openpyxl import Workbook
from app.services.fase2.paridad_plantilla_inc021 import (
    cargar_celdas_estrictas, evaluar, evaluar_estricto, DependenciaNoResuelta,
)


def test_cache_objetivo_no_es_calculo():
    c = {'A1': 12, 'A2': 8, 'A3': '=SUM(A1:A2)'}
    assert evaluar('A3', {'A3': 999}, c) == Decimal(999)
    assert evaluar_estricto('A3', c) == Decimal(20)


def test_cache_intermedia_no_es_calculo():
    c = {'A1': 12, 'A2': '=A1*2', 'A3': '=A2+1'}
    assert evaluar('A3', {'A2': 999}, c) == Decimal(1000)
    assert evaluar_estricto('A3', c) == Decimal(25)


def test_variacion_de_insumo():
    c = {'A1': 12, 'A2': '=A1*2', 'A3': '=A2+1'}
    assert evaluar_estricto('A3', c) == Decimal(25)
    c['A1'] = 15
    assert evaluar_estricto('A3', c) == Decimal(31)


@pytest.mark.parametrize('formula', ['=SUM(A1:A3)', '=+SUM(A1:A3)'])
def test_sum_y_blanco(formula):
    assert evaluar_estricto('A4', {'A1': 12, 'A3': -3, 'A4': formula}) == Decimal(9)


@pytest.mark.parametrize('formula', ['=[1]Hoja1!A1', '=Otra!A1', '=#REF!', '=IF(A1,1,0)', '=1/0'])
def test_bloqueos(formula):
    with pytest.raises(DependenciaNoResuelta):
        evaluar_estricto('A2', {'A1': 1, 'A2': formula})


def test_objetivo_literal_no_demuestra_paridad():
    with pytest.raises(DependenciaNoResuelta, match='Objetivo sin formula'):
        evaluar_estricto('A1', {'A1': 20})


def test_circular():
    with pytest.raises(DependenciaNoResuelta):
        evaluar_estricto('A1', {'A1': '=A2', 'A2': '=A1'})


@pytest.mark.parametrize('formula', ['=AK1+1', '=SUM(AJ1:AK1)'])
def test_fuera_de_alcance_no_es_cero(formula):
    with pytest.raises(DependenciaNoResuelta, match='fuera del alcance'):
        evaluar_estricto('A1', {'A1': formula})


def test_lectura_distingue_formula_y_texto(tmp_path):
    p = tmp_path / 'muestra.xlsx'
    w = Workbook()
    s = w.active
    s.title = 'PLANTILLA (2)'
    s['A1'] = 12
    s['A2'] = '=A1+3'
    s['A3'] = '=A1+100'
    s['A3'].data_type = 's'
    s['A4'] = '=A3+1'
    w.save(p)
    w.close()
    antes = p.read_bytes()
    c = cargar_celdas_estrictas(p)
    assert evaluar_estricto('A2', c) == Decimal(15)
    with pytest.raises(DependenciaNoResuelta):
        evaluar_estricto('A4', c)
    assert p.read_bytes() == antes
