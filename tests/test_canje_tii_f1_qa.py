"""Integracion con parsers y recepcion reales; aceptacion QA solo lectura."""
from decimal import Decimal
import hashlib
import importlib
import os
from pathlib import Path
import pytest
from test_canje_tii_f1 import FUENTES, original


def parser(tipo):
    m = importlib.import_module('app.parsers.' + tipo.lower())
    return m, getattr(m, tipo + 'Parser')()


def editar(linea, inicio, valor):
    return linea[:inicio-1] + valor + linea[inicio-1+len(valor):]


def caso_tx26(linea, total='000000100', interc='000000090'):
    return editar(editar(editar(linea, 1, '26'), 123, total), 141, interc)


def escribir(tmp_path, nombre, filas):
    p = tmp_path / nombre
    p.write_text('\n'.join(filas) + '\n', encoding='ascii')
    return p


@pytest.mark.parametrize('tipo', ['CAET','CANT'])
def test_parser_tii_mixto(tipo, tmp_path, monkeypatch):
    # Fixture unitaria del catalogo, no sustitucion del parser ni aceptacion real.
    m, p = parser(tipo)
    monkeypatch.setattr(m, '_cargar_bines', lambda: {404280:'CREDITO'})
    nombre, b = original(tipo)
    l = b.decode('ascii').splitlines()[0]
    filas = [caso_tx26(l), caso_tx26(l, '000000090','000000100'),
             caso_tx26(l, '000000100','000000100'),
             caso_tx26(l, ' '*9), caso_tx26(l, 'X'*9),
             caso_tx26(l, interc=' '*9), caso_tx26(l, interc='X'*9),
             caso_tx26(l, interc='000_00090'), l]
    r = p.parse(escribir(tmp_path, nombre, filas))
    assert [x['numero_linea'] for x in r.records] == [1,2,3,9]
    assert len(r.errors) == 5
    campo = 'TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS'
    assert [x[campo] for x in r.records] == [10,-10,0,None]
    assert [x['CUENTAS_COMISIONES'] for x in r.records] == [
        '017-TII RECIBIDA EMISOR VISA OP REVER VENTAS',
        '017-TII RECIBIDA EMISOR VISA OP REVER VENTAS','','']
    assert {c['codigo']:c['obtenido'] for c in r.controls} == {'TOTAL_REGISTROS':4}


@pytest.mark.parametrize('tipo', ['CAET','CANT'])
def test_qa_recepcion_canje_rechaza_tii_invalida(tipo, tmp_path):
    if os.getenv('CONCILIA_CANJE_TII_F1_QA') != '1':
        pytest.skip('Activar CONCILIA_CANJE_TII_F1_QA=1')
    assert os.getenv('DB_NAME') == 'concilia_test'
    from app.services.validacion_archivos import validar_archivo, ArchivoRechazado
    from app.repositories.database import connection
    with connection() as conn:
        assert conn.info.dbname == 'concilia_test'
    nombre, b = original(tipo)
    l = b.decode('ascii').splitlines()[0]
    p = escribir(tmp_path, nombre, [caso_tx26(l)])
    r = validar_archivo(tipo=tipo, nombre_original=nombre, ruta_guardada=p)
    assert not r.errors and len(r.records) == 1
    assert r.records[0]['TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS'] == 10
    p = escribir(tmp_path, nombre, [caso_tx26(l), caso_tx26(l, interc=' '*9)])
    with pytest.raises(ArchivoRechazado):
        validar_archivo(tipo=tipo, nombre_original=nombre, ruta_guardada=p)


@pytest.mark.parametrize('tipo', ['CAET','CANT'])
def test_qa_5160_canje_parser_detalle_vigente(tipo, tmp_path):
    if os.getenv('CONCILIA_CANJE_TII_F1_QA') != '1':
        pytest.skip('Activar CONCILIA_CANJE_TII_F1_QA=1')
    assert os.getenv('DB_NAME') == 'concilia_test'
    from app.repositories.database import connection
    nombre, b = original(tipo)
    id_archivo, cantidad, tx, total, sha = FUENTES[tipo]
    p = tmp_path / nombre
    p.write_bytes(b)
    _, instancia = parser(tipo)
    r = instancia.parse(p)
    assert not r.errors and len(r.records) == cantidad
    assert all(x['TIPO'] == 'CREDITO' and x['TX'] == tx for x in r.records)
    assert sum(Decimal(x['VL_TOTAL']) for x in r.records) == total
    assert sum(Decimal(x['VL_INTERC']) for x in r.records) == total
    esperado = [(x['numero_linea'], x['TX'], x['TIPO'], x['COD_ERROR'],
                 Decimal(x['VL_TOTAL']), Decimal(x['VL_INTERC']), x['CUENTA'],
                 x['CUENTAS_COMISIONES'] or None,
                 x['TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS']) for x in r.records]
    with connection() as conn:
        assert conn.info.dbname == 'concilia_test'
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('''SELECT a.id_archivo,a.checksum_sha256,a.ruta_archivo,
                a.fecha_contable,j.fecha_contable,a.estado,i.estado,a.total_registros,
                (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                 WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'),
                (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                 WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.id_archivo=a.id_archivo
                   AND v.estado_version='VIGENTE')
                FROM public.con_jornada j JOIN public.con_insumo_esperado i ON i.id_jornada=j.id_jornada
                JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo
                WHERE j.id_jornada=5160 AND i.tipo_insumo=%s''', (tipo,))
            f, = cur.fetchall()
            assert f[0] == id_archivo and str(f[1]).strip().lower() == sha
            assert str(f[3]) == str(f[4]) == '2026-11-30' and f[5] == f[6] == 'PROCESADO'
            assert f[7:] == (cantidad,1,1)
            assert hashlib.sha256(Path(f[2]).read_bytes()).hexdigest() == sha
            cur.execute('''SELECT linea_origen,tx,tipo,cod_error,vl_total,vl_interc,cuenta,
                cuentas_comisiones,tii_recibida_emisor_visa_op_rever_ventas,fecha_contable,tipo_archivo
                FROM public.con_canje_detalle WHERE id_archivo=%s ORDER BY linea_origen''', (id_archivo,))
            filas = cur.fetchall()
            assert len(filas) == cantidad
            assert all(str(x[9]) == '2026-11-30' and x[10] == tipo for x in filas)
            assert [tuple(x[:9]) for x in filas] == esperado
    print(tipo, 'paridad original/parser/PG:', cantidad, 'registros; sin TII; certificado=False')
