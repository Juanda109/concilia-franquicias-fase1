"""Reglas reales de F1, sin DB ni dobles de prueba de los modulos."""
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile
from collections import Counter
import pytest
from app.parsers import depo_reglas_f1 as d

SHA_DEPO = '31e1e83d4f7105485fb3682002d7a3627823b65784038ff779dcf81c5142c898'
SHA_ZIPS = {'bb8005434e4a8e6e31d784e458907470d49a8df72f0279f00b6c93cc338d05b4',
            '057f189cb096f87fd05a35a1ae858da05429586e08e7c2c86b7037ad554837cd'}
NOMBRE = 'GOF.E0007.GRMRV05.F261130.RD001.DEPO.TXT'


def original():
    p = Path(os.environ['CONCILIA_CREDIBANCO_5160_ZIP'])
    assert hashlib.sha256(p.read_bytes()).hexdigest() in SHA_ZIPS
    with ZipFile(p) as z:
        m = json.loads(z.read('manifest.json'))
        assert m['jornada'] == 5160 and m['fecha_contable'] == '2026-11-30'
        f, = [f for f in m['fuentes'] if f['tipo_insumo'] == 'DEPO']
        assert f['id_archivo'] == 4583 and f['sha256'] == SHA_DEPO
        b = z.read(f['ruta_zip'])
    assert hashlib.sha256(b).hexdigest() == SHA_DEPO
    return b


def fila(**kw):
    return dict(dict(TIPO_MOVIMIENTO='08', VALOR_TOTAL='000000100',
        VALOR_INTERCAMBIO_2='000000100', INDICADOR_CASH_BACK='000',
        NO_TARJETA='0'*19), **kw)


@pytest.mark.parametrize('tipo', sorted(d.TIPOS_PERSISTIBLES))
def test_tipos_incluidos_con_tasa_cero(tipo):
    assert d.evaluar_filtro(fila(TIPO_MOVIMIENTO=tipo), 280) == (True, 0)


@pytest.mark.parametrize('cnb', sorted(d.CNB))
def test_seis_indicadores_cnb(cnb):
    assert d.evaluar_filtro(fila(INDICADOR_CASH_BACK=cnb), 282) == (True, 0)


@pytest.mark.parametrize('v', [None, '', ' ', 'X', '1.0', '-1', '+1', '1_0', '1234567890', '１２３', True, 0])
@pytest.mark.parametrize('campo', ['VALOR_TOTAL', 'VALOR_INTERCAMBIO_2'])
def test_operando_invalido_no_se_convierte_en_cero(v, campo):
    r = fila(**{campo:v})
    assert d._tasa_intercambio(r) is None
    with pytest.raises(d.ErrorReglaDEPO, match='ausente o invalido'):
        d.evaluar_filtro(r, 282)
    # Tampoco se publica una tasa inventada en movimientos obligatorios.
    r['TIPO_MOVIMIENTO'] = '06'
    with pytest.raises(d.ErrorReglaDEPO, match='ausente o invalido'):
        d.evaluar_filtro(r, 282)


@pytest.mark.parametrize('tipo,total,segundo,esperado', [
    ('06','100','90',10), ('26','100','90',-10),
    ('26','90','100',10), ('06','90','100',-10),
    ('08','999999999','0',999999999), ('08','0','999999999',-999999999)])
def test_signo_y_precision(tipo,total,segundo,esperado):
    assert d.evaluar_filtro(fila(TIPO_MOVIMIENTO=tipo,VALOR_TOTAL=total,VALOR_INTERCAMBIO_2=segundo),282)==(True,esperado)


def test_control_05_tiene_precedencia():
    assert d.evaluar_filtro(fila(TIPO_MOVIMIENTO='05',VALOR_TOTAL='X',INDICADOR_CASH_BACK='010'),280)==(False,None)


def test_descarte_sin_regla_demostrado():
    assert d.evaluar_filtro(fila(),280)==(False,0)


@pytest.mark.parametrize('tarjeta',['00003'+'0'*14, '', None, '0'*18])
def test_amex_o_identidad_incierta_no_se_descarta(tarjeta):
    with pytest.raises(d.ErrorReglaDEPO,match='elegibilidad no demostrada') as exc:
        d.evaluar_filtro(fila(NO_TARJETA=tarjeta),282)
    assert exc.value.codigo=='AMEX_ELEGIBILIDAD_PENDIENTE'
    assert d.evaluar_filtro(fila(NO_TARJETA=tarjeta,TIPO_MOVIMIENTO='06'),282)==(True,0)
    assert d.evaluar_filtro(fila(NO_TARJETA=tarjeta,VALOR_TOTAL='101'),282)==(True,1)


@pytest.mark.parametrize('cnb',['',None,'X','01'])
def test_cnb_sin_coincidencia_literal(cnb):
    # Excel usa pertenencia literal; no inventar una nueva regla CNB.
    assert d.evaluar_filtro(fila(INDICADOR_CASH_BACK=cnb),282)==(False,0)


@pytest.mark.parametrize('longitud',[2,100,266])
def test_movimiento_truncado(longitud):
    with pytest.raises(d.ErrorReglaDEPO) as exc:
        d.evaluar_filtro(fila(),longitud)
    assert exc.value.codigo=='LONGITUD_INVALIDA'


def test_original_5160_sin_cambio_de_poblacion():
    grupos=Counter(); tasas=Counter(); n=0
    for l in original().decode('ascii').splitlines():
        # Lectura independiente de las posiciones documentadas.
        r=fila(TIPO_MOVIMIENTO=l[:2],NO_TARJETA=l[55:74].strip(),
               VALOR_TOTAL=l[122:131].strip(),VALOR_INTERCAMBIO_2=l[245:254].strip(),
               INDICADOR_CASH_BACK=l[264:267].strip())
        conservar,tasa=d.evaluar_filtro(r,len(l))
        assert conservar and tasa==int(l[122:131])-int(l[245:254])
        oficina=l[51:55]; grupos[oficina]+=int(l[122:131]); tasas[oficina]+=tasa;n+=1
    assert n==178
    assert grupos=={'0017':7605183038,'0090':1240980277}
    assert tasas=={'0017':96483734,'0090':0}
