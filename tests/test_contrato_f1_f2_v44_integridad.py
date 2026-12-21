"""Regresion determinista de integridad F1 -> F2 (casos sinteticos unitarios)."""
from decimal import Decimal
from itertools import permutations

import pytest

from app.parsers.canje_tii_f1 import calcular_tii
from app.parsers.depo_reglas_f1 import evaluar_filtro
from app.services.fase2.conexion_formulas_v44 import construir_entradas, evaluar_protegido
from app.services.fase2.cierre_credibanco_v67 import construir_totales_diagnosticos_canje

CONCEPTO = '017-CANJE RECIBIDO TARJETA CREDITO REVERSION VENTAS 26 VLR. TOTAL'
COMISION = '017-COMISIONES EXIT. TARJETA DEBITO ONLINE'


def fila(i, **kw):
    return dict(dict(id_archivo=i, linea_origen=1, tipo='CREDITO', cuenta=CONCEPTO,
                     cuentas_comisiones=COMISION, vl_interc=Decimal('10.25'),
                     vl_total=Decimal('12.50'), comision_op_exitosas=Decimal('2.25')), **kw)


def grupo(filas, clave):
    return next(r for r in construir_entradas(filas) if clave in r)


@pytest.mark.parametrize('campo,col', [('vl_interc','C'), ('vl_total','D'), ('comision_op_exitosas','F')])
@pytest.mark.parametrize('ausente', [None, ''])
def test_total_parcial_es_nulo(campo,col,ausente):
    fs=[fila(1),fila(2,**{campo:ausente})]
    r=grupo(fs,'E' if col=='F' else 'A')
    assert r[col] is None
    assert r['archivos']==[1,2]
    if col=='C': assert r['D']=='25.00'
    if col=='D': assert r['C']=='20.50'


def test_comision_toda_ausente_conserva_procedencia():
    r=grupo([fila(1,comision_op_exitosas=None),fila(2,comision_op_exitosas=None)],'E')
    assert r['F'] is None and r['archivos']==[1,2]


@pytest.mark.parametrize('tipo',[None,'',' '])
def test_conteo_de_filas_persistidas_como_v67(tipo):
    assert grupo([fila(1),fila(2,tipo=tipo)],'A')['B']=='2'


def test_conserva_cero_explicito_y_permutaciones():
    fs=[fila(1),fila(2,vl_interc=Decimal('-10.25'),vl_total=Decimal('-12.50'),
                    comision_op_exitosas=Decimal('-2.25')),
        fila(3,vl_interc=0,vl_total=0,comision_op_exitosas=0)]
    for orden in permutations(fs):
        r=grupo(orden,'A');c=grupo(orden,'E')
        assert r['B']=='3' and Decimal(r['C'])==Decimal(r['D'])==0
        assert Decimal(c['F'])==0
        assert r['archivos']==c['archivos']==[1,2,3]


@pytest.mark.parametrize('campo',['vl_interc','vl_total','comision_op_exitosas'])
@pytest.mark.parametrize('valor',[1.25,True,'NaN','Infinity','no numerico'])
def test_no_admite_importe_inexacto_o_invalido(campo,valor):
    with pytest.raises(ValueError):construir_entradas([fila(1,**{campo:valor})])


def test_no_acepta_identidad_duplicada():
    with pytest.raises(ValueError,match='duplicada'):construir_entradas([fila(1),fila(1)])


@pytest.mark.parametrize('intercambio,total',[(Decimal('3.01'),Decimal('4.05')),(None,Decimal('4.05')),(Decimal('0'),None),(None,None)])
def test_contrato_de_agregacion_coincide_con_v67(intercambio,total):
    fs=[fila(1),fila(2,vl_interc=intercambio,vl_total=total)]
    v44=grupo(fs,'A')
    v67=construir_totales_diagnosticos_canje([
        dict(cuenta=CONCEPTO,id_archivo=r['id_archivo'],tipo_archivo='CAET',cantidad=1,
             total_intercambio=r['vl_interc'],total_valor=r['vl_total'],
             nulos_interc=int(r['vl_interc'] is None),nulos_total=int(r['vl_total'] is None))
        for r in fs])[0]
    assert int(v44['B'])==v67['B']
    for c in ('C','D'):
        assert v44[c]==v67[c]
    assert v44['archivos']==v67['archivos']


def test_no_propaga_comision_o_intercambio_parciales_a_formula():
    fs=[fila(1),fila(2,vl_interc=None,comision_op_exitosas=None)]
    out=evaluar_protegido(construir_entradas(fs))
    por={r['celda']:r for r in out['resultados']}
    for c in ('G59','F75'):
        assert por[c]['valor_base'] is None
        assert por[c]['estado']=='SIN_IMPORTE_TOTALES'
    assert por['F57_COMPLETA']['valor'] is None
    assert por['I57']['valor'] is None and out['certificado'] is False


@pytest.mark.parametrize('a,b',[(0,0),(0,999999999),(999999999,0),(12,15),(15,12),(1234567,1234567)])
def test_propiedad_tii(a,b):
    assert calcular_tii('CREDITO','26',a,b)==a-b
    assert calcular_tii('CREDITO','26',b,a)==-(a-b)
    assert calcular_tii('DEBITO','26',a,b) is None


@pytest.mark.parametrize('a,b',[(0,0),(0,999999999),(999999999,0),(12,15),(15,12),(1234567,1234567)])
def test_propiedad_signo_depo(a,b):
    r=dict(VALOR_TOTAL=str(a),VALOR_INTERCAMBIO_2=str(b),INDICADOR_CASH_BACK='000',NO_TARJETA='0'*19)
    assert evaluar_filtro(dict(r,TIPO_MOVIMIENTO='06'),282)==(True,a-b)
    assert evaluar_filtro(dict(r,TIPO_MOVIMIENTO='26'),282)==(True,b-a)
    assert evaluar_filtro(dict(r,TIPO_MOVIMIENTO='05'),282)==(False,None)
