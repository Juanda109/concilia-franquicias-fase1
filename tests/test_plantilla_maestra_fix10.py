from app.services.fase2.cierre_meet_09_11 import calcular

def n(c,v=None,f=None,d=()):
    return dict(celda=c,valor_evidencia=v,formula=f,dependencias=list(d))

def test_parcial_no_certifica():
    g=dict(nodos=[n('F1','12'),n('F2'),n('F3',f='=SUM(F1:F2)',d=['F1','F2'])],objetivos=[dict(celda='F3',formula='=SUM(F1:F2)')])
    r=calcular(g)['filas'][0]
    assert r['importe'] is None and r['importe_parcial_qa']=='12' and r['faltantes']==['F2'] and not r['certificado']

def test_g95():
    for v,expected in [('-12','-12'),('12','0'),(None,None)]:
        g=dict(nodos=[n('F95',v),n('G95',f='=+IF(F95<0,F95*1,0)',d=['F95'])],objetivos=[dict(celda='G95',formula='=+IF(F95<0,F95*1,0)')])
        assert calcular(g)['filas'][0]['importe']==expected
