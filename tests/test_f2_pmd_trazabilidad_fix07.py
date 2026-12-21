"""FIX07 regression: exact PMD measures, literal rules and read-only QA."""
import hashlib
import os
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from app.services.fase2.catalogo_redeban_versionado import CATALOGO, VERSION_FUENTE, leer_catalogo_json
from app.services.fase2.cantidades_redeban_inc61 import comparar_cantidad
from app.services.fase2.excepcionales_redeban_inc65 import evaluar
from app.services.fase2.excepciones_estructura_inc60 import clasificar
from app.services.fase2.integracion_excepcionales_inc65 import COLUMNAS_PMD, aplicar_excepcionales
from app.services.fase2.integracion_redeban_inc64 import adjuntar_diagnostico
from app.services.fase2.contrato_maestro_inc39 import COLUMNAS
from app.services.fase2.motor_pmd_inc58 import buscar_nivel, diagnosticar_validador
from app.services.fase2.proyeccion_estructura_inc60 import proyectar_estructura
from app.services.fase2.repositorio_pmd_inc58 import CAMPOS, normalizar
from app.services.fase2.trazabilidad_pmd_fix07 import cobertura, preparar, trazar

J = 5160
F = '2026-11-30'
C = '196095001828'


def fila(nivel='1.1.1', **kw):
    r = dict.fromkeys(CAMPOS, Decimal('0'))
    r.update(NIVEL=nivel, ES_CONTROL=False, PRODUCTO_SERVICIO='PRUEBA PMD',
             id_archivo=4584, numero_linea=3, id_jornada=J, fecha_contable=F,
             checksum_sha256='a'*64, total_registros_declarados=1,
             DEBITO_VALOR=Decimal('100.25'), CREDITO_VALOR=Decimal('20.10'),
             DEBITO_CANTIDAD=Decimal('5'), CREDITO_CANTIDAD=Decimal('2'))
    r.update(kw)
    return r


def regla(n=8, nivel='1.1.1', categoria='A', indices=(3,8), cuenta=C):
    return dict(fila_excel=n, codigo_operacion=nivel, cuenta_contable=cuenta,
                categoria=categoria, tipo_operacion=categoria, centro_costos=17,
                referencia_contable_formula='=+$M$2',
                debito_formula=f'=+IFERROR(VLOOKUP($F{n},PMD!$C:$N,{indices[0]},0),0)',
                credito_formula=f'=+IFERROR(VLOOKUP($F{n},PMD!$C:$N,{indices[1]},0),0)*-1',
                neto_formula=f'=+N{n}+O{n}',
                cantidad_debito_formula=f'=IFERROR(VLOOKUP(F{n},PMD!$C:$N,2,0),0)',
                cantidad_credito_formula=f'=IFERROR(VLOOKUP(F{n},PMD!$C:$N,7,0),0)')


def catalogo(*reglas):
    return dict(version_catalogo='prueba', registros=list(reglas), certificado=False)


def control(fs, cat=None):
    cat = cat or catalogo(regla())
    p = proyectar_estructura(cat, fs, J)
    return dict(cobertura=cobertura(fs,J), trazabilidad=trazar(cat,p,fs), certificado=False)


@pytest.mark.parametrize('medida', ['DEBITO_NETO','CREDITO_NETO','TOTAL'])
def test_validador_no_declara_recuperado_con_nulo(medida):
    f=fila(**{medida:None})
    assert diagnosticar_validador([f],f['NIVEL'])['estado']=='MEDIDAS_INCOMPLETAS'


@pytest.mark.parametrize('v', [-1, '1.5', True, 1.0, 'NaN', 'Infinity', 'X'])
def test_cantidad_invalida_no_es_importe(v):
    f=fila(DEBITO_CANTIDAD=v)
    with pytest.raises(ValueError):buscar_nivel([f],f['NIVEL'],'DEBITO_CANTIDAD')
    r=comparar_cantidad(regla(),f,'DEBITO')
    assert r['estado']=='CANTIDAD_PMD_INVALIDA' and r['cantidad_plantilla'] is None
    assert r['cantidad_pmd'] is None and r['certificado'] is False


