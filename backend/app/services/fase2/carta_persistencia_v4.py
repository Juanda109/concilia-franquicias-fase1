"""Snapshot QA de evidencia monetaria, no movimientos homologados."""
import json, hashlib
from decimal import Decimal
from pathlib import Path

def preparar(resultado):
    if resultado.get('certificado') is not False: raise ValueError('Certificacion prohibida')
    claves=set()
    for r in resultado['registros']:
        v=r['importe']; k=(r['hoja_origen'],r['posicion_origen'],r['campo_monetario'])
        if k in claves or not isinstance(v,Decimal) or not v.is_finite(): raise ValueError('Evidencia invalida o duplicada')
        claves.add(k)
    texto=json.dumps(resultado,default=lambda v: str(v) if isinstance(v,Decimal) else (_ for _ in ()).throw(TypeError()),sort_keys=True,ensure_ascii=False,allow_nan=False)
    return json.loads(texto),hashlib.sha256(texto.encode()).hexdigest()

def persistir_en_transaccion(cur,id_archivo,j):
    """Caller holds jornada and archivo locks; never commits or opens a connection."""
    from psycopg.types.json import Jsonb
    from app.parsers.carta_monetaria import extraer, VERSION
    cur.execute('SELECT current_database()')
    if cur.fetchone()[0]!='concilia_test': raise ValueError('Solo QA')
    cur.execute("""SELECT a.ruta_archivo,a.checksum_sha256,a.fecha_contable,a.correlation_id FROM public.con_archivo_carga a JOIN public.con_insumo_esperado i ON i.id_archivo=a.id_archivo JOIN public.con_jornada j ON j.id_jornada=i.id_jornada WHERE a.id_archivo=%s AND j.id_jornada=%s AND i.tipo_insumo='CARTA_COMPENSACION' AND a.tipo_archivo='CARTA_COMPENSACION' AND a.estado=i.estado AND a.estado IN ('RECIBIDO','PROCESADO') AND a.fecha_contable=j.fecha_contable FOR UPDATE OF a,i""",(id_archivo,j))
    row=cur.fetchone()
    if not row: raise ValueError('Carta vigente no acreditada')
    ruta,sha,fecha,corr=row; r=extraer(Path(ruta))
    if r['sha256']!=str(sha).strip().lower(): raise ValueError('Checksum distinto')
    contenido,huella=preparar(r)
    cur.execute('SELECT id_jornada,fecha_contable,checksum_archivo,huella,contenido,correlation_id FROM public.con_carta_monetaria_snapshot WHERE id_archivo=%s AND version_parser=%s',(id_archivo,VERSION))
    previo=cur.fetchone()
    if previo:
        if tuple(previo)!=(j,fecha,r['sha256'],huella,contenido,corr): raise ValueError('Snapshot inconsistente')
    else:
        cur.execute('INSERT INTO public.con_carta_monetaria_snapshot(id_archivo,id_jornada,fecha_contable,checksum_archivo,version_parser,correlation_id,contenido,huella) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',(id_archivo,j,fecha,r['sha256'],VERSION,corr,Jsonb(contenido),huella))
    return dict(registros=len(r['registros']),idempotente=bool(previo),certificado=False,estado='EVIDENCIA_QA_NO_HOMOLOGADA')


def persistir(id_archivo):
    from app.repositories.database import connection
    from app.services.bloqueo_jornada import bloquear_jornada_por_archivo, verificar_asociacion_jornada, verificar_jornada_modificable
    with connection() as conn, conn.cursor() as cur:
        j=bloquear_jornada_por_archivo(cur,id_archivo)
        verificar_asociacion_jornada(cur,id_archivo,j)
        verificar_jornada_modificable(cur,j)
        cur.execute("SELECT estado FROM public.con_archivo_carga WHERE id_archivo=%s FOR UPDATE", (id_archivo,))
        if cur.fetchone() != ("PROCESADO",): raise ValueError("Carta no procesada")
        return persistir_en_transaccion(cur,id_archivo,j)

def recuperar(cur,id_jornada,version):
    cur.execute("""SELECT s.contenido FROM public.con_carta_monetaria_snapshot s JOIN public.con_insumo_esperado i ON i.id_archivo=s.id_archivo AND i.id_jornada=s.id_jornada JOIN public.con_archivo_carga a ON a.id_archivo=s.id_archivo JOIN public.con_jornada j ON j.id_jornada=s.id_jornada WHERE s.id_jornada=%s AND s.version_parser=%s AND i.tipo_insumo='CARTA_COMPENSACION' AND i.estado='PROCESADO' AND a.estado='PROCESADO' AND a.fecha_contable=j.fecha_contable AND s.fecha_contable=j.fecha_contable AND s.checksum_archivo=a.checksum_sha256""",(id_jornada,version))
    filas=cur.fetchall()
    if len(filas)!=1: raise ValueError('Snapshot vigente no unico')
    r=filas[0][0]
    for x in r['registros']: x['importe']=Decimal(x['importe'])
    return r
