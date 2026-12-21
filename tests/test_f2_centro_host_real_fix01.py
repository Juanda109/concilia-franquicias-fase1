from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.services.fase2.centro_host_lectura import normalizar_centro_host
from app.services.fase2 import monetario_cuentas_host as monetario
from app.services.fase2.cobertura_29_cuentas import construir_cobertura_cuentas
from app.services.fase2.filtro_cuentas_conciliacion import seleccionar_movimientos_host, validar_cuenta_correspondencia
from app.services.fase2.cierre_credibanco_v67 import agrupar_host
from app.services.fase2.comparador_redeban_host_inc67 import comparar
from app.services.fase2.motor_monetario_v35 import evaluar_regla
from app.services.fase2.carta_reglas_v5 import evaluar
from app.services.fase2.estado_cuentas_credibanco_v72 import construir_estado_v72


@pytest.mark.parametrize('raw', ['17.', '17', '0017', '0017.', ' 17. '])
def test_alias_explicito(raw):
    assert normalizar_centro_host(raw) == '0017'
    assert validar_cuenta_correspondencia('299095302', raw)


@pytest.mark.parametrize('raw', ['170.', '18.', '17.1', '17..', '17.0', 'x17.', '00170', '', None])
def test_no_amplia_centros(raw):
    assert normalizar_centro_host(raw) == (raw or '')
    assert not validar_cuenta_correspondencia('299095302', raw)


def test_cobertura_y_filtro_sin_alterar_evidencia():
    rows = [{'cuenta': '299095302', 'centro': '17.', 'tx_host': 'HA22'},
            {'cuenta': '299095302', 'centro': '18.', 'tx_host': 'HA22'},
            {'cuenta': '299095302', 'centro': '', 'tx_host': 'HA26'},
            {'cuenta': '999999999', 'centro': '17.', 'tx_host': 'HA32'}]
    original = deepcopy(rows)
    assert seleccionar_movimientos_host(rows) == [rows[0]]
    cobertura = construir_cobertura_cuentas(rows)
    assert len(cobertura) == 29
    cuenta = next(c for c in cobertura if c['cuenta'] == '299095302')
    assert cuenta['estado'] == 'CON_MOVIMIENTOS'
    assert len(cuenta['movimientos']) == 2
    real, inferido = cuenta['movimientos']
    assert real['centro'] == real['centro_origen'] == '17.'
    assert real['centro_funcional'] == '0017' and real['centro_inferido'] is False
    assert inferido['centro_inferido'] is True
    assert rows == original


def test_monetario_jornada_7462(monkeypatch):
    # Importes de la evidencia HOST 30/11/2026, IDs de filas simulados.
    rows = [(1,'299095302','17.','HA22','0.00','194206000.00'),
            (2,'299095302','17.','HA22','0.00','67901430442.00'),
            (3,'299095302','17.','HA22','926222038.00','0.00'),
            (4,'299095408','17.','HA22','176749137.29','0.00'),
            (5,'299095408','17.','HA22','381570.86','0.00'),
            (6,'299095408','17.','HA22','200969.44','0.00'),
            (7,'196095001830','17.','HA26','0.00','11715.00'),
            (8,'299095302','17.','HA32','13078470433.00','13078470433.00'),
            (9,'299095408','17.','HA32','2811275478.56','2811275478.56'),
            (10,'196095001838','17.','HA32','7605183038.00','7605183038.00'),
            (11,'196095001839','17.','HA32','1240980277.00','1243594850.78'),
            (12,'299095302','18.','HA22','999.00','0.00'),
            (13,'299095409','17.','HA32',None,'10.00')]
    cur = MagicMock()
    cur.fetchall.return_value = rows + [rows[0]]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    @contextmanager
    def mock_connection():
        yield conn
    monkeypatch.setattr(monetario, 'connection', mock_connection)
    cuentas = ['299095302','299095408','196095001830','196095001838','196095001839','299095409']
    r = monetario.calcular_monetario_host(7462, cuentas)
    assert r['299095302']['HA22'] == {'cantidad':3,'debe':'926222038.00','haber':'68095636442.00','neto':'-67169414404.00','estado':'CON_MOVIMIENTOS'}
    assert r['299095302']['HA32']['neto'] == '0.00'
    assert r['299095302']['HA32']['cantidad'] == 1
    assert r['299095302']['HA26']['estado'] == 'SIN_MOVIMIENTOS'
    assert r['299095408']['HA22']['neto'] == '177331677.59'
    assert r['196095001830']['HA26']['neto'] == '-11715.00'
    assert r['196095001838']['HA32']['neto'] == '0.00'
    assert r['196095001839']['HA32']['neto'] == '-2614573.78'
    assert r['299095409']['HA32']['estado'] == 'DATO_INCOMPLETO'
    assert r['299095409']['HA32']['neto'] is None
    assert cur.execute.call_args_list[0].args == ('SET TRANSACTION READ ONLY',)
    assert cur.execute.call_args_list[1].args[1] == (7462,)
    cobertura = construir_cobertura_cuentas([])
    for c in cobertura:
        if c['cuenta'] in r:
            c['monetario_host'] = r[c['cuenta']]
    estado = construir_estado_v72(7462, '2026-11-30', cobertura, {'certificado':False}, [])
    c = next(c for c in estado['cuentas'] if c['cuenta'] == '299095302')
    assert c['estado'] == 'PENDIENTE_HOMOLOGACION'
    assert c['movimientos_host_observados'] == 4 and c['certificado'] is False


