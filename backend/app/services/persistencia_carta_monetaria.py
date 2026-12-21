"""Persistencia QA explicita; no altera estados F1 ni habilita F2."""
from pathlib import Path
from psycopg.types.json import Jsonb
from app.repositories.database import connection
from app.services.bloqueo_jornada import (bloquear_jornada_por_archivo, verificar_asociacion_jornada, verificar_jornada_modificable)
from app.parsers.carta_monetaria import extraer, VERSION

def persistir(id_archivo):
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT current_database()')
            if cur.fetchone()[0]!='concilia_test':raise ValueError('Solo QA')
            j=bloquear_jornada_por_archivo(cur,id_archivo)
            verificar_asociacion_jornada(cur,id_archivo,j);verificar_jornada_modificable(cur,j)
            cur.execute('''SELECT a.ruta_archivo,a.checksum_sha256,a.fecha_contable,a.correlation_id FROM public.con_archivo_carga a JOIN public.con_insumo_esperado i ON i.id_archivo=a.id_archivo JOIN public.con_jornada j ON j.id_jornada=i.id_jornada WHERE a.id_archivo=%s AND j.id_jornada=%s AND a.tipo_archivo='CARTA_COMPENSACION' AND a.estado='PROCESADO' AND i.estado='PROCESADO' AND a.fecha_contable=j.fecha_contable FOR UPDATE OF a,i''',(id_archivo,j))
            row=cur.fetchone()
            if not row:raise ValueError('Carta procesada no acreditada')
            path,sha,fecha,corr=row; result=extraer(Path(path))
            if result['sha256']!=str(sha).strip().lower():raise ValueError('Checksum distinto')
            if result['alertas'] or result['pendientes']:raise ValueError('Extraccion no habilitada para persistencia: brechas pendientes')
            for r in result['registros']:
                evidence={k:v for k,v in r.items() if k!='importe'}
                cur.execute('''INSERT INTO public.con_carta_concepto_monetario(id_archivo,id_jornada,fecha_contable,correlation_id,checksum_archivo,version_parser,hoja_origen,linea_origen,posicion_origen,campo_monetario,importe,evidencia) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',(id_archivo,j,fecha,corr,result['sha256'],VERSION,r['hoja_origen'],r['linea_origen'],r['posicion_origen'],r['campo_monetario'],r['importe'],Jsonb(evidence)))
            return {'certificado':False,'registros':len(result['registros'])}
