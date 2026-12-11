"""Controles unitarios, muestras originales y aceptacion PostgreSQL opt-in."""
import csv
import hashlib
import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from app.services.fase2.trazabilidad_host_f2 import validar_fuente, leer_trazabilidad
from app.services.normalizacion_host import normalizar_host

FECHA = '2026-11-30'
MUESTRAS = {
    'HA22': (4577, '2b8acd1da4a76ebafd7309bbae858d6eb30adf9729d614b021b257e1326b9ad7', 12),
    'HA26': (4578, '304db94ce7b9435cd00a826ff88018c7726f4f0ca0b30406dc8b84e3f37d8b35', 1),
    'HA32': (4579, 'b5d5d9ae8ad27cea579f21c0788bf29310c4ef43bdf25c5917bcd9e6e0a2ceaa', 2257),
}


def meta(fuente, cantidad, archivo=1, sha='a'*64):
    return dict(id_archivo=archivo, tipo_archivo=fuente, fecha_contable=FECHA,
                estado_archivo='PROCESADO', estado_insumo='PROCESADO',
                vigentes=1, vigente_del_archivo=1, total_registros=cantidad,
                correlation_id='test', checksum_sha256=sha)


def detalle_tipado(fuente, registro, archivo):
    # Fixture de contrato, no simulacion de una prueba de base de datos.
    d = {k.lower(): v for k, v in registro.items() if k != 'numero_linea'}
    d.update(id_archivo=archivo, linea_origen=registro['numero_linea'],
             fecha_contable=FECHA, correlation_id='test', campos_origen=registro.copy())
    for c in ('debe', 'haber', 'saldo_inicial'):
        if c in d:
            d[c] = Decimal(d[c])
    return d


def construir(fuente, registros, archivo=1, sha='a'*64):
    m = meta(fuente, len(registros), archivo, sha)
    n = normalizar_host(fuente, registros, date.fromisoformat(FECHA), archivo, 'test')
    d = [detalle_tipado(fuente, r, archivo) for r in registros]
    return m, n, d


def registro(fuente='HA22', linea=2, clacon='PCR', debe='100.01', haber='0.00'):
    r = dict(numero_linea=linea, TX_ORIGEN=fuente, NUCTA='123', CEDESTIN='17.', DEBE=debe, HABER=haber)
    if fuente == 'HA32':
        r.update(FECONT=FECHA, SALDO_INICIAL='-3.25')
    else:
        r.update(FECON=FECHA, NUMAS='39.', NUMAP=f'{linea}.', CLACON=clacon, DESCON='INTERFAZ', NUMDO='001')
    return r


def test_separa_clases_sin_multiplicar_por_importe():
    m,n,d = construir('HA22',[registro(),registro(linea=3,clacon='CCN'),registro(linea=4)])
    r = validar_fuente('HA22',m,n,d)
    assert r['filas_coincidentes']==3
    assert {g['clacon']:Decimal(g['debe']) for g in r['grupos']}=={'CCN':Decimal('100.01'),'PCR':Decimal('200.02')}
    assert r['certificado'] is False


