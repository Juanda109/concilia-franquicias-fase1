import pytest
from recon360.monetary_evidence_inc035 import project, exact, FIELDS
from recon360.analysis_inc038 import explain, propose, simulate_difference, ai_summary


def payload(source, fields):
    return dict(journey_id=1,source_type=source,file_id=2,file_version=1,source_line=3,fields=fields)

@pytest.mark.parametrize('source', sorted(FIELDS))
def test_projection(source):
    fields={k:'12.3400' for k in FIELDS[source]}
    fields.update(id_carta_detalle=7,valores=['12.3400'],signos=['CR'])
    rows=project(payload(source,fields))
    assert rows and all(r['amount']=='12.3400' and not r['comparable'] for r in rows)
    assert len({r['evidence_id'] for r in rows})==len(rows)

@pytest.mark.parametrize('source',['MEP','CAIT'])
def test_excluded(source):
    with pytest.raises(ValueError): project(payload(source,{}))

@pytest.mark.parametrize('value',[True,1.2,'NaN','Infinity','bad',None])
def test_invalid(value):
    with pytest.raises(ValueError): exact(value)

def test_identity():
    a=project(payload('CARTA_COMPENSACION',{'id_carta_detalle':1,'valor_total':'1'}))
    b=project(payload('CARTA_COMPENSACION',{'id_carta_detalle':2,'valor_total':'1'}))
    assert a[0]['evidence_id']!=b[0]['evidence_id']

def test_simulation():
    assert simulate_difference('12.01','10.00')['difference']=='2.01'
    assert simulate_difference('12','10','-1')['difference']=='22'
    with pytest.raises(ValueError): simulate_difference('1','2','0')

def test_explanation_and_proposal():
    rows=project(payload('DEPO',{'valor_total':'123'}))
    assert explain(rows,'X','Y')['difference'] is None
    assert propose(rows)[0]['executable'] is False
    class Client:
        def explain(self,text):
            assert '123' not in text and 'file_id' not in text
            return {'analysis':'test'}
    assert ai_summary(rows,Client())['analysis']=='test'
