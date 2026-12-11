"""L6: identity of source, not historical Excel row position."""
import hashlib
import os
import re
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from app.services.fase2.cierre_credibanco_v67 import validar_evidencia_l6, control_l8_jornada

# Reference values from existing test_f2_cierre_credibanco_v67.py.
from test_f2_cierre_credibanco_v67 import _filas_evidencia_l6

FECHA = '2026-11-09'
ARCHIVO = 4572
SHA = 'f53223efba4821def4f50f6983a9a30db76596a45af201d4b336e21a862ceb7d'


def validar(filas):
    return validar_evidencia_l6(filas, ARCHIVO, FECHA)


@pytest.mark.parametrize('lineas', [(9, 18), (10, 19), (24, 31), (1, 2)])
def test_l6_posicion_variable(lineas):
    f = _filas_evidencia_l6()
    for fila, linea in zip(f, lineas):
        fila['linea_origen'] = linea
    r = validar(f)
    assert r['estado'] == 'EVIDENCIA_L6_COINCIDENTE_PENDIENTE_APROBACION'
    assert Decimal(r['valor']) == Decimal('2963074106')
    assert r['fuente_control']['linea_origen'] == lineas[0]
    assert r['fuente_respaldo']['linea_origen'] == lineas[1]
    assert r['certificado'] is False


def test_l6_linea_historica_no_selecciona_otro_concepto():
    f = _filas_evidencia_l6()
    anterior = dict(f[1], concepto='PLATINUM BBVA', valor_depositos_electronicos='0')
    f[1]['linea_origen'] = 19
    r = validar(f + [anterior])
    assert r['fuente_respaldo']['linea_origen'] == 19
    assert Decimal(r['valor']) == Decimal('2963074106')


def test_l6_ignora_clasica_a_cargo():
    f = _filas_evidencia_l6()
    cargo = dict(f[1], linea_origen=41, lado='A_CARGO', motivo_codigo='CONCEPTO_CANJE_RECIBIDO', valor_depositos_electronicos=None)
    assert validar(f + [cargo])['estado'] == 'EVIDENCIA_L6_COINCIDENTE_PENDIENTE_APROBACION'


@pytest.mark.parametrize('idx', [0, 1])
def test_l6_duplicado_semantico_en_linea_distinta_bloquea(idx):
    f = _filas_evidencia_l6()
    r = validar(f + [dict(f[idx], linea_origen=100)])
    assert r['estado'] == 'FUENTE_L6_DUPLICADA' and r['valor'] is None


@pytest.mark.parametrize('valor', [None, '', 'NaN', 'Infinity', 'abc', 1.0, True])
def test_l6_importe_invalido_bloquea(valor):
    f = _filas_evidencia_l6()
    f[1]['valor_depositos_electronicos'] = valor
    r = validar(f)
    assert r['estado'] == 'FUENTE_L6_INCONSISTENTE' and r['valor'] is None


@pytest.mark.parametrize('linea', [0, -1, None, '18', True])
def test_l6_linea_invalida_bloquea(linea):
    f = _filas_evidencia_l6()
    f[1]['linea_origen'] = linea
    assert validar(f)['valor'] is None


def test_l6_nombres_distintos_bloquea():
    f = _filas_evidencia_l6()
    f[1]['nombre_archivo'] = 'otra.xlsx'
    assert validar(f)['valor'] is None


def test_l6_no_habilita_l8_sin_aprobacion():
    f = _filas_evidencia_l6()
    f[1]['linea_origen'] = 19
    r = validar(f)
    l8 = control_l8_jornada({'valor':'10'}, {'valor':'20'}, r, None, FECHA)
    assert l8['l8'] is None and l8['certificado'] is False


def test_qa_carta_4572_l6():
    """Explicit QA: no synthetic substitute or skip when the gate is enabled."""
    if os.getenv('CONCILIA_CARTA_L6_QA') != '1':
        pytest.skip('Activar CONCILIA_CARTA_L6_QA=1 para la referencia historica')
    from app.repositories.database import connection
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    from psycopg.rows import dict_row
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute('SELECT current_database() AS db')
        assert cur.fetchone()['db'] == 'concilia_test'
        cur.execute('''SELECT i.id_jornada, a.ruta_archivo, a.nombre_archivo, a.checksum_sha256
            FROM public.con_insumo_esperado i
            JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo
            JOIN public.con_jornada j ON j.id_jornada=i.id_jornada
            JOIN public.con_insumo_archivo_version v ON v.id_insumo_esperado=i.id_insumo_esperado AND v.id_archivo=a.id_archivo
            WHERE a.id_archivo=%s AND i.tipo_insumo='CARTA_COMPENSACION'
            AND i.estado='PROCESADO' AND a.estado='PROCESADO' AND v.estado_version='VIGENTE'
            AND a.fecha_contable=j.fecha_contable AND j.fecha_contable=%s''', (ARCHIVO, FECHA))
        fs=cur.fetchall()
        assert len(fs)==1, 'Carta 4572 no acreditada como vigente en QA'
        fuente=fs[0]
        assert str(fuente['checksum_sha256']).strip().lower()==SHA
        p=Path(fuente['ruta_archivo'])
        assert p.is_file(), 'Archivo fisico de Carta no disponible'
        contenido_original=p.read_bytes()
        assert hashlib.sha256(contenido_original).hexdigest()==SHA
    c=ejecutar(fuente['id_jornada'])
    assert c['certificado'] is False and c['fecha_contable']==FECHA
    r=c['control_canje_carta']['L6_evidencia']
    assert r['estado']=='EVIDENCIA_L6_COINCIDENTE_PENDIENTE_APROBACION', r
    assert Decimal(r['valor'])==Decimal('2963074106')
    assert r['fuente_control']['id_archivo']==r['fuente_respaldo']['id_archivo']==ARCHIVO
    assert r['fuente_control']['checksum_sha256']==r['fuente_respaldo']['checksum_sha256']==SHA
    assert r['certificado'] is False
    # Independently check the source lines, not the parser output or Excel cache.
    from openpyxl import load_workbook
    def numero(token):
        t=token.strip()
        neg=t.startswith('-') or t.endswith('-')
        n=Decimal(t.strip('-').replace('.','').replace(',','.'))
        return -n if neg else n
    patron=r'-?(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?-?'
    w=load_workbook(BytesIO(contenido_original), read_only=True, data_only=False, keep_links=False)
    try:
        for clave, hoja in [('fuente_control','CAI228A'),('fuente_respaldo','carta compensacion 224A')]:
            ev=r[clave]
            ws=w[hoja]; ws.reset_dimensions()
            linea=next(ws.iter_rows(min_row=ev['linea_origen'],max_row=ev['linea_origen'],min_col=1,max_col=1,values_only=True))[0]
            assert isinstance(linea,str), 'Linea original no textual'
            norm=' '.join(linea.split())
            assert norm.startswith(ev['concepto']), 'Concepto original distinto'
            assert not norm.startswith('='), 'Formula no es texto original'
            valores=re.findall(patron,linea)
            if clave=='fuente_respaldo':
                assert len(valores)==7, 'Layout de respaldo distinto al documentado'
                importe=numero(valores[5])
            else:
                assert len(valores)==1, 'Layout de control distinto al documentado'
                importe=numero(valores[0])
            assert importe==Decimal(ev['valor'])
    finally:
        w.close()
    assert hashlib.sha256(p.read_bytes()).hexdigest()==SHA
    print('JORNADA:' ,fuente['id_jornada'],'L6:',r['valor'],'LINEAS:',r['fuente_control']['linea_origen'],r['fuente_respaldo']['linea_origen'])
