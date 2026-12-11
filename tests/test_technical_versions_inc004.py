from app.batch.technical_versions import unique_journey, process_versions
import pytest

@pytest.mark.parametrize('rows,expected', [([],None), ([(1,)],1), ([(1,),(2,)],None)])
def test_unique(rows,expected):
    assert unique_journey(rows)==expected

def test_limit():
    with pytest.raises(ValueError): process_versions(limite=0)
