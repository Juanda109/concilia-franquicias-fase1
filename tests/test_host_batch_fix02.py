from app.parsers.host_batch import parse_report
from app.batch.technical_reports import inspect_file
from app.batch.technical_versions import PARSER_VERSION

def test_version():
    assert PARSER_VERSION == 'F1-BATCH-007-FIX02'

def test_invalid(tmp_path):
    p=tmp_path/'MPLC5434.TXT';p.write_bytes(b'bad')
    assert inspect_file(p)['estado']=='ERROR'