@pytest.mark.parametrize('campo,v', [('producto_servicio',''),('nivel','1.A'),('es_control',True),('es_control',1),('debito_cantidad',Decimal('1.5')),('credito_valor',float('nan'))])
def test_repositorio_normalizacion_rechaza_dato_incompatible(campo,v):
    f=dict.fromkeys([k.lower() for k in CAMPOS],Decimal('0'))
    f.update(id_archivo=4584,linea_origen=3,producto_servicio='PRUEBA',nivel='1.1.1',es_control=False)
    f[campo]=v
    with pytest.raises(ValueError):normalizar(f)


@pytest.mark.parametrize('campo,v', [('debito_formula','=IFERROR(VLOOKUP(F9,PMD!$C:$N,3,0),0)'),
    ('debito_formula','=IFERROR(VLOOKUP(F8,PMD!$C:$N,3,1),0)'),
    ('debito_formula','=IFERROR(VLOOKUP(F8,PMD!$C:$N,3,0),0)*2'),
    ('credito_formula','=IFERROR(VLOOKUP(F8,PMD!$C:$N,8,0),0)'),
    ('credito_formula','=IFERROR(VLOOKUP(F8,PMD!$C:$N,8,0),0)*-1+100'),
    ('neto_formula','=N8-O8')])
def test_formula_literal_alterada_no_calcula(campo,v):
    r=regla();r[campo]=v
    assert clasificar(r)['estado']=='FORMULA_EXCEPCIONAL_PENDIENTE'
    p=proyectar_estructura(catalogo(r),[fila()],J)['filas'][0]
    assert p['neto_diagnostico'] is None


def test_excepcion_no_se_rehabilita_por_numero():
    from app.services.fase2.excepcionales_redeban_inc65 import INDICES
    rs=[regla(n,indices=ids) for n,ids in INDICES.items()]
    rs[0]['debito_formula']+='*2'
    p=aplicar_excepcionales(proyectar_estructura(catalogo(*rs),[fila()],J),[fila()])
    assert p['filas'][0]['neto_diagnostico'] is None
    assert p['inc65_excepcionales'][0]['estado']=='FORMULA_EXCEPCIONAL_ALTERADA'


def test_excepcion_rechaza_float():
    row=['1.1.1']+[0]*11;row[3]=1.25
    with pytest.raises(ValueError):evaluar(1371,'1.1.1',C,'sha',[row])


def test_inc64_admite_valor_ausente_sin_importe():
    p=proyectar_estructura(catalogo(regla()),[fila(DEBITO_VALOR=None)],J)
    r=adjuntar_diagnostico(dict(id_jornada=J,columnas=list(COLUMNAS),certificado=False),p)
    d=r['diagnostico_redeban_inc64']['detalle'][0]
    assert d['estado']=='VALOR_AUSENTE' and d['neto_diagnostico'] is None


@pytest.mark.parametrize('campo,v',[('id_jornada',5159),('fecha_contable',None),('checksum_sha256','x'),
     ('total_registros_declarados',2),('total_registros_declarados',True),('numero_linea',0),('ES_CONTROL',None),('id_archivo',True)])
def test_cobertura_rechaza_identidad(campo,v):
    with pytest.raises(ValueError):cobertura([fila(**{campo:v})],J)


def test_cobertura_no_confunde_ausencia_y_legacy():
    assert cobertura([],J)['estado']=='SIN_PMD'
    f=fila()
    for k in ('id_jornada','fecha_contable','checksum_sha256','total_registros_declarados'):f.pop(k)
    assert cobertura([f],J)['completa'] is False
    assert cobertura([fila()],J)['completa'] is True


def test_traza_excluye_control_y_no_elige_duplicado():
    fs=[fila(),fila(numero_linea=4,ES_CONTROL=True,PRODUCTO_SERVICIO='TOTAL PRODUCTOS PMD',DEBITO_VALOR=Decimal('999'))]
    for f in fs:f['total_registros_declarados']=2
    c=control(fs);r=c['trazabilidad']['detalle'][0]
    assert c['cobertura']['controles']==1 and r['neto']=='80.15'
    assert r['origenes'][0]['linea']==3 and len(r['origenes'])==1
    fs[1]['ES_CONTROL']=False
    r=control(fs)['trazabilidad']['detalle'][0]
    assert len(r['origenes'])==2 and r['neto'] is None and all(o['valor'] is None for o in r['operandos'])