def test_agrupacion_credibanco_consolida_alias_sin_mezclar_fuentes():
    h = {'id_archivo':6627,'tx_host':'HA22','cuenta':'299095302','centro':'17.',
         'fecha_contable':'2026-11-30','cantidad':1,'incompletos':0,
         'debe':'10.25','haber':'0.00'}
    filas = [h,{**h,'centro':'0017'}, {**h,'tx_host':'HA32','id_archivo':6629}]
    r = agrupar_host(filas,{6627,6629})
    assert len(r) == 2 and all(x['centro']=='0017' for x in r)
    assert r[0]['cantidad']==2 and r[0]['debe']=='20.50'
    assert r[1]['cantidad']==1 and r[1]['debe']=='10.25'
    assert all(x['certificado'] is False for x in r)
    assert h['centro'] == '17.'


def test_redeban_no_homologa_por_normalizar():
    cat = {'299095508':{'regla_consulta':'ANTERIOR_RANGO'}}
    hom = {'299095508':{'franquicia_relacionada':'REDEBAN','estado_homologacion':'PENDIENTE_VALIDACION_MONETARIA'}}
    pmd = [{'cuenta':'299095508','estado':'CALCULO_DIAGNOSTICO','importe':Decimal('10.25'),'fila_excel':7}]
    host = [{'cuenta':'299095508','centro':'17.','fecha_contable':'2026-11-29','debe':'10.25','haber':'0','fuente':'HA22','linea':2}]
    a = comparar(cat,hom,pmd,host,'2026-11-30',{'299095508':{'2026-11-29'}})['cuentas'][0]
    assert a['cantidad_host']==1 and a['estado']=='PENDIENTE_HOMOLOGACION'
    assert a['diferencia'] is None and a['certificado'] is False


def test_motor_monetario_respeta_regla_previamente_aprobada():
    regla = {'id_regla':'TEST','cuenta':'299095302','concepto':'CANJE','campo':'vl_total',
             'fuente_host':'HA22','signo':1,'fecha_contable':'2026-11-30','estado':'APROBADA'}
    canje = [{'cuenta':'CANJE','fecha_contable':'2026-11-30','vl_total':'10.00','id_archivo':6630,'id_canje_detalle':1}]
    host = [{'cuenta':'299095302','tx_host':'HA22','fecha_contable':'2026-11-30','centro':'17.',
             'valor_debe':'10.00','valor_haber':'0.00','id_archivo':6627,'id_host_resultado':1}]
    r = evaluar_regla(regla,canje,host)
    assert r['estado']=='COINCIDE_CALCULO' and r['certificado'] is False
    with pytest.raises(ValueError):
        evaluar_regla({**regla,'estado':'PENDIENTE'},canje,host)


def test_carta_ha26_respeta_centro_real_y_filtros():
    host = [{'nucta':'196095001035','descon':'CREDIBANCO','cedestin':'17.','empresa':'13',
             'debe':Decimal('2'), 'haber':Decimal('3')}]
    r = evaluar([],host)
    assert r[0]['valor']==Decimal('3') and r[1]['valor']==Decimal('2')
    assert r[0]['certificado'] is False
    assert evaluar([], [{**host[0],'cedestin':'170.'}])[0]['valor'] is None


def test_credibanco_estado_fuera_catalogo_preserva_bloqueo():
    c = construir_cobertura_cuentas([])
    r = construir_estado_v72(7462,'2026-11-30',c,{'certificado':False},
            [{'cuenta':'299095301','centro':'17.','tx_host':'HA22'}])
    x = next(x for x in r['cuentas'] if x['cuenta']=='299095301')
    assert x['estado']=='FUERA_CATALOGO_HOST' and x['movimientos_host_observados']==1
    assert x['certificado'] is False
