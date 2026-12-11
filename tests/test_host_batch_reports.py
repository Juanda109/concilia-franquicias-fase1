import pytest
from app.parsers.host_batch import identify, amount, parse_report

@pytest.mark.parametrize('report', ['MRLS7801','MPLS5434','MPLS5435'])
def test_identify(report):
    assert identify('HOST.'+report+'.TXT') == report

@pytest.mark.parametrize('report', ['MPLC5430','MPLC5431','MPLC5432','MPLC5433','MEP','CAIT'])
def test_exclusion(report):
    with pytest.raises(ValueError): identify('HOST.'+report+'.TXT')

def test_amount():
    assert amount('-545,504,784.00') == '-545504784.00'
    assert amount(' ') is None
    with pytest.raises(ValueError): amount('1,00')

def test_totals(tmp_path):
    p=tmp_path/'HOST.MRLS7801.TXT'
    rows=['1 MRLS7801',' CANJE ENVIADO DEL 24-11-2026','0E M I S O R  T C']
    rows.append('0 T O T A L'.ljust(38)+''.join(x.rjust(19) for x in ['285,971.00','0.00','285,971.00','0.00','285,971.00']))
    rows.append(' '.ljust(57)+'0.00'.rjust(19))
    p.write_bytes(b'\r\n'.join(x.ljust(133).encode() for x in rows)+b'\r\n')
    r=parse_report(p)
    assert r['totales'][0]['operaciones']=='285971.00'
    assert r['totales'][0]['iva']=='0.00'
    assert r['estado']=='PROCESADO'

def test_missing_layout(tmp_path):
    with pytest.raises(FileNotFoundError): parse_report(tmp_path/'HOST.MPLS5434.TXT')

def test_bad_width(tmp_path):
    p=tmp_path/'HOST.MRLS7801.TXT'; p.write_bytes(b'bad')
    with pytest.raises(ValueError): parse_report(p)