def test_traza_medidas_abc_y_reuso():
    cat=catalogo(regla(),regla(9,categoria='B',indices=(4,9)),regla(10,categoria='C',indices=(5,10)))
    t=control([fila()],cat)['trazabilidad'];rs=t['detalle']
    assert [[o['indice'] for o in r['operandos']] for r in rs]==[[3,8],[4,9],[5,10]]
    assert not t['operandos_reutilizados']
    assert [r['cantidades'][0]['cantidad_pmd'] for r in rs]==['5']*3
    cat['registros'].append(regla(11,cuenta='299095508'))
    t=control([fila()],cat)['trazabilidad']
    assert t['operandos_reutilizados']==[dict(nivel='1.1.1',indice=i,filas=[8,11]) for i in (3,8)]


def test_traza_rechaza_neto_inyectado():
    cat=catalogo(regla());fs=[fila()];p=proyectar_estructura(cat,fs,J)
    p['filas'][0]['neto_diagnostico']='0'
    with pytest.raises(ValueError):trazar(cat,p,fs)


def test_v12_rechaza_fecha_ajena():
    c=control([fila()])
    with pytest.raises(ValueError):preparar(c,J,'2026-11-29')
    c['trazabilidad']['detalle'][0]['origenes'][0]['id_archivo']=123
    with pytest.raises(ValueError):preparar(c,J,F)


def test_modelo_y_excel_traza_sin_imputar():
    from test_exportacion_maestra_fix03 import datos,evidencia
    from app.services.fase2.partidas_maestra_fix05 import construir
    from app.services.fase2.exportacion_maestra_v13 import generar
    d=datos();pmd=control([fila()]);d['evidencia_v12']['pmd_fix07']=pmd
    c=next(c for c in d['cuentas'] if c['cuenta']==C)
    c['evidencia_origen_v12']=[evidencia('REDEBAN_INC64',fila_excel=8,codigo_operacion='1.1.1',categoria='A',neto_diagnostico='80.15',estado='CALCULO_DIAGNOSTICO')]
    m=construir(d)
    assert len(m['partidas'])==43 and len(m['resumen'])==29
    assert m['pmd_fix07']==pmd
    assert next(c for c in m['resumen'] if c['cuenta']==C)['pmd_neto_parcial']=='80.15'
    w=load_workbook(BytesIO(generar(d)))
    try:
        assert w['PMD TRAZA'].max_row==3
        assert w['PMD TRAZA']['M2'].value=='100.25' and w['PMD TRAZA']['M3'].value=='20.10'
        assert all(c.data_type!='f' for row in w['PMD TRAZA'] for c in row)
        assert w.active['F134'].data_type=='f' and w.active['G211'].data_type=='f'
    finally:w.close()
    d['evidencia_v12']['pmd_fix07']['cobertura']['completa']=False
    assert next(c for c in construir(d)['resumen'] if c['cuenta']==C)['pmd_neto_parcial'] is None
    c['evidencia_origen_v12'][0]['detalle']['neto_diagnostico']='999'
    with pytest.raises(ValueError):construir(d)


