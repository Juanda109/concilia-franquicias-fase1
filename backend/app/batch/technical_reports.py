"""Optional technical inbox, independent of expected functional inputs."""
import hashlib
import json
import tempfile
from pathlib import Path

from app.parsers.host_batch import identify, parse_report, REPORTS


def inspect_file(path):
    path = Path(path)
    report = identify(path.name)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    result = None
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / path.name
        copy.write_bytes(raw)
        try:
            result = parse_report(copy)
            state = result['estado']
        except (ValueError, UnicodeError):
            state = 'ERROR'
    return dict(nombre=path.name, reporte=report, proceso=REPORTS[report],
                sha256=digest, contenido=raw, estado=state, resultado=result)


def persist(record, connect=None):
    if connect is None:
        from app.repositories.database import connection
        connect = connection
    result = record['resultado']
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''INSERT INTO public.con_host_batch_evidencia
                (reporte, proceso, nombre_archivo, sha256, contenido, estado, fecha_canje, resultado)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (reporte, sha256) DO NOTHING RETURNING id_evidencia''',
                (record['reporte'], record['proceso'], record['nombre'], record['sha256'],
                 record['contenido'], record['estado'], result['fecha_canje'] if result else None,
                 json.dumps(result) if result else None))
            inserted = cur.fetchone()
    return inserted is not None


def scan(root, *, ejecutar=False, limite=100, save=persist):
    if not 1 <= limite <= 1000:
        raise ValueError('Limite invalido')
    root = Path(root)
    if not root.is_dir():
        raise ValueError('Directorio tecnico no disponible')
    rows = []
    processed = 0
    for path in sorted(root.iterdir()):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            identify(path.name)
        except ValueError:
            continue
        try:
            record = inspect_file(path)
            inserted = save(record) if ejecutar else None
            rows.append(dict(nombre=path.name, reporte=record['reporte'], estado=record['estado'],
                             sha256=record['sha256'], nuevo=inserted))
            if inserted or not ejecutar:
                processed += 1
        except Exception as exc:
            rows.append(dict(nombre=path.name, estado='ERROR', tipo_error=type(exc).__name__))
        if processed >= limite:
            break
    return rows
