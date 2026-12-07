"""TII INC021 F89: unit tests of real services and optional real QA acceptance."""
from collections import Counter
from decimal import Decimal
import hashlib
import json
import os
import zipfile
import pytest

from app.services.fase2 import cierre_credibanco_v67 as cierre
from app.services.fase2 import reporte_credibanco_productivo as reporte
from app.services.fase2.totales_credibanco_inc46_fix import proyectar_medida_actual

TII = '017-TII RECIBIDA EMISOR VISA OP REVER VENTAS'

def regla(celda):
    return next(r for r in reporte._cargar_catalogo()['reglas'] if r['fila'] == int(celda[1:]))

def grupo(**kw):
    return dict({'id_archivo': 1, 'tipo_archivo': 'CAET', 'cuenta': '017-CANJE RECIBIDO TARJETA CREDITO REVERSION VENTAS 26 VLR. TOTAL',
        'cuentas_comisiones': TII, 'cantidad': 1, 'tx': '26', 'cod_error': '00',
        'total_valor': Decimal('100.25'), 'total_intercambio': Decimal('90.10'),
        'total_tii': Decimal('10.15'), 'nulos_tii': 0, 'inconsistencias_tii': 0,
        'total_comision': None, 'nulos_comision': 1, 'nulos_total': 0, 'nulos_interc': 0}, **kw)

def agregados(*filas):
    return cierre.construir_totales_diagnosticos_canje(filas, por_comision=True)

def proyectar(filas, cobertura=True):
    return proyectar_medida_actual(regla('F89'), [], filas, cobertura=cobertura)

def test_tii_diferencia_exacta_no_comision():
    a = agregados(grupo())[0]
    assert a['total_tii'] == '10.15' and a['total_comision'] is None
    assert a['inconsistencias_tii'] == 0
    p = proyectar([a])
    assert p['valor_base'] == p['valor_proyectado'] == '10.15'
    assert p['columna_totales'] == 'I' and p['certificado'] is False

def test_tii_suma_con_signo_y_archivos_separados():
    a = agregados(grupo(), grupo(id_archivo=2, tipo_archivo='CANT', total_valor=Decimal('8.00'), total_intercambio=Decimal('9.25'), total_tii=Decimal('-1.25')))[0]
    assert a['total_tii'] == '8.90' and a['archivos'] == [1, 2]
    assert a['B'] == 2

def test_tii_cero_por_cancelacion_valida():
    a = agregados(grupo(), grupo(id_archivo=2, total_valor=Decimal('90.10'), total_intercambio=Decimal('100.25'), total_tii=Decimal('-10.15')))[0]
    assert Decimal(a['total_tii']) == 0
    assert Decimal(proyectar([a])['valor_proyectado']) == 0

@pytest.mark.parametrize('kw', [
    {'tx': '02'}, {'cod_error': 'S'}, {'total_tii': None}, {'nulos_tii': 1},
    {'inconsistencias_tii': 1}, {'total_valor': None}, {'total_intercambio': None},
    {'nulos_total': 1}, {'nulos_interc': 1}, {'total_tii': Decimal('10.14')},
])
def test_tii_bloquea_grupo_invalido_aun_con_otro_valido(kw):
    a = agregados(grupo(), grupo(id_archivo=2, **kw))[0]
    assert a['total_tii'] is None
    assert proyectar([a])['valor_proyectado'] is None

def test_tii_no_infiere_control_legacy():
    g = grupo(); del g['inconsistencias_tii']
    assert agregados(g)[0]['total_tii'] is None
    g = grupo(); del g['nulos_tii']
    assert agregados(g)[0]['total_tii'] is None

def test_tii_no_confunde_con_otra_comision():
    a = agregados(grupo(cuentas_comisiones=sorted(cierre.COMISIONES_L3)[0], tx='02', total_comision=Decimal('7450'), nulos_comision=0))[0]
    assert a['total_comision'] == '7450' and 'total_tii' not in a
    assert proyectar([a])['valor_proyectado'] is None

