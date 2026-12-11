"""Regression of the existing F2 services. No DB or external workbook required."""
from decimal import Decimal
import json
from pathlib import Path
import pytest
from app.services.fase2 import totales_credibanco_inc46_fix as tot
from app.services.fase2 import cierre_credibanco_v67 as cierre
from app.services.fase2 import reporte_credibanco_productivo as reporte
from app.services.fase2 import partidas_maestra_fix05 as partidas
from app.services.fase2 import reglas_plantilla_maestra as carta

CAT = Path(tot.__file__).with_name('catalogo_plantilla_maestra_v13.json')
MEDIDAS = {
    'VL_INTERC': 'F57 G58 G61 F62 F66 G67 F68 F71 F73 G74 F80 F81 F82 G87 F92 F93',
    'VL_TOTAL': 'G59 G60 G69 F79 F84 G85',
    'COMISION_OP_EXITOSAS': 'F75 F83',
    'TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS': 'F89',
    'AJUSTE_RED_POR_CONCEPTO': 'F72 F97',
}
CASOS = [(c,m) for m,cs in MEDIDAS.items() for c in cs.split()]

def regla(celda):
    return next(r for r in json.loads(CAT.read_text(encoding='utf-8'))['filas'] if r['fila']==int(celda[1:]))

def fila(**kw):
    return dict({'id_archivo':1,'tipo_archivo':'CAET','cuenta':'CUENTA',
                 'cuentas_comisiones':'COMISION','cantidad':2,'tx':'02','cod_error':'00',
                 'total_intercambio':Decimal('12.34'),'total_valor':Decimal('56.78'),
                 'total_comision':Decimal('9.10'),'nulos_total':0,'nulos_interc':0,
                 'nulos_comision':0}, **kw)

@pytest.mark.parametrize('celda,medida',CASOS)
def test_medida_contrato(celda,medida):
    r=regla(celda)
    assert tot.regla_medida_actual(r)==(celda,medida)
    x=tot.proyectar_medida_actual(r,[{'A':r['concepto'],'B':999,'C':'12.34','D':'56.78'}],
                                   [{'A':r['concepto'],'total_comision':'9.10'}],cobertura=True)
    assert x['unidad']=='IMPORTE_'+medida and x['certificado'] is False
    if medida=='VL_INTERC':assert x['valor_base']=='12.34'
    elif medida=='VL_TOTAL':assert x['valor_base']=='56.78'
    elif medida=='COMISION_OP_EXITOSAS':assert x['valor_base']=='9.10'
    else:assert x['valor_base'] is None
    if celda in ('F57','F92','F97','F72','F89'):assert x['valor_proyectado'] is None
    else:assert x['valor_proyectado']==x['valor_base']


def test_cobertura_27():
    assert len(CASOS)==27 and len(set(c for c,_ in CASOS))==27
    assert set(tot.REGLAS_MEDIDAS_ACTUALES)=={c for c,_ in CASOS}
    assert len(reporte._cargar_catalogo()['reglas'])==27


def test_f82_indice_no_extremo_rango():
    r=regla('F82'); assert '$A$1:$C$1048576,2,0' in r['formula_F']
    assert tot.regla_medida_actual(r)==('F82','VL_INTERC')


def test_formula_alterada_rechazada():
    r=regla('G58');r['formula_G']=r['formula_G'].replace(',2,0',',3,0')
    with pytest.raises(ValueError):tot.regla_medida_actual(r)


def test_no_alias_ni_cero_ficticio():
    r=regla('G58'); base=r['concepto'].removesuffix(' PAGOS')
    x=tot.proyectar_medida_actual(r,[{'A':base,'B':10,'C':'55'}],cobertura=True)
    assert x['valor_base'] is None and x['valor_proyectado'] is None
    assert x['estado']=='SIN_COINCIDENCIA_NO_ACREDITA_CERO'
    assert reporte._totales_origen_por_concepto(r,[{'A':base}])['vl_interc'] is None


def test_duplicado_no_se_elige_primero():
    r=regla('G58'); a={'A':r['concepto'],'C':'1'}
    with pytest.raises(ValueError):tot.proyectar_medida_actual(r,[a,dict(a,A=a['A'].lower())])