@pytest.mark.parametrize('cambio,estado',[
    ('duplicado_normal','CLAVE_ARCHIVO_LINEA_INVALIDA_O_DUPLICADA'),
    ('duplicado_detalle','CLAVE_ARCHIVO_LINEA_INVALIDA_O_DUPLICADA'),
    ('sin_detalle','COBERTURA_DETALLE_INCOMPLETA'),
    ('linea_distinta','COBERTURA_DETALLE_INCOMPLETA'),
    ('archivo_distinto','CLAVE_ARCHIVO_LINEA_INVALIDA_O_DUPLICADA'),
    ('fecha_distinta','DETALLE_NO_COINCIDE'),
    ('correlacion_distinta','DETALLE_NO_COINCIDE'),
    ('clase_distinta','DETALLE_NO_COINCIDE'),
    ('clase_nula','DETALLE_NO_COINCIDE'),
    ('apunte_nulo','DETALLE_NO_COINCIDE'),
    ('importe_distinto','DETALLE_NO_COINCIDE'),
    ('importe_nulo','DETALLE_NO_COINCIDE'),
    ('importe_float','DETALLE_NO_COINCIDE'),
    ('importe_nan','DETALLE_NO_COINCIDE'),
    ('centro_distinto','DETALLE_NO_COINCIDE'),
    ('cuenta_distinta','DETALLE_NO_COINCIDE'),
    ('no_vigente','FUENTE_NO_VALIDADA'),
    ('huella_invalida','HUELLA_NO_VALIDADA'),
])
def test_bloqueos(cambio,estado):
    m,n,d=construir('HA22',[registro()])
    if cambio=='duplicado_normal': n.append(n[0].copy())
    elif cambio=='duplicado_detalle': d.append(d[0].copy())
    elif cambio=='sin_detalle': d.clear()
    elif cambio=='linea_distinta': d[0]['linea_origen']=3
    elif cambio=='archivo_distinto': d[0]['id_archivo']=2
    elif cambio=='fecha_distinta': d[0]['fecon']='2026-11-29'
    elif cambio=='correlacion_distinta': d[0]['correlation_id']='otro'
    elif cambio=='clase_distinta': d[0]['clacon']='CCN'
    elif cambio=='clase_nula': d[0]['clacon']=None
    elif cambio=='apunte_nulo': d[0]['numap']=None
    elif cambio=='importe_distinto': d[0]['debe']=Decimal('100.02')
    elif cambio=='importe_nulo': n[0]['valor_debe']=None
    elif cambio=='importe_float': n[0]['valor_debe']=100.01
    elif cambio=='importe_nan': n[0]['valor_debe']=Decimal('NaN')
    elif cambio=='centro_distinto': d[0]['cedestin']='730'
    elif cambio=='cuenta_distinta': d[0]['nucta']='124'
    elif cambio=='no_vigente': m['vigente_del_archivo']=0
    elif cambio=='huella_invalida': m['checksum_sha256']='x'
    r=validar_fuente('HA22',m,n,d)
    assert r['estado']==estado and r['grupos']==[] and r['certificado'] is False


def test_saldo_ha32_no_es_neto_y_no_se_suma_sin_regla():
    m,n,d=construir('HA32',[registro('HA32',debe='0',haber='0')])
    g=validar_fuente('HA32',m,n,d)['grupos'][0]
    assert g['saldo_inicial']=='-3.25' and g['debe']==g['haber']=='0'
    n[0]['valor_saldo']=Decimal('0')
    assert validar_fuente('HA32',m,n,d)['estado']=='DETALLE_NO_COINCIDE'
    m,n,d=construir('HA32',[registro('HA32'),registro('HA32',linea=3)])
    g=validar_fuente('HA32',m,n,d)['grupos'][0]
    assert g['saldo_inicial'] is None and g['estado_saldo']=='MULTIPLES_SALDOS_NO_AGREGADOS'


def test_sintetico_no_publica_importes_de_grupo():
    r=registro();r['DESCON']='PRUEBA SINTETICA'
    m,n,d=construir('HA22',[r])
    g=validar_fuente('HA22',m,n,d)['grupos'][0]
    assert g['estado']=='BLOQUEADO_SINTETICO' and g['debe'] is None and g['haber'] is None


def leer_original(ruta, fuente):
    archivo, sha, cantidad=MUESTRAS[fuente]
    assert hashlib.sha256(ruta.read_bytes()).hexdigest()==sha, 'Muestra original distinta'
    with ruta.open(encoding='utf-8-sig',newline='') as f:
        registros=[dict(numero_linea=i,**{k:v.strip() for k,v in r.items()})
                   for i,r in enumerate(csv.DictReader(f,delimiter='|'),2)]
    assert len(registros)==cantidad
    return registros


