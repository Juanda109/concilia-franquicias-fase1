from app.batch.technical_reports import inspect_file, scan, persist
from contextlib import contextmanager


def test_pending_layout(tmp_path):
    p = tmp_path / 'HOST.MPLS5434.TXT'
    p.write_bytes(b'example')
    r = inspect_file(p)
    assert r['estado'] == 'ERROR'
    assert r['contenido'] == b'example'
    assert r['resultado'] is None


def test_invalid(tmp_path):
    p = tmp_path / 'HOST.MRLS7801.TXT'
    p.write_bytes(b'bad')
    assert inspect_file(p)['estado'] == 'ERROR'


def test_scan(tmp_path):
    for name in ('HOST.MPLS5434.TXT','HOST.MPLS5435.TXT','HOST.MPLC5430.TXT'):
        (tmp_path / name).write_bytes(b'example')
    seen = []
    def save(r):
        seen.append(r['reporte'])
        return True
    assert len(scan(tmp_path, save=save)) == 2
    assert not seen
    assert len(scan(tmp_path, ejecutar=True, save=save)) == 2
    assert seen == ['MPLS5434','MPLS5435']


def test_duplicate_does_not_consume_limit(tmp_path):
    for name in ('HOST.MPLS5434.TXT','HOST.MPLS5435.TXT'):
        (tmp_path / name).write_bytes(b'example')
    rows = scan(tmp_path, ejecutar=True, limite=1, save=lambda r: r['reporte']=='MPLS5435')
    assert [r['nuevo'] for r in rows] == [False, True]


def test_persist_parameters(tmp_path):
    p = tmp_path / 'HOST.MPLS5435.TXT'; p.write_bytes(b'abc')
    class Cursor:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def execute(self, sql, args):
            assert 'ON CONFLICT' in sql
            assert args[4] == b'abc'
        def fetchone(self): return (1,)
    class Conn:
        def cursor(self): return Cursor()
    @contextmanager
    def connect(): yield Conn()
    assert persist(inspect_file(p), connect)
