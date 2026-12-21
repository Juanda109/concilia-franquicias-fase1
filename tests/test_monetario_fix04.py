from app.services.fase2.agente_global_qa import analizar

def test_global_no_certifica_ni_inventa_cero():
    d=dict(id_jornada=1,fecha_contable='2026-11-30',plantilla_fix05={},cierre_monetario_qa={'filas':[{'celda':'G211','importe':None,'faltantes':['F4']},{'celda':'F42','importe':'0','faltantes':[]}]})
    r=analizar(d)
    assert r['resueltos']==1 and r['diferencia_final'] is None
    assert r['prioridades']==[{'celda':'F4','objetivos_afectados':1}]
    assert r['certificado'] is False and r['imputado'] is False