def comparar_original(fuente, registros, resultado):
    assert resultado['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA', resultado
    assert resultado['checksum_sha256'].lower()==MUESTRAS[fuente][1]
    filas={f['linea_origen']:f for f in resultado['filas']}
    assert len(filas)==len(registros)==resultado['filas_coincidentes']
    for r in registros:
        f=filas[r['numero_linea']]
        assert f['cuenta']==r['NUCTA'] and f['centro']=='0017'
        assert Decimal(f['debe'])==Decimal(r['DEBE']) and Decimal(f['haber'])==Decimal(r['HABER'])
        if fuente=='HA32':
            assert Decimal(f['saldo_inicial'])==Decimal(r['SALDO_INICIAL'])
        else:
            assert all(f[k]==r[k.upper()] for k in ('clacon','numas','numap'))
    assert resultado['certificado'] is False
    if fuente == 'HA22':
        grupos = [g for g in resultado['grupos'] if g['cuenta']=='299095302']
        assert {g['clacon'] for g in grupos} == {'ACR','CCN','PCR'}
        pcr = next(g for g in grupos if g['clacon']=='PCR')
        assert Decimal(pcr['debe'])==Decimal('926222038')
        assert Decimal(pcr['haber'])==0
    elif fuente == 'HA26':
        assert len(resultado['grupos'])==1
        assert resultado['grupos'][0]['fuente']=='HA26'
    else:
        assert sum(Decimal(f['saldo_inicial'])!=0 for f in filas.values())==226
        assert sum((Decimal(f['saldo_inicial']) for f in filas.values()),Decimal(0))==0


@pytest.mark.parametrize('fuente',list(MUESTRAS))
def test_original_normalizador_y_contrato(fuente):
    carpeta=os.environ.get('CONCILIA_HOST_MUESTRAS_DIR')
    if not carpeta:
        pytest.skip('Configurar CONCILIA_HOST_MUESTRAS_DIR para muestras originales')
    archivo,sha,_=MUESTRAS[fuente]
    registros=leer_original(Path(carpeta)/f'DESCAR{fuente}_F261130.TXT',fuente)
    m,n,d=construir(fuente,registros,archivo,sha)
    comparar_original(fuente,registros,validar_fuente(fuente,m,n,d,incluir_filas=True))


def test_qa_jornada_5160_originales_y_persistencia():
    if os.environ.get('CONCILIA_HOST_QA')!='1':
        pytest.skip('Activar explicitamente CONCILIA_HOST_QA=1 para prueba real QA')
    assert os.environ.get('DB_NAME')=='concilia_test'
    from psycopg.rows import dict_row
    from app.repositories.database import connection
    ids={f:x[0] for f,x in MUESTRAS.items()}
    with connection() as conn:
        assert conn.info.dbname=='concilia_test'
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s',(5160,))
            assert str(cur.fetchone()['fecha_contable'])==FECHA
            r=leer_trazabilidad(cur,5160,FECHA,ids,incluir_filas=True)
            for fuente,archivo in ids.items():
                cur.execute('SELECT ruta_archivo FROM public.con_archivo_carga WHERE id_archivo=%s',(archivo,))
                ruta=Path(cur.fetchone()['ruta_archivo'])
                carpeta=os.environ.get('CONCILIA_HOST_MUESTRAS_DIR')
                if carpeta: ruta=Path(carpeta)/f'DESCAR{fuente}_F261130.TXT'
                assert ruta.is_file(), 'Archivo original no disponible; configurar CONCILIA_HOST_MUESTRAS_DIR'
                comparar_original(fuente,leer_original(ruta,fuente),r[fuente])
    # Verifica la propagacion por los servicios reales, no por un doble de prueba.
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    from app.services.fase2.reporte_credibanco_productivo import construir
    cierre=ejecutar(5160)
    reporte=construir(cierre)
    assert reporte['host_trazabilidad_f1']==cierre['host_trazabilidad_f1']
    for fuente,(_,sha,cantidad) in MUESTRAS.items():
        e=reporte['host_trazabilidad_f1'][fuente]
        assert e['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA'
        assert e['filas_coincidentes']==cantidad and e['checksum_sha256'].lower()==sha
    assert cierre['certificado'] is reporte['certificado'] is False
    assert all(f['total_host_homologado'] is None and f['diferencia_homologada'] is None for f in reporte['filas'])