def test_tii_cobertura_incompleta():
    p = proyectar(agregados(grupo()), cobertura=False)
    assert p['valor_base'] == '10.15' and p['valor_proyectado'] is None
    assert p['estado'] == 'PENDIENTE_COBERTURA_CAET_CANT'

def test_tii_propagacion_reporte_no_certifica():
    r = reporte.construir({'id_jornada': 1, 'fecha_contable': '2026-11-30', 'certificado': False,
        'insumos': [{'insumo': t, 'estado': 'PROCESADO_FECHA_VALIDADA'} for t in ('CAET', 'CANT')],
        'control_cobertura_canje': {'completa': True},
        'totales_diagnosticos_comisiones': agregados(grupo())}, {'reglas': [regla('F89')]})
    f = next(x for x in r['filas'] if x['fila_plantilla'] == 89)
    assert f['valor_origen'] == '10.15' and f['cantidad_operaciones'] is None
    assert f['total_host_homologado'] is None and f['diferencia_homologada'] is None
    assert f['certificable'] is False and r['certificado'] is False


def test_5160_archivos_planos_referencia():
    ruta = os.getenv('CONCILIA_CREDIBANCO_5160_ZIP')
    if not ruta:
        pytest.skip('Configurar CONCILIA_CREDIBANCO_5160_ZIP para originales de QA')
    from pathlib import Path
    assert hashlib.sha256(Path(ruta).read_bytes()).hexdigest() == '057f189cb096f87fd05a35a1ae858da05429586e08e7c2c86b7037ad554837cd'
    with zipfile.ZipFile(ruta) as z:
        m = json.loads(z.read('manifest.json'))
        assert m['jornada'] == 5160 and m['fecha_contable'] == '2026-11-30'
        datos = {}
        for f in m['fuentes']:
            b = z.read(f['ruta_zip']); assert hashlib.sha256(b).hexdigest() == f['sha256']
            datos[f['tipo_insumo']] = b
        for t, n, tx, valor in [('CAET',244,'06',12152248395),('CANT',19,'04',926222038)]:
            filas = datos[t].decode('ascii').splitlines()
            assert len(filas) == n and all(len(l) == 280 for l in filas)
            assert all(l[:2] == tx and l[58:64] == '404280' and l[197:199] == '00' for l in filas)
            assert sum(int(l[122:131]) for l in filas) == sum(int(l[140:149]) for l in filas) == valor
        filas = datos['DEPO'].decode('ascii').splitlines()
        assert len(filas) == 178 and all(len(l) == 282 and l[:2] == '06' for l in filas)
        assert Counter(l[51:55] for l in filas) == {'0017':153,'0090':25}
        assert sum(int(l[122:131]) - int(l[245:254]) for l in filas) == 96483734


def test_qa_5160_sin_tii_no_inventa_importe():
    if os.getenv('CONCILIA_TII_QA') != '1':
        pytest.skip('Activar CONCILIA_TII_QA=1 para consulta real QA')
    from app.repositories.database import connection
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute('SELECT current_database()')
        assert cur.fetchone()[0] == 'concilia_test'
        cur.execute('SELECT COUNT(*) FROM public.con_canje_detalle WHERE id_archivo IN (4580,4582) AND tx=%s', ('26',))
        assert cur.fetchone()[0] == 0
    c = ejecutar(5160)
    assert c['fecha_contable'] == '2026-11-30' and c['certificado'] is False
    r = reporte.construir(c)
    fs = {f['fila_plantilla']: f for f in r['filas'] if f['fila_plantilla'] is not None}
    assert fs[89]['valor_origen'] is None
    assert Decimal(fs[58]['proyeccion_inc021']['valor_proyectado']) == Decimal('926222038')
    assert Decimal(fs[57]['proyeccion_inc021']['valor_base']) == Decimal('12152248395')
    assert fs[57]['valor_origen'] is None
    assert all(f['total_host_homologado'] is None for f in r['filas'])