def test_ausencia_y_cero_real():
    r=regla('G58')
    for v in (None,'0'):
        x=tot.proyectar_medida_actual(r,[{'A':r['concepto'],'B':3,'C':v}],cobertura=True)
        assert x['valor_proyectado']==v


def test_parcial_no_es_proyeccion():
    r=regla('G58');x=tot.proyectar_medida_actual(r,[{'A':r['concepto'],'C':'42'}])
    assert x['valor_base']=='42' and x['valor_proyectado'] is None


def test_familias_independientes():
    fs=[fila(),fila(cuenta=None,total_comision=Decimal('1.90'))]
    a=cierre.construir_totales_diagnosticos_canje(fs)
    c=cierre.construir_totales_diagnosticos_canje(fs,por_comision=True)
    assert len(a)==len(c)==1 and a[0]['A']=='CUENTA' and c[0]['A']=='COMISION'
    assert a[0]['B']==2 and a[0]['C']=='12.34' and c[0]['total_comision']=='11.00'
    assert 'C' not in c[0] and 'total_comision' not in a[0]

@pytest.mark.parametrize('campo,nulos,col',[('total_intercambio','nulos_interc','C'),('total_valor','nulos_total','D')])
def test_suma_incompleta_no_se_convierte_en_cero(campo,nulos,col):
    fs=[fila(),fila(**{campo:None,nulos:0})]
    assert cierre.construir_totales_diagnosticos_canje(fs)[0][col] is None

@pytest.mark.parametrize('kw',[{'cod_error':'S'},{'tx':'totales'},{'tx':'03'},{'total_comision':None}])
def test_comision_incompleta_o_control(kw):
    c=cierre.construir_totales_diagnosticos_canje([fila(),fila(**kw)],por_comision=True)[0]
    assert c['total_comision'] is None


def informe():
    r=regla('G58');c=regla('F75')
    return {'id_jornada':1,'fecha_contable':'2026-10-01','certificado':False,
            'insumos':[{'insumo':t,'estado':'PROCESADO_FECHA_VALIDADA'} for t in ('CAET','CANT')],
            'control_cobertura_canje': {'completa': True},
            'totales_diagnosticos':[{'A':r['concepto'],'B':9,'C':'123','D':'456','archivos':[1,2]}],
            'totales_diagnosticos_comisiones':[{'A':c['concepto'],'B':4,'total_comision':'7','archivos':[1,2]}]}


def test_reporte_y_partida_comparten_proyeccion():
    rep=reporte.construir(informe());rows=[r for r in rep['filas'] if r['insumo']=='CAET/CANT']
    assert len(rows)==27
    for celda,valor in [('G58','123'),('F75','7')]:
        r=next(r for r in rows if r['fila_plantilla']==int(celda[1:]))
        assert r['valor_origen']==valor and r['total_host_homologado'] is None
        assert r['certificable'] is False
        p=regla(celda); e={'fuente':'CREDIBANCO','detalle':r}
        assert partidas._inc46(p,e,{})==r['proyeccion_inc021']
    assert next(r for r in rows if r['fila_plantilla']==75)['cantidad_operaciones'] is None


def test_reporte_sin_cant_no_proyecta():
    i=informe();i['insumos'].pop();r=next(r for r in reporte.construir(i)['filas'] if r['fila_plantilla']==58)
    assert r['valor_origen'] is None and r['proyeccion_inc021']['valor_base']=='123'


def test_depo_incompleto_no_suma_parcial():
    i=informe();i['depo_agregados_crudos']=[{'concepto':'017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS','cantidad':2,'valor_total_crudo':'40','valor_intercambio_crudo':'1'}, {'concepto':'017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS','cantidad':1,'valor_total_crudo':None,'valor_intercambio_crudo':'2','nulos_valor_intercambio':1}]
    r=next(r for r in reporte.construir(i)['filas'] if r['insumo']=='DEPO')
    assert r['valor_origen'] is None and r['vl_interc'] is None