def test_excel_real_3244_reglas_582_calculos():
    ruta=os.getenv('INC64_PLANTILLA_REGLAS')
    assert ruta and Path(ruta).is_file(), 'Referencia Redeban obligatoria'
    p=Path(ruta);assert hashlib.sha256(p.read_bytes()).hexdigest()==VERSION_FUENTE
    cat=leer_catalogo_json(CATALOGO.resolve())
    assert Counter(clasificar(r)['estado'] for r in cat['registros'])=={
        'FORMULA_ESTANDAR':3234,'FORMULA_EXCEPCIONAL_PENDIENTE':4,'PARTIDA_MANUAL_NO_HOMOLOGADA':6}
    w=load_workbook(p,read_only=True,data_only=True)
    try:
        s=w['PMD'];s.reset_dimensions();fs=[]
        for i,row in enumerate(s.iter_rows(values_only=True),1):
            if i<4 or len(row)<3 or not row[1] or row[2] is None:continue
            f=dict(zip(COLUMNAS_PMD,row[2:14]));f.update(id_archivo=1,numero_linea=i,PRODUCTO_SERVICIO=str(row[1]).strip(),NIVEL=str(row[2]).strip(),ES_CONTROL=str(row[1]).strip().upper().startswith('TOTAL PRODUCTOS PMD'))
            for k in COLUMNAS_PMD[1:]:
                if f[k] is not None:f[k]=Decimal(str(f[k]))
            fs.append(f)
        assert len(fs)==312 and sum(f['ES_CONTROL'] for f in fs)==1
        t=trazar(cat,aplicar_excepcionales(proyectar_estructura(cat,fs,J),fs),fs)
        assert t['cantidad_reglas']==3244 and t['estados']=={'CALCULO_DIAGNOSTICO':582,'OPERANDOS_NO_RESUELTOS':2656,'PARTIDA_MANUAL_NO_HOMOLOGADA':6}
        assert not t['operandos_reutilizados']
        assert Counter(q['estado'] for r in t['detalle'] for q in r['cantidades'])=={'CANTIDAD_PMD':1140,'CANTIDAD_FIJA_DIFERENTE':14,'CANTIDAD_FIJA_COINCIDENTE':10}
        s=w['ESTRUCTURA'];s.reset_dimensions()
        cache=dict(enumerate(s.iter_rows(min_col=14,max_col=16,values_only=True),1))
        for r in t['detalle']:
            assert [Decimal(str(v)) for v in cache[r['fila_excel']]]==[Decimal(r['operandos'][0]['valor']),-Decimal(r['operandos'][1]['valor']),Decimal(r['neto'])]
        print('RED EXCEL: 312 filas; 582 reglas N/O/P; 14 cantidades fijas diferentes; no es jornada QA')
    finally:w.close()


@pytest.mark.parametrize('jornada,archivo,n',[(5159,4571,4),(5160,4584,1)])
def test_qa_fix07_pmd_api_exportacion(jornada,archivo,n):
    if os.getenv('CONCILIA_PMD_FIX07_QA')!='1':pytest.skip('Activar CONCILIA_PMD_FIX07_QA=1')
    from fastapi.testclient import TestClient
    from app.main import app
    from app.repositories.database import connection
    from app.services.fase2.repositorio_pmd_inc58 import leer_jornada
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SELECT current_database(),current_setting(\'transaction_read_only\')')
        assert cur.fetchone()==('concilia_test','on')
    fs=leer_jornada(jornada);cov=cobertura(fs,jornada)
    assert cov['completa'] is True and cov['id_archivo']==archivo and cov['persistidos']==cov['declarados']==n
    assert cov['cobertura_original'] is False and cov['certificado'] is False
    with TestClient(app,client=('127.0.0.1',50000)) as cli:
        ruta=f'/api/v1/jornadas/{jornada}'
        r=cli.get(ruta+'/conciliacion-v11');assert r.status_code==200,r.text[:1000]
        d=r.json();m=d['plantilla_fix05'];p=m['pmd_fix07']
        assert p==d['evidencia_v12']['pmd_fix07'] and p['cobertura']==cov
        t=p['trazabilidad'];assert t['cantidad_reglas']==3244 and not t['operandos_reutilizados']
        assert t['version_catalogo']==VERSION_FUENTE
        assert len(m['resumen'])==29 and len(m['partidas'])==43
        assert m['redeban_inc68']['diferencias_calculadas']==0
        assert d['certificado'] is m['certificado'] is p['certificado'] is False
        x=cli.get(ruta+'/plantilla-maestra.xlsx');assert x.status_code==200,x.text[:1000] if x.status_code!=200 else ''
        w=load_workbook(BytesIO(x.content))
        try:
            assert dict(list(w['PMD COBERTURA'].values)[1:])['persistidos']==n
            assert w['PMD TRAZA'].max_row==1+sum(len(r['origenes'])*2 for r in t['detalle'])
            assert not any(c.data_type=='f' for row in w['PMD TRAZA'] for c in row)
            assert w.active['G211'].data_type=='f'
        finally:w.close()
        print('FIX07 PMD',jornada,archivo,n,'registros; reglas con candidatos:',t['reglas_con_candidatos'])


@pytest.mark.parametrize('campo,v',[('valor','999'),('medida','TOTAL'),('signo',-1),('indice',12)])
def test_modelo_rechaza_operando_alterado(campo,v):
    c=control([fila()]);c['trazabilidad']['detalle'][0]['operandos'][0][campo]=v
    with pytest.raises(ValueError):preparar(c,J,F)
