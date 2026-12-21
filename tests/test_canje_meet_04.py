from app.services.fase2.canje_meet_04 import comparar,carta224,subtotal

def test_comparacion():
    f=[dict(tx='04',id_archivo=1,evidencias=[dict(linea=2,importes=dict(total_cargo='0',total_favor='10',total_neto='10'))])]
    c=dict(controles=[dict(tx='04',estado_control_pmrd='COINCIDE',detalle_pmrd=dict(total='12',intercambio='10'),id_evidencia=2,id_evidencia_detalle=3)])
    r=comparar(f,c)[0]; assert len(r['comparaciones'])==6 and r['valor_contable'] is None
    assert r['comparaciones'][-1]['diferencia']=='0'
    c['controles'][0]['estado_control_pmrd']='DIFERENCIA'; assert not comparar(f,c)[0]['comparaciones']

def test_224():
    x=dict(hoja_origen='Carta Compensacion 224A',concepto='CONVERS. DCC',campo_monetario='importe',importe='-12',linea_origen=1)
    assert carta224([x])[2]['importe']=='-12'
    assert carta224([x,x])[2]['estado']=='EVIDENCIA_AMBIGUA'

def test_subtotal():
    assert subtotal({})['diferencia'] is None
    c={f'{s}{i}':'0' for s in 'FG' for i in range(6,42)}; c['F6']='10';c['G7']='10'
    assert subtotal(c)['diferencia']=='0'; c['G7']='9'; assert subtotal(c)['diferencia']=='1'
