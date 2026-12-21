import pytest
from app.parsers.pmrd_detalle_meet import parse_detail
from app.parsers.host_batch import identify

def sample():
    return ('\n'.join(x.ljust(133) for x in ['MRLS7802','CANJE ENVIADO DEL 10-12-2026',' 04 454100123456789 0000','                                 1       0.00     5,330,000             0             0     5,330,000             0     5,330,000'])+'\n').encode()

def test_detail():
    r=parse_detail(sample()); assert r['fecha_canje']=='2026-12-10'; assert r['detalles'][0]['total']=='5330000'; assert r['detalles'][0]['cantidad']==1
    assert '454100123456789' not in str(r)

def test_invalid():
    with pytest.raises(ValueError): parse_detail(sample()[:-20])

def test_identify():
    assert identify('COBP.MRD8000.MRLS7802.F261210.TXT')=='MRLS7802'
