"""Versioned technical evidence; never overwrite original bytes or parse history."""
import hashlib
import json
import tempfile
from pathlib import Path
from app.batch.technical_reports import inspect_file

PARSER_VERSION = 'F1-BATCH-007-FIX02'


def unique_journey(rows):
    return rows[0][0] if len(rows) == 1 else None


def process_versions(*, connect=None, limite=100, fecha_canje_confirmada=False):
    if not 1 <= limite <= 1000:
        raise ValueError('Limite invalido')
    if connect is None:
        from app.repositories.database import connection
        connect = connection
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''SELECT e.id_evidencia,e.nombre_archivo,e.contenido,e.sha256
                FROM public.con_host_batch_evidencia e
                WHERE NOT EXISTS (SELECT 1 FROM public.con_host_batch_parse_version v
                WHERE v.id_evidencia=e.id_evidencia AND v.version_parser=%s)
                ORDER BY e.id_evidencia LIMIT %s FOR UPDATE OF e SKIP LOCKED''', (PARSER_VERSION, limite))
            rows = cur.fetchall()
            for ident, name, raw, digest in rows:
                raw = bytes(raw)
                if hashlib.sha256(raw).hexdigest() != digest.strip():
                    raise ValueError('Integridad de evidencia incorrecta')
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / Path(name).name
                    path.write_bytes(raw)
                    record = inspect_file(path)
                cur.execute('''INSERT INTO public.con_host_batch_parse_version
                    (id_evidencia,version_parser,estado,resultado) VALUES (%s,%s,%s,%s::jsonb)
                    ON CONFLICT (id_evidencia,version_parser) DO NOTHING''',
                    (ident,PARSER_VERSION,record['estado'],json.dumps(record['resultado']) if record['resultado'] is not None else None))
            associated = 0
            if fecha_canje_confirmada:
                cur.execute('''SELECT e.id_evidencia,e.fecha_canje FROM public.con_host_batch_evidencia e
                    WHERE e.reporte='MRLS7801' AND e.fecha_canje IS NOT NULL AND e.id_jornada IS NULL
                    AND EXISTS (SELECT 1 FROM public.con_host_batch_parse_version v WHERE v.id_evidencia=e.id_evidencia AND v.version_parser='F1-BATCH-007-FIX02' AND v.estado='PROCESADO') ORDER BY e.id_evidencia FOR UPDATE OF e SKIP LOCKED''')
                for ident, fecha in cur.fetchall():
                    cur.execute('SELECT id_jornada FROM public.con_jornada WHERE fecha_contable=%s LIMIT 2', (fecha,))
                    jornada = unique_journey(cur.fetchall())
                    if jornada is None:
                        continue
                    cur.execute('''INSERT INTO public.con_host_batch_asociacion (id_evidencia,id_jornada,criterio,fecha_referencia)
                        VALUES (%s,%s,'FECHA_CANJE_CONFIRMADA',%s)''', (ident,jornada,fecha))
                    cur.execute('UPDATE public.con_host_batch_evidencia SET id_jornada=%s WHERE id_evidencia=%s AND id_jornada IS NULL', (jornada,ident))
                    associated += 1
    return {'versiones':len(rows),'asociadas':associated}
