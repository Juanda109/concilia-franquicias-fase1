from recon360.complement_inc036_039 import aggregate_ai, candidate_summary

def test_disabled():
    assert aggregate_ai([{'status':'ESCALA_PENDIENTE'}],env={})['ai_generated'] is False

def test_aggregate_only():
    class Client:
        def explain(self,text):
            assert '123456' not in text and 'ESCALA_PENDIENTE' in text
            return dict(ai_generated=True,certified=False,operationally_authorized=False,analysis='Pending scale',audit={})
    assert aggregate_ai([{'status':'ESCALA_PENDIENTE','account':'123456'}],client=Client(),env={'RECON360_AGGREGATE_AI':'1'})['ai_generated']

def test_invalid_response():
    class Client:
        def explain(self,text): return {'certified':True}
    assert aggregate_ai([{'status':'ESCALA_PENDIENTE'}],client=Client(),env={'RECON360_AGGREGATE_AI':'1'})['status']=='MODELO_NO_DISPONIBLE'

def test_candidate_scope():
    c=dict(host_source='HA22',host_file_id=1,host_line=2,franchise_source='CAET',franchise_file_id=3,franchise_line=4,criterion='MISMA_CUENTA_Y_FECHA',certified=False)
    refs=[dict(source_type='HA22',file_id=1,source_line=2),dict(source_type='CAET',file_id=3,source_line=4)]
    assert len(candidate_summary({'candidates':[c]},refs))==1
    assert not candidate_summary({'candidates':[c]},refs[:1])
