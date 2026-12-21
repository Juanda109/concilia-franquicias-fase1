from app.api.batch_integrado_v10 import construir

def test_ausencia():
    r=construir([],{'1':{}})
    assert len(r['controles'])==4 and all(x['estado']=='AUSENTE' for x in r['controles'][:3]) and r['controles'][3]['estado']=='SIN_EVIDENCIA'
    assert r['cuentas'][0]['diferencia_residual'] is None

def test_coincidencia_no_ajuste():
    row=(3,'MPLS5434','v','PROCESADO',{'reporte':'MPLS5434','detalles':[{'codigo_incidencia':'25','importe':'11715','linea_origen':2}]})
    m={'estado':'CON_MOVIMIENTOS','neto':'-11715'}
    r=construir([row],{'196095001830':{'HA22':m,'HA26':m}})
    c=r['cuentas'][0]; assert len(c['candidatos'])==1 and c['candidatos'][0]['fuentes']==['HA22','HA26']
    assert c['diferencia_explicada'] is None
    assert construir([row,row],{'196095001830':{'HA22':m}})['cuentas'][0]['candidatos']==[]
