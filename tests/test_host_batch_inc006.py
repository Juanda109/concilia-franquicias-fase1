from app.parsers.host_batch import parse_report, identify
import pytest
@pytest.mark.parametrize('physical,logical',[('MPLC5434','MPLS5434'),('MPLC5435','MPLS5435')])
def test_incidence(tmp_path,physical,logical):
    p=tmp_path/(physical+'.TXT')
    raw=b'MPLS5434 PAGINA: 1                                                                                                                  \r\n         1     QA000000000000000000001   05      00          0000000000000000000         2026-12-07               56,592.00   00    \r\n               COMERCIO SINTETICO QA                                                                                                \r\n'.replace(b'MPLS5434',logical.encode())
    p.write_bytes(raw)
    r=parse_report(p)
    assert identify(p.name)==logical
    assert r['detalles'][0]['importe']=='56592.00'
    assert r['detalles'][0]['codigo_operacion']=='00'
    assert r['detalles'][0]['comercio']=='COMERCIO SINTETICO QA'
    p.write_bytes(raw.splitlines()[0]+b'\r\n'+raw.splitlines()[1]+b'\r\n')
    with pytest.raises(ValueError): parse_report(p)
