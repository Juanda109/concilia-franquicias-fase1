from app.services.fase2.contraste_ds14 import construir
from copy import deepcopy

def test_separacion():
    r={'plantilla_fix05':{'dependencias_inc021':{'nodos':[{'celda':'G58','cuenta':'1','valor_evidencia':'10'}]}},'homologacion_ds13c_qa':{'movimientos':[{'id_archivo':1,'linea_origen':2,'nucta':'1','observ':'PAGO','debe':'10','haber':'0','estado':'PENDIENTE_CLASIFICACION'}],'candidatos':[{'celda':'G58','id_archivo':1,'linea_origen':2,'importe':'10'}]}}
    before=deepcopy(r)
    assert construir(r)['contrastes'][0]['diferencia']=='0'
    assert r==before
    r['homologacion_ds13c_qa']['movimientos'].append(r['homologacion_ds13c_qa']['movimientos'][0])
    assert construir(r)['contrastes']==[]