@pytest.mark.parametrize('celda,esperado', [('G38','10'),('G39','20'),('G40','30'),('G41','40'),('F50','5'),('G50','0'),('F52','-6'),('G52','0'),('F55','0'),('G55','-7'),('F94','6'),('F95','9')])
def test_carta_12_formulas(celda,esperado):
    rows=[{'B':'     T O T A L E S   A   F A V O R','D':10,'E':20,'F':30,'G':40},
          {'B':'                 VR A CARGO REDEBA','C':-5},
          {'B':'                 A FAVOR OUTCLEAR ','C':-6},
          {'B':'                 VR A CARGO DOC DE','C':7},
          {'B':'                 A FAVOR OUTCLEAR','C':999}]
    rows += [{'B':p+'T O T A L E S   A   C A R G O','D':i,'E':i+1} for i,p in enumerate(('0    ','     ','1    '),1)]
    r=carta.calcular('PM37-'+celda,{},rows)
    assert r.valor==Decimal(esperado) and r.certificado is False
    assert r.formula_excel==regla(celda)['formula_'+celda[0]]


def test_carta_faltante_no_cero():
    with pytest.raises(carta.InsumoPendiente):carta.calcular('PM37-G38',{},[])


def evidencia_l8():
    l3={'estado':'CALCULADO_SIN_ESCALA_HOMOLOGADA','valor':'100'}
    l5={'estado':'CALCULADO_COMPONENTE_G','valor':'500','id_archivo':3}
    f={'id_archivo':3,'fecha_contable':'2026-10-01','checksum_sha256':'abc','valor':'50'}
    ev={'estado':'EVIDENCIA_L6_COINCIDENTE_PENDIENTE_APROBACION','valor':'50','fuente_control':f,'fuente_respaldo':dict(f)}
    ap={'estado':'APROBADA','version':'test','evidencia':'test','moneda':'COP','fuente_l6':'Carta','escala_canje':'1','escala_carta':'1','escala_l6':'1','l6':'999'}
    return l3,l5,ev,ap


def test_l8_usa_evidencia_no_literal():
    l3,l5,ev,ap=evidencia_l8();r=cierre.control_l8_jornada(l3,l5,ev,ap,'2026-10-01')
    assert r['l6']=='50' and r['l8']=='350' and r['certificado'] is False

@pytest.mark.parametrize('caso',['fecha','archivo','hash','escala','estado','importe'])
def test_l8_bloquea_inconsistencia(caso):
    l3,l5,ev,ap=evidencia_l8()
    if caso=='fecha':ev['fuente_control']['fecha_contable']='2026-09-01'
    if caso=='archivo':ev['fuente_control']['id_archivo']=4
    if caso=='hash':ev['fuente_respaldo']['checksum_sha256']='xyz'
    if caso=='escala':ap.pop('escala_l6')
    if caso=='estado':ev['estado']='FUENTE_L6_FALTANTE'
    if caso=='importe':ev['fuente_respaldo']['valor']='51'
    assert cierre.control_l8_jornada(l3,l5,ev,ap,'2026-10-01')['l8'] is None


def test_exportacion_proyeccion_no_es_fg():
    from openpyxl import Workbook, load_workbook
    from io import BytesIO
    from app.services.fase2.exportacion_maestra_v13 import agregar_proyecciones_canje
    r=next(r for r in reporte.construir(informe())['filas'] if r['fila_plantilla']==58)
    p={'cuenta':r['cuenta'],'concepto':r['concepto'],'inc46':r['proyeccion_inc021']}
    w=Workbook();s=w.active;s.title='PLANTILLA (2)'
    agregar_proyecciones_canje(w,{'partidas':[p]})
    assert s['G58'].value is None
    b=BytesIO();w.save(b);b.seek(0)
    out=load_workbook(b,data_only=True)
    try:
        assert out['CANJE INC021']['B2'].value=='G58'
        assert out['CANJE INC021']['F2'].value==123
        assert out['CANJE INC021']['G2'].value==123
        assert out['CANJE INC021']['K2'].value=='NO'
        assert out['PLANTILLA (2)']['G58'].value is None
    finally:out.close();w.close()
