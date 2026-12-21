from io import BytesIO
from decimal import Decimal
from copy import deepcopy
from openpyxl import load_workbook
import pytest
from test_exportacion_maestra_fix03 import datos, evidencia, P
from app.services.fase2.partidas_maestra_fix05 import construir
from app.services.fase2.exportacion_maestra_v13 import generar


def cuenta(d,c):return next(r for r in d['cuentas'] if r['cuenta']==c)
def partida(m,fila):return next(x for x in m['partidas'] if x['fila']==fila)
def subtotal(m,fila,grupo,medida):return next(x for x in m['totales'] if (x['fila_total'],x['grupo'],x['medida'])==(fila,grupo,medida))


def test_medidas_inc46_separadas():
    m=construir(datos()); p=partida(m,58)
    assert len(m['partidas'])==43 and len(m['resumen'])==29
    assert p['cantidad']=='3' and p['valor_origen']=='100.25' and p['intercambio']=='10'
    # La cantidad permanece separada del importe de intercambio.
    assert p['cantidad'] == '3'
    assert p['inc46']['celda'] == 'G58'
    assert p['inc46']['unidad'] == 'IMPORTE_VL_INTERC'
    assert p['inc46']['columna_totales'] == 'C'
    assert p['intercambio'] is not None
    assert p['inc46']['valor_base'] == p['intercambio']
    assert p['inc46']['cobertura_archivos'] is False
    assert p['inc46']['estado'] == 'PENDIENTE_COBERTURA_CAET_CANT'
    assert p['inc46']['valor_proyectado'] is None
    assert p['inc46']['certificado'] is False
    assert partida(m,60)['valor_origen'] is None
    assert subtotal(m,98,'CAET/CANT','cantidad')['valor']=='3'
    assert subtotal(m,98,'CAET/CANT','valor_origen')['valor']=='100.25'
    assert subtotal(m,98,'CAET/CANT','intercambio')['valor']=='10'
    assert m['certificado'] is False


def test_depo_d2_por_fuente_sin_reemplazar_por_bruto():
    d=datos();c=cuenta(d,'196095001838');c['host']={'HA22':dict(estado='CON_MOVIMIENTOS',cantidad=1,debe='17',haber='0',neto='17'),'HA26':dict(estado='CON_MOVIMIENTOS',cantidad=1,debe='17',haber='0',neto='17'),'HA32':dict(estado='CON_MOVIMIENTOS',cantidad=1,debe='19',haber='0',neto='19')}
    m=construir(d);refs=[z for z in m['depo'] if z['cuenta']==c['cuenta']]
    assert [z['debe_host'] for z in refs]==['17','17','19']
    assert all(z['referencia_debe']=='D2' and z['diferencia'] is None for z in refs)
    w=load_workbook(BytesIO(generar(d)),data_only=True)
    assert [w.active[x].value for x in ('AS100','AT100','AU100')]==[17,17,19]
    assert w.active['G100'].value is None and w.active['AL100'].value==20.15


def test_sin_partida_no_se_pierde_y_no_se_duplica():
    m=construir(datos());r=next(x for x in m['resumen'] if x['cuenta']=='196095001839')
    assert r['valor_origen']=='99.99' and r['intercambio']=='0'
    assert any(x['cuenta']==r['cuenta'] and x['valor_origen']=='99.99' for x in m['sin_partida'])
    assert subtotal(m,210,'DEPO','valor_origen')['valor']=='20.15'


def test_total_general_no_mezcla_fuentes_y_diferencia_vacia():
    d=datos();m=construir(d);d['plantilla_fix05']=m
    w=load_workbook(BytesIO(generar(d)),data_only=True);s=w.active
    assert s['AL210'].value is None and s['G210'].value is None and s['G211'].value is None and s['G212'].value is None
    rows=list(w['TOTALES SECCION'].values)[1:]
    for a,b in zip(m['totales'],rows):
        assert (a['fila_total'],a['seccion'],a['grupo'],a['medida'])==b[:4]
        assert (None if a['valor'] is None else Decimal(a['valor']))==(None if b[4] is None else Decimal(str(b[4])))


def test_red_pmd_neto_parcial_y_pendientes():
    d=datos();c=cuenta(d,'196095001828');c['evidencia_origen_v12']=[evidencia('REDEBAN_INC64',fila_excel=8,codigo_operacion='1.1.1.10.102',categoria='A',neto_diagnostico='301448',estado='CALCULO_DIAGNOSTICO'),evidencia('REDEBAN_INC64',fila_excel=9,codigo_operacion='1.1.1.10.103',categoria='A',estado='OPERANDOS_NO_RESUELTOS')]
    r=next(x for x in construir(d)['resumen'] if x['cuenta']==c['cuenta'])
    assert r['pmd_neto_parcial']=='301448' and r['pmd_calculadas']==1 and r['pmd_pendientes']==1
    c['evidencia_origen_v12'].append(evidencia('REDEBAN_INC64',fila_excel=10,codigo_operacion='1.1.1.10.102',categoria='A',neto_diagnostico='301448',estado='CALCULO_DIAGNOSTICO'))
    r=next(x for x in construir(d)['resumen'] if x['cuenta']==c['cuenta']);assert r['pmd_neto_parcial'] is None


def test_carta_externa_y_859_pendientes():
    d=datos();d['evidencia_v12']['sin_cuenta']=[evidencia('CARTA_V6',cuenta='196095001035',fila_referencia=4,destino='F4',valor='12',estado='DIAGNOSTICO')]
    cuenta(d,'196095001859')['evidencia_origen_v12']=[evidencia('CARTA_V6',cuenta='196095001859',fila_referencia=16,destino='G16',valor=None,estado='PENDIENTE_BIN_CAMPO_Y_SIGNO')]
    m=construir(d);assert len(m['resumen'])==29 and len(m['carta_v6'])==2
    assert m['carta_v6'][1]['en_catalogo'] is False and m['carta_v6'][1]['valor']=='12'
    assert partida(m,16)['carta'][0]['valor'] is None
    w=load_workbook(BytesIO(generar(d)),data_only=True)
    assert w.active['F4'].value is None and w.active['G16'].value is None
    assert ('196095001035',4,'F4',12,'DIAGNOSTICO','NO - REFERENCIA EXTERNA') in list(w['CARTA V6'].values)


def test_no_sumar_grupos_con_poblacion_no_acreditada():
    d=datos();c=cuenta(d,'299095302');c['evidencia_origen_v12'][1]['detalle'].update(cantidad_operaciones=2,vl_total='7',vl_interc='3',unidad_origen='IMPORTE_VL_INTERC')
    m=construir(d);t=subtotal(m,98,'CAET/CANT','valor_origen');assert t['valor'] is None and t['estado']=='PENDIENTE_NO_DUPLICIDAD'
    for e in c['evidencia_origen_v12']:e['detalle']['clave_totales']=e['detalle']['concepto']
    assert subtotal(construir(d),98,'CAET/CANT','valor_origen')['valor']=='107.25'


def test_conflicto_no_se_asigna():
    d=datos();c=cuenta(d,'299095302');c['evidencia_origen_v12'].append(deepcopy(c['evidencia_origen_v12'][0]));m=construir(d)
    assert partida(m,58)['valor_origen'] is None and partida(m,58)['estado']=='CONFLICTO_FUENTES'


def test_protege_contrato_en_exportacion():
    d=datos();d['plantilla_fix05']=construir(d);d['plantilla_fix05']['partidas'][0]['valor_origen']='999'
    with pytest.raises(ValueError):generar(d)
