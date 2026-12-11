"""Aceptacion del parser real y paridad de detalle vigente, sin reingestar."""
from decimal import Decimal
import hashlib
import os
from pathlib import Path
import pytest
from app.parsers.depo import DEPOParser
from test_depo_reglas_f1 import original, NOMBRE, SHA_DEPO


def escribir(tmp_path, lineas):
    p=tmp_path/NOMBRE
    p.write_text('\n'.join(lineas)+'\n',encoding='ascii')
    return p


def editar(l, inicio, valor):
    return l[:inicio-1]+valor+l[inicio-1+len(valor):]


def test_parser_original_y_control_historico(tmp_path):
    b=original();p=tmp_path/NOMBRE;p.write_bytes(b)
    r=DEPOParser().parse(p)
    assert not r.errors and len(r.records)==178
    assert {c['codigo']:c['obtenido'] for c in r.controls}=={
        'TOTAL_REGISTROS':178,'DESCARTADOS_FILTRO_PERSISTENCIA':0}
    for i,(l,x) in enumerate(zip(b.decode('ascii').splitlines(),r.records),1):
        assert x['numero_linea']==i
        assert x['TIPO_MOVIMIENTO']==l[:2]
        assert x['COD_OFICINA']==l[51:55]
        assert x['INDICADOR_CASH_BACK']==l[264:267]
        assert x['VALOR_TOTAL']==l[122:131]
        assert x['VALOR_INTERCAMBIO_2']==l[245:254]
        assert x['TASA_DE_INTERCAMBIO']==int(l[122:131])-int(l[245:254])
        assert x.get('AMEX_NACIONAL') is None


def test_parser_muestra_mixta_no_descarta_errores(tmp_path):
    l=original().decode('ascii').splitlines()[0]
    # Control 05, valido de 280, invalido, valido de 282, truncado.
    p=escribir(tmp_path,[editar(l,1,'05'),l[:280],editar(l,246,'X'*9),l,l[:200]])
    r=DEPOParser().parse(p)
    assert [x['numero_linea'] for x in r.records]==[2,4]
    assert len(r.errors)==2
    assert {c['codigo']:c['obtenido'] for c in r.controls}=={
        'TOTAL_REGISTROS':2,'DESCARTADOS_FILTRO_PERSISTENCIA':1}


def test_recepcion_rechaza_archivo_mixto(tmp_path):
    # Usa el validador REAL que invoca archivos.py; no mock de parser o DB.
    from app.services.validacion_archivos import validar_archivo, ArchivoRechazado
    l=original().decode('ascii').splitlines()[0]
    p=escribir(tmp_path,[l])
    valido=validar_archivo(tipo='DEPO',nombre_original=NOMBRE,ruta_guardada=p)
    assert len(valido.records)==1 and not valido.errors
    p=escribir(tmp_path,[l,editar(l,246,' '*9)])
    with pytest.raises(ArchivoRechazado):
        validar_archivo(tipo='DEPO',nombre_original=NOMBRE,ruta_guardada=p)


def test_qa_5160_parser_detalle_vigente(tmp_path):
    if os.getenv('CONCILIA_DEPO_F1_QA')!='1':
        pytest.skip('Activar CONCILIA_DEPO_F1_QA=1')
    assert os.getenv('DB_NAME')=='concilia_test'
    from app.repositories.database import connection
    b=original();p=tmp_path/NOMBRE;p.write_bytes(b)
    r=DEPOParser().parse(p)
    assert not r.errors and len(r.records)==178
    esperado=[(x['numero_linea'],x['TIPO_MOVIMIENTO'],x['COD_OFICINA'],
        x['INDICADOR_CASH_BACK'],Decimal(x['VALOR_TOTAL']),Decimal(x['VALOR_INTERCAMBIO_2']),
        Decimal(x['TASA_DE_INTERCAMBIO'])) for x in r.records]
    with connection() as conn:
        assert conn.info.dbname=='concilia_test'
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
                WHERE j.id_jornada=5160 AND i.tipo_insumo='DEPO' ''')
            f,=cur.fetchall()
            assert f[0]==4583 and str(f[1]).strip().lower()==SHA_DEPO
            assert str(f[3])==str(f[4])=='2026-11-30' and f[5]==f[6]=='PROCESADO'
            assert f[7:]==(178,1,1)
            assert hashlib.sha256(Path(f[2]).read_bytes()).hexdigest()==SHA_DEPO
            cur.execute('''SELECT linea_origen,tipo_movimiento,cod_oficina,indicador_cash_back,
                valor_total,valor_intercambio_2,tasa_de_intercambio,fecha_contable,
                CASE WHEN no_tarjeta::text ~ '^[0-9]{19}$'
                     THEN SUBSTRING(no_tarjeta::text FROM 4 FOR 2)='03' ELSE NULL END,
                amex_nacional
                FROM public.con_depo_detalle WHERE id_archivo=4583 ORDER BY linea_origen''')
            filas=cur.fetchall()
            assert len(filas)==178 and all(str(x[7])=='2026-11-30' for x in filas)
            assert all(x[8] is False and x[9] in (None,'') for x in filas)
            real=[(x[0],str(x[1]).strip(),str(x[2]).strip(),str(x[3]).strip(),
                Decimal(str(x[4])),Decimal(str(x[5])),Decimal(str(x[6]))) for x in filas]
            assert real==esperado
            cur.execute('SELECT codigo,valor_obtenido FROM public.con_detalle_control WHERE id_archivo=4583')
            controles=dict(cur.fetchall())
            assert controles['TOTAL_REGISTROS']=='178'
            assert controles['DESCARTADOS_FILTRO_PERSISTENCIA']=='0'
    print('DEPO F1: 178/178 registros; AS4 y controles coinciden; solo lectura; certificado=False')
