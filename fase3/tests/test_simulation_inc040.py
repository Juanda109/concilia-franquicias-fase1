import pytest
from recon360.simulation_inc040 import preview


def test_residual():
    r = preview('120.10', '100.00', [{'evidence_id':'a','amount':'20.10'}])
    assert r['difference'] == '20.10'
    assert r['residual'] == '0.00'
    assert r['certified'] is False


def test_duplicate():
    a = {'evidence_id':'a','amount':'1'}
    with pytest.raises(ValueError):
        preview('2','1',[a,a])


def test_reproducible():
    a = {'evidence_id':'a','amount':'1'}
    b = {'evidence_id':'b','amount':'2'}
    assert preview('4','1',[a,b]) == preview('4','1',[b,a])


def test_precision():
    assert preview('100000000000000000000000000000.01','100000000000000000000000000000')['difference'] == '0.01'


@pytest.mark.parametrize('bad',[None, True, 1.2, 'NaN'])
def test_invalid(bad):
    with pytest.raises(ValueError):
        preview(bad,'1')