def test_qa_tii_con_poblacion_real_si_disponible():
    if os.getenv('CONCILIA_TII_QA') != '1':
        pytest.skip('Activar CONCILIA_TII_QA=1 para consulta real QA')
    from app.repositories.database import connection
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute('SELECT current_database()')
        assert cur.fetchone()[0] == 'concilia_test'
        # Solo jornadas no futuras con los dos archivos procesados y unicos.
        cur.execute("""
            WITH vigentes AS (
                SELECT i.id_jornada, a.id_archivo, a.tipo_archivo
                FROM public.con_insumo_esperado i
                JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo
                JOIN public.con_jornada j ON j.id_jornada=i.id_jornada
                WHERE i.estado='PROCESADO' AND a.estado='PROCESADO'
                  AND a.fecha_contable=j.fecha_contable AND j.fecha_contable<=CURRENT_DATE
                  AND a.tipo_archivo IN ('CAET','CANT')
            ), pares AS (
                SELECT id_jornada FROM vigentes GROUP BY id_jornada
                HAVING COUNT(*)=2 AND COUNT(DISTINCT tipo_archivo)=2
            )
            SELECT DISTINCT v.id_jornada
            FROM vigentes v JOIN pares p USING(id_jornada)
            JOIN public.con_canje_detalle d ON d.id_archivo=v.id_archivo
            WHERE d.cuentas_comisiones=%s
            ORDER BY v.id_jornada DESC LIMIT 20
        """, (TII,))
        candidatos = [x[0] for x in cur.fetchall()]
        elegido = None
        for j in candidatos:
            cur.execute("""
                SELECT d.id_archivo, d.linea_origen, d.tipo, d.tx, d.cod_error,
                       d.vl_total, d.vl_interc, d.tii_recibida_emisor_visa_op_rever_ventas
                FROM public.con_canje_detalle d
                JOIN public.con_insumo_esperado i ON i.id_archivo=d.id_archivo AND i.tipo_insumo=d.tipo_archivo
                JOIN public.con_jornada j ON j.id_jornada=i.id_jornada
                JOIN public.con_archivo_carga a ON a.id_archivo=d.id_archivo
                WHERE i.id_jornada=%s AND i.estado='PROCESADO' AND a.estado='PROCESADO'
                  AND a.fecha_contable=j.fecha_contable AND d.fecha_contable=j.fecha_contable
                  AND d.tipo_archivo IN ('CAET','CANT') AND d.cuentas_comisiones=%s
                ORDER BY d.id_archivo,d.linea_origen
            """, (j,TII))
            filas = cur.fetchall()
            if filas and all(tipo=='CREDITO' and tx=='26' and err=='00' and
                total is not None and interc is not None and tii is not None and tii!=0 and total-interc==tii
                for _,_,tipo,tx,err,total,interc,tii in filas):
                assert len({(x[0],x[1]) for x in filas}) == len(filas)
                elegido = (j, sum((x[5]-x[6] for x in filas),Decimal(0)), {x[0] for x in filas}, len(filas))
                break
    if elegido is None:
        pytest.skip('Sin poblacion TII valida entre las 20 jornadas candidatas; F89 no aceptado con datos reales')
    j, esperado, archivos, cantidad = elegido
    c = ejecutar(j)
    a = next(x for x in c['totales_diagnosticos_comisiones'] if x['A']==TII)
    assert Decimal(a['total_tii']) == esperado and set(a['archivos']) == archivos and a['B'] == cantidad
    f = next(x for x in reporte.construir(c)['filas'] if x['fila_plantilla']==89)
    assert Decimal(f['proyeccion_inc021']['valor_proyectado']) == esperado
    assert f['certificable'] is False and f['diferencia_homologada'] is None
