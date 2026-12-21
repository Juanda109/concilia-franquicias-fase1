from io import BytesIO
from decimal import Decimal
import json
from openpyxl import load_workbook
import pytest
from app.services.fase2.exportacion_maestra_v13 import generar, CATALOGO, SECCIONES, ACUMULADOS
from app.services.fase2.paridad_plantilla_inc021 import CELDAS_OBJETIVO

# Actual account universe; artificial values for independent regression tests.
# FIX05 updates the incorrect FIX03 assertions: raw amounts no longer occupy F/G.
CUENTAS='259095341 299095109 299095240 299095241 299095302 299095303 299095408 299095409 299095508 299095837 299095866 299095867 299095868 299095870 299095875 299095882 299095883 299095888 196095001215 196095001828 196095001829 196095001830 196095001831 196095001838 196095001839 196095001845 196095001859 196095001918 196095001919'.split()
P={x['fila']:x for x in json.loads(CATALOGO.read_text(encoding='utf-8'))['filas']}

def evidencia(f,**d):return dict(fuente=f,certificado=False,homologado=False,detalle=d)
def datos():
    cs=[dict(cuenta=c,host={},estado='SIN_REGLA_MONETARIA_APROBADA',evidencia_origen_v12=[],candidatos=[],reglas=[]) for c in CUENTAS]
    d={x['cuenta']:x for x in cs}
    d['299095302']['host']={'HA22':dict(estado='CON_MOVIMIENTOS',cantidad=1,debe='1',haber='6',neto='-5'),'HA32':dict(estado='CON_MOVIMIENTOS',cantidad=1,debe='0',haber='0',neto='0')}
    d['299095302']['evidencia_origen_v12']=[evidencia('CREDIBANCO',cuenta='299095302',concepto=P[58]['concepto'],fila_plantilla=58,insumo='CAET/CANT',cantidad_operaciones=3,vl_total='100.25',vl_interc='10',unidad_origen='CANTIDAD_OPERACIONES'),evidencia('CREDIBANCO',cuenta='299095302',concepto=P[60]['concepto'],fila_plantilla=60,insumo='CAET/CANT',cantidad_operaciones=0,vl_total='0',vl_interc='0',unidad_origen='IMPORTE_VL_INTERC_CERO_SIN_COINCIDENCIA')]
    d['196095001838']['evidencia_origen_v12']=[evidencia('CREDIBANCO',cuenta='196095001838',concepto=P[100]['concepto'],fila_plantilla=None,insumo='DEPO',cantidad_operaciones=4,vl_total='20.15',vl_interc='2.00')]
    d['196095001839']['evidencia_origen_v12']=[evidencia('CREDIBANCO',cuenta='196095001839',concepto='Concepto externo',fila_plantilla=None,insumo='DEPO',cantidad_operaciones=2,vl_total='99.99',vl_interc='0')]
    d['299095888']['evidencia_origen_v12']=[evidencia('VISA_V7',cuenta='299095888',celda='F113',medida='TASA_AS4_AV4',estado='ORIGEN_CALCULADO_PENDIENTE_HOMOLOGACION',valor_origen=None,intercambio_origen='0')]
    return dict(id_jornada=5160,fecha_contable='2026-11-30',certificado=False,cuentas=cs,controles=[],evidencia_v12={})

def test_plantilla_y_cache():
    b=generar(datos());w=load_workbook(BytesIO(b));s=w.active
    # Evidencia anterior sin cobertura CAET/CANT: no es un importe proyectado.
    assert s['AL58'].value == 100.25 and s['AN58'].value == 3
    assert s['AM58'].value is not None
    assert s['AP58'].value == 'IMPORTE_VL_INTERC'
    assert s['AQ58'].value is None and s['AR58'].value == 'G58'
    assert s['G58'].value is None
    _ref58 = [r for r in s.parent['CANJE INC021'].iter_rows(min_row=2, values_only=True) if r[1] == 'G58']
    assert len(_ref58) == 1
    assert _ref58[0][4] == 'IMPORTE_VL_INTERC'
    assert _ref58[0][5] == s['AM58'].value
    assert _ref58[0][6] is None
    assert _ref58[0][7] == 'PENDIENTE_COBERTURA_CAET_CANT'
    assert _ref58[0][10] == 'NO'
    assert s['G58'].value is None and s['F58'].value is None and s['G60'].value is None
    assert s['AL100'].value==20.15 and s['AM113'].value==0
    assert s['G100'].value is None and s['F113'].value is None
    assert s['C2'].value=='301126'
    assert len(s.merged_cells.ranges)==6
    assert sum(s[a].data_type=='f' for a in CELDAS_OBJETIVO)==19
    assert not any('#REF!' in str(c.value) for row in s for c in row if c.data_type=='f')
    for r,(_,ini,fin) in SECCIONES.items():
        for col in 'FG':assert s[f'{col}{r}'].value==f'=IF(COUNT({col}{ini}:{col}{fin})=0,"",SUM({col}{ini}:{col}{fin}))'
    v=load_workbook(BytesIO(b),data_only=True).active
    assert v['AL98'].value==100.25 and v['AL122'].value==20.15
    assert v['G210'].value is None and v['F122'].value is None and v['G211'].value is None
    assert v['F42'].value is None and v['G42'].value is None

def test_partidas_sin_duplicar_host():
    w=load_workbook(BytesIO(generar(datos())));rs=list(w['REPORTE MAESTRO'].values)[1:]
    assert len([r for r in rs if r[0]=='PARTIDA'])==43
    assert len([r for r in rs if r[0]=='RESUMEN_CUENTA'])==29
    assert len([r for r in rs if r[:2]==('PARTIDA','299095302')])==7
    assert all(r[9:12]==(None,None,None) for r in rs if r[0]=='PARTIDA')
    row=next(r for r in rs if r[:2]==('RESUMEN_CUENTA','299095302'))
    assert row[7:12]==(None,None,-5,None,0)
    row=next(r for r in rs if r[:2]==('RESUMEN_CUENTA','196095001839'))
    assert row[7:9]==(99.99,0)
    assert len(list(w['Cuentas'].values))==30 and len(list(w['HOST'].values))==88

def test_conflicto_no_selecciona():
    d=datos();c=next(x for x in d['cuentas'] if x['cuenta']=='299095302')
    c['evidencia_origen_v12'].append(evidencia('CARTA_V6',cuenta='299095302',fila_referencia=58,destino='G58',valor='200'))
    s=load_workbook(BytesIO(generar(d))).active
    assert s['G58'].value is None

def test_cero_real_no_ausencia():
    d=datos();c=next(x for x in d['cuentas'] if x['cuenta']=='299095302');c['evidencia_origen_v12'][0]['detalle']['vl_total']='0'
    w=load_workbook(BytesIO(generar(d)),data_only=True);assert w.active['AL58'].value==0 and w.active['AL98'].value==0 and w.active['AL60'].value is None
    assert w.active['G58'].value is None

@pytest.mark.parametrize('cambio',['certificado','duplicada','faltante'])
def test_rechaza_contrato(cambio):
    d=datos()
    if cambio=='certificado':d['certificado']=True
    elif cambio=='duplicada':d['cuentas'][0]['cuenta']=d['cuentas'][1]['cuenta']
    else:d['cuentas'].pop()
    with pytest.raises(ValueError):generar(d)
