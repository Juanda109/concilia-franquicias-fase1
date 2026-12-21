from app.services.fase2.cierre_integral_qa import construir

def test_no_sobrescribe():
    r={'plantilla_fix05':{'dependencias_inc021':{'nodos':[{'celda':'G58','cuenta':'1','valor_evidencia':'9'}],'objetivos':[{'celda':'G58','formula':''}]}},'homologacion_ds13c_qa':{'movimientos':[{'id_archivo':1,'linea_origen':2,'nucta':'1','observ':'Pago','debe':'5','estado':'PENDIENTE_CLASIFICACION'}]}}
    a={'id':1,'activo':True,'cuenta':'1','observ':'PAGO','celda':'G58','medida':'debe','signo':1}
    x=construir(r,[a]);assert x['partidas'][0]['host']=='5';assert x['cierre']['filas'][0]['importe']=='9';assert not x['certificado']
    assert not construir(r,[a,a])['partidas']
    r['plantilla_fix05']['dependencias_inc021']['nodos'][0]['valor_evidencia']=None
    assert construir(r,[a])['cierre']['filas'][0]['importe']=='5'
