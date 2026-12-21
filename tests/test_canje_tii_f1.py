"""Regla productiva TII y controles de referencia independientes del parser."""
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile
import pytest
from app.parsers.canje_tii_f1 import ErrorTII, calcular_tii

SHA_ZIPS = {
    'bb8005434e4a8e6e31d784e458907470d49a8df72f0279f00b6c93cc338d05b4',
    '057f189cb096f87fd05a35a1ae858da05429586e08e7c2c86b7037ad554837cd',
}
FUENTES = {
    'CAET': (4580, 244, '06', 12152248395, '6cceff8cf4da1a5da38cd2e04f3673507cd4a829127c40172630d349f3a5a262'),
    'CANT': (4582, 19, '04', 926222038, 'afac484f46080519741305d8f1380d4920b2bfad6561315b2dd5a2a5dde0ba71'),
}


def original(tipo):
    p = Path(os.environ['CONCILIA_CREDIBANCO_5160_ZIP'])
    assert hashlib.sha256(p.read_bytes()).hexdigest() in SHA_ZIPS
    with ZipFile(p) as z:
        m = json.loads(z.read('manifest.json'))
        assert m['jornada'] == 5160 and m['fecha_contable'] == '2026-11-30'
        f, = [f for f in m['fuentes'] if f['tipo_insumo'] == tipo]
        assert f['id_archivo'] == FUENTES[tipo][0] and f['sha256'] == FUENTES[tipo][4]
        b = z.read(f['ruta_zip'])
    assert hashlib.sha256(b).hexdigest() == FUENTES[tipo][4]
    return f['nombre_archivo'], b


@pytest.mark.parametrize('total,interc,esperado', [
    ('000000100', '000000090', 10), ('90', '100', -10),
    ('100', '100', 0), ('0', '0', 0), ('0', '100', -100),
    ('100', '0', 100), ('999999999', '0', 999999999),
    ('0', '999999999', -999999999), (100, 90, 10),
    ('+100', '-90', 190),
])
def test_tii_operandos_validos(total, interc, esperado):
    assert calcular_tii('CREDITO', '26', total, interc) == esperado


@pytest.mark.parametrize('valor', [None, '', ' ', 'X', '1.0', '1_0', '1 0', '１２３', True, False, 0.0])
@pytest.mark.parametrize('campo', ['VL_TOTAL', 'VL_INTERC'])
def test_tii_operando_invalido(valor, campo):
    args = (valor, '100') if campo == 'VL_TOTAL' else ('100', valor)
    with pytest.raises(ErrorTII, match=campo) as exc:
        calcular_tii('CREDITO', '26', *args)
    assert exc.value.codigo == 'TII_OPERANDO_INVALIDO'


@pytest.mark.parametrize('tipo,tx', [('DEBITO','26'), ('CREDITO','02'), ('CREDITO','06'), ('CREDITO','04'), ('CREDITO','Totales'), ('','26')])
def test_tii_no_aplica_no_inventa_cero(tipo, tx):
    assert calcular_tii(tipo, tx, None, 'X') is None


@pytest.mark.parametrize('tipo', ['CAET','CANT'])
def test_original_5160_no_contiene_tii(tipo):
    _, b = original(tipo)
    _, cantidad, tx, total, _ = FUENTES[tipo]
    filas = b.decode('ascii').splitlines()
    assert len(filas) == cantidad and all(len(l) == 280 for l in filas)
    assert all(l[:2] == tx and l[58:64] == '404280' and l[197:199] == '00' for l in filas)
    assert sum(int(l[122:131]) for l in filas) == sum(int(l[140:149]) for l in filas) == total
    assert all(calcular_tii('CREDITO', l[:2], l[122:131], l[140:149]) is None for l in filas)
