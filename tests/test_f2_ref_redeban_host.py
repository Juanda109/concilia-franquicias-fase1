"""Reglas puras, evidencia exportada y aceptacion QA explicita, sin escrituras."""
import os
import hashlib
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import pytest
from app.services.fase2.integracion_redeban_host_inc68 import (
    HOST_TIPOS, _seleccionar_asociados, proyectar_trazabilidad, leer_host_evidencia,
    diagnosticar_jornada,
)
from app.services.fase2.comparador_redeban_host_inc67 import comparar
from app.services.fase2.repositorio_pmd_inc58 import seleccionar_pmd, validar_integridad, leer_jornada, CAMPOS
from app.services.fase2.trazabilidad_host_f2 import validar_fuente
from test_f2_trazabilidad_host import construir, registro

FECHA = date(2026, 11, 30)
CUENTA = '299095508'
IDS = {'HA22': 4577, 'HA26': 4578, 'HA32': 4579}


def _asociados():
    return [dict(tipo_insumo=t, tipo_archivo=t, id_archivo=a,
                 estado_insumo='PROCESADO', estado_archivo='PROCESADO') for t,a in IDS.items()]


def test_asociados_unicos():
    assert _seleccionar_asociados(_asociados()) == IDS


@pytest.mark.parametrize('campo,valor', [('tipo_archivo','PMD'),('estado_insumo','PENDIENTE'),
    ('estado_archivo','ERROR'),('id_archivo',None),('id_archivo',4578),('id_archivo',0)])
def test_asociado_invalido(campo, valor):
    a = _asociados(); a[0][campo] = valor
    assert _seleccionar_asociados(a) is None


def test_cobertura_incompleta_o_duplicada():
    a = _asociados()
    assert _seleccionar_asociados(a[:2]) is None
    assert _seleccionar_asociados(a + a[:1]) is None


def _evidencias(sin_detalle=(), parcial=(), invalido=()):
    salida = {}
    for t,a in IDS.items():
        m,n,d = construir(t,[registro(t),registro(t,linea=3)],a)
        if t in sin_detalle: d = []
        if t in parcial: d = d[:1]
        if t in invalido: m['vigentes'] = 2
        salida[t] = validar_fuente(t,m,n,d,incluir_filas=True,fecha_movimiento_independiente=True)
    return salida


def test_tres_fuentes_separadas_y_trazables():
    r = proyectar_trazabilidad(FECHA,IDS,_evidencias())
    assert r['estado'] == 'HOST_DISPONIBLE' and r['certificado'] is False
    assert len(r['filas']) == 6
    assert all(f['fecha_movimiento'] == str(FECHA) for f in r['filas'])
    assert {f['id_archivo'] for f in r['filas']} == set(IDS.values())
    assert all(f['clacon']=='PCR' for f in r['filas'] if f['fuente']!='HA32')
    assert all(f['saldo_inicial']=='-3.25' for f in r['filas'] if f['fuente']=='HA32')


def test_historico_no_equivale_a_cero():
    r = proyectar_trazabilidad(FECHA,IDS,_evidencias(sin_detalle=HOST_TIPOS))
    assert r['estado']=='HOST_SIN_DETALLE_HISTORICO' and r['filas']==[]
    assert all(e['normalizados']==2 and e['detalles']==0 for e in r['fuentes'].values())


@pytest.mark.parametrize('kw',[dict(sin_detalle=('HA26',)),dict(parcial=('HA32',)),dict(invalido=('HA22',))])
def test_no_publica_fuentes_parciales(kw):
    r = proyectar_trazabilidad(FECHA,IDS,_evidencias(**kw))
    assert r['estado']=='HOST_TRAZABILIDAD_INCOMPLETA' and r['filas']==[]


def test_rechaza_identidad_de_evidencia():
    e = _evidencias(); e['HA22']['id_archivo']=4578
    with pytest.raises(ValueError): proyectar_trazabilidad(FECHA,IDS,e)


@pytest.mark.parametrize('t',['HA22','HA26','HA32'])
def test_fecha_original_separada_sin_relajar_credibanco(t):
    m,n,d = construir(t,[registro(t),registro(t,linea=3)])
    campo='fecont' if t=='HA32' else 'fecon'
    d[0][campo]='2026-11-27'
    d[0]['campos_origen'][campo.upper()]='2026-11-27'
    assert validar_fuente(t,m,n,d)['estado']=='DETALLE_NO_COINCIDE'
    r = validar_fuente(t,m,n,d,incluir_filas=True,fecha_movimiento_independiente=True)
    assert r['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA'
    assert r['filas'][0]['fecha_movimiento']=='2026-11-27'
    assert {g['fecha_movimiento'] for g in r['grupos']}=={'2026-11-27','2026-11-30'}
    assert r['fecha_contable']==str(FECHA)


@pytest.mark.parametrize('v',[None,'','2026-02-30','20261127','2026-11-27 00:00:00'])
def test_fecha_original_invalida(v):
    m,n,d = construir('HA22',[registro()]);d[0]['fecon']=v
    r=validar_fuente('HA22',m,n,d,fecha_movimiento_independiente=True)
    assert r['estado']=='DETALLE_NO_COINCIDE'
    assert 'FECHA_MOVIMIENTO_INVALIDA' in r['errores'][0]['campos']


def test_fecha_tipificada_distinta_del_origen():
    m,n,d=construir('HA22',[registro()])
    d[0]['fecon']='2026-11-27'
    r=validar_fuente('HA22',m,n,d,fecha_movimiento_independiente=True)
    assert r['estado']=='DETALLE_NO_COINCIDE'
    assert 'FECHA_MOVIMIENTO_ORIGEN_DISTINTA' in r['errores'][0]['campos']


def _pmd():
    return dict(id_archivo=4584,id_referenciado=4584,tipo_archivo='PMD',fecha_contable=FECHA,
                estado_insumo='PROCESADO',estado_archivo='PROCESADO',vigentes=1,
                vigente_del_archivo=1,total_registros=1,checksum_sha256='a'*64)


def test_pmd_vigente_y_ausente():
    assert seleccionar_pmd(FECHA,[_pmd()])==_pmd()
    assert seleccionar_pmd(FECHA,[]) is None
    assert seleccionar_pmd(FECHA,[{**_pmd(),'id_referenciado':None,'id_archivo':None,
                                   'estado_insumo':'PENDIENTE','vigentes':0}]) is None


@pytest.mark.parametrize('campo,valor',[('vigentes',2),('vigente_del_archivo',0),('tipo_archivo','MEP'),
    ('id_referenciado',1),('estado_insumo','PENDIENTE'),('estado_archivo','ERROR'),
    ('fecha_contable',date(2026,11,29)),('checksum_sha256','x'),('total_registros',0)])
def test_pmd_referencia_invalida(campo,valor):
    with pytest.raises(ValueError): seleccionar_pmd(FECHA,[{**_pmd(),campo:valor}])


def test_pmd_expectativas_duplicadas():
    with pytest.raises(ValueError): seleccionar_pmd(FECHA,[_pmd(),_pmd()])


@pytest.mark.parametrize('campo,valor',[('linea_origen',0),('linea_origen',None),('id_archivo',1),
                                        ('fecha_contable',date(2026,11,29))])
def test_pmd_detalle_invalido(campo,valor):
    fila=dict(id_archivo=4584,linea_origen=3,fecha_contable=FECHA)
    assert validar_integridad(5160,FECHA,[_pmd()],[fila])
    with pytest.raises(ValueError): validar_integridad(5160,FECHA,[_pmd()],[{**fila,campo:valor}])


def test_pmd_cobertura_y_linea_duplicada():
    f=dict(id_archivo=4584,linea_origen=3,fecha_contable=FECHA)
    a={**_pmd(),'total_registros':2}
    with pytest.raises(ValueError,match='Cobertura'): validar_integridad(5160,FECHA,[a],[f])
    with pytest.raises(ValueError,match='duplicada'): validar_integridad(5160,FECHA,[a],[f,f])


def _comparar(*,r=None,h=None,cat=None,hom=None,fechas=None,clases=None):
    r=[dict(cuenta=CUENTA,estado='CALCULO_DIAGNOSTICO',fila_excel=8,importe='10.25')] if r is None else r
    h=[dict(cuenta=CUENTA,centro='17.',fuente='HA22',id_archivo=4577,linea=2,
            fecha_contable=str(FECHA),fecha_movimiento='2026-11-27',clacon='PCR',numas='1',numap='2',
            debe='10.25',haber='0',sintetico=False)] if h is None else h
    cat={CUENTA:dict(regla_consulta='ANTERIOR_RANGO',centro='0017',fuente_host='HA22')} if cat is None else cat
    hom={CUENTA:dict(franquicia_relacionada='REDEBAN',estado_homologacion='HOMOLOGADA_MONETARIA')} if hom is None else hom
    return comparar(cat,hom,r,h,FECHA,reglas_fecha_validadas={CUENTA:{'2026-11-27'}} if fechas is None else fechas,
                    signo_host={CUENTA:'DEBE_MENOS_HABER'},clases_host={CUENTA:{'PCR'}} if clases is None else clases,
                    exigir_trazabilidad=True)['cuentas'][0]


def _host():
    return dict(cuenta=CUENTA,centro='17.',fuente='HA22',id_archivo=4577,linea=2,
                fecha_contable=str(FECHA),fecha_movimiento='2026-11-27',clacon='PCR',numas='1',numap='2',
                debe='10.25',haber='0',sintetico=False)


def test_fecha_original_y_decimal_con_autorizaciones_explicitas():
    r=_comparar();assert r['estado']=='CONCILIACION_DIAGNOSTICA' and r['diferencia']=='0.00'
    assert r['host_origen'][0]['fecha_movimiento']=='2026-11-27'
    assert r['certificado'] is False
    assert _comparar(fechas={CUENTA:{str(FECHA)}})['estado']=='PENDIENTE_REGLA_FECHA'


@pytest.mark.parametrize('estado,importe',[('PARTIDA_MANUAL_NO_HOMOLOGADA',None),
    ('FORMULA_EXCEPCIONAL_PENDIENTE',None),('OPERANDOS_NO_RESUELTOS',None),('CALCULO_DIAGNOSTICO',None)])
def test_no_suma_redeban_parcial(estado,importe):
    r=[dict(cuenta=CUENTA,estado='CALCULO_DIAGNOSTICO',fila_excel=8,importe='10.25'),
       dict(cuenta=CUENTA,estado=estado,fila_excel=9,importe=importe)]
    x=_comparar(r=r);assert x['estado']=='PENDIENTE_OPERANDOS_REDEBAN' and x['diferencia'] is None


@pytest.mark.parametrize('campo,valor,estado',[('clacon','CCN','PENDIENTE_CLASE_HOST'),
    ('clacon',None,'PENDIENTE_TRAZABILIDAD_HOST'),('numas',None,'PENDIENTE_TRAZABILIDAD_HOST'),
    ('numap',None,'PENDIENTE_TRAZABILIDAD_HOST'),('id_archivo',None,'PENDIENTE_TRAZABILIDAD_HOST'),
    ('linea',0,'PENDIENTE_TRAZABILIDAD_HOST'),('fecha_contable','2026-11-29','PENDIENTE_TRAZABILIDAD_HOST'),
    ('fuente','HA26','PENDIENTE_FUENTE_HOST'),('fuente','HA32','PENDIENTE_FUENTE_HOST'),
    ('sintetico',True,'SOLO_PRUEBA_SINTETICA')])
def test_bloqueos_host(campo,valor,estado):
    x=_comparar(h=[{**_host(),campo:valor}]);assert x['estado']==estado and x['diferencia'] is None


def test_cuenta_compartida_y_clase_no_aprobada():
    h={CUENTA:dict(franquicia_relacionada='REDEBAN|VISA',estado_homologacion='HOMOLOGADA_MONETARIA')}
    assert _comparar(hom=h)['estado']=='PENDIENTE_SEGREGACION_FRANQUICIA'
    assert _comparar(clases={})['estado']=='PENDIENTE_CLASE_HOST'
    assert _comparar(clases={CUENTA:'PCR'})['estado']=='PENDIENTE_CLASE_HOST'


def test_no_duplica_host_o_filas_redeban():
    assert _comparar(h=[_host(),_host()])['estado']=='HOST_LINEA_DUPLICADA'
    f=dict(cuenta=CUENTA,estado='CALCULO_DIAGNOSTICO',fila_excel=8,importe='10.25')
    with pytest.raises(ValueError,match='duplicada'): _comparar(r=[f,f])


def _qa():
    if os.environ.get('CONCILIA_REDEBAN_HOST_QA')!='1':
        pytest.skip('Activar CONCILIA_REDEBAN_HOST_QA=1')
    assert os.environ.get('DB_NAME')=='concilia_test'
    from app.repositories.database import connection
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute('SELECT current_database()')
        assert cur.fetchone()[0]=='concilia_test'
    return connection


def test_qa_redeban_host_cobertura():
    _qa()
    e=leer_host_evidencia(5160)
    assert e['estado']=='HOST_DISPONIBLE',e['fuentes']
    assert {t:e['fuentes'][t]['filas_coincidentes'] for t in IDS}=={'HA22':12,'HA26':1,'HA32':2257}
    assert {t:e['fuentes'][t]['id_archivo'] for t in IDS}==IDS
    assert len(e['filas'])==2270 and e['certificado'] is False
    h=leer_host_evidencia(5159)
    assert h['estado']=='HOST_SIN_DETALLE_HISTORICO' and h['filas']==[],h['fuentes']
    assert all(x['normalizados']==8 and x['detalles']==0 for x in h['fuentes'].values())
    assert leer_host_evidencia(5061)['estado']=='HOST_PENDIENTE'
    print('HOST: 5160=2270 filas; 5159=historico sin detalle; 5061=pendiente')


def test_qa_pmd_cobertura_14():
    _qa()
    esperado={5160:(4584,1),5159:(4571,4),5066:(4480,29),5065:(4470,29),5064:(4458,29),
              5063:(4443,29),3836:(3458,4),2590:(2213,4),2060:(4434,4),1377:(1144,6),
              2637:(2266,4),2638:(2277,4),2639:(2288,4),3975:(3484,4)}
    for j,(a,n) in esperado.items():
        filas=leer_jornada(j)
        assert len(filas)==n and {f['id_archivo'] for f in filas}=={a},j
    assert leer_jornada(3976)==[]
    print('PMD: 14 archivos; 155 filas; jornada 3976 sin PMD')


@pytest.mark.parametrize('jornada,archivo',[(5160,4584),(5159,4571)])
def test_qa_pmd_original(jornada,archivo):
    connection=_qa()
    from app.parsers.pmd import PMDParser
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute('SELECT nombre_archivo,ruta_archivo,checksum_sha256 FROM public.con_archivo_carga WHERE id_archivo=%s',(archivo,))
        nombre,ruta,sha=cur.fetchone()
    assert nombre and Path(nombre).name==nombre and '/' not in nombre and '\\' not in nombre
    datos=Path(ruta).read_bytes()
    esperada={4584:'59e06de4ae09cec35f6d96d28d4440e1959415cf74edb7be515d2f537518eff2',
              4571:'09121111e5dfb01b8d4058124b7deb7f0070bb3ffd83ba1345fbd3d10c748f13'}[archivo]
    assert hashlib.sha256(datos).hexdigest()==sha.lower().strip()==esperada
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/nombre;p.write_bytes(datos)
        resultado=PMDParser().parse(p)
    assert not resultado.errors, f'Original {nombre} no compatible con contrato PMD F1; revisar formato y parser'
    pg=leer_jornada(jornada)
    assert len(pg)==len(resultado.records) and {x['id_archivo'] for x in pg}=={archivo}
    por={x['numero_linea']:x for x in pg}
    for r in resultado.records:
        f=por[r['numero_linea']]
        assert all(f[k]==r[k] for k in ('PRODUCTO_SERVICIO','NIVEL','ES_CONTROL',*CAMPOS)),r['numero_linea']
    print('PMD ORIGINAL:',jornada,archivo,len(pg),'filas; formato:',Path(nombre).suffix)


def test_qa_5160_diagnostico_inc68():
    _qa()
    p=os.environ.get('INC64_PLANTILLA_REGLAS')
    assert p and Path(p).is_file(), 'Configurar plantilla de reglas Redeban acreditada'
    assert hashlib.sha256(Path(p).read_bytes()).hexdigest()=='808b6022b3f5e62b00b7db765a45e59e38973c68321821614c7ba0e2d71920a0'
    r=diagnosticar_jornada(5160)
    assert r['certificado'] is False and r['diferencias_calculadas']==0
    assert r['host_ha32_excluido_de_suma']==2257
    assert len(r['cuentas'])==19 and all(x['diferencia'] is None for x in r['cuentas'])
    print('INC68: 19 cuentas; 0 diferencias autorizadas; HA32 excluido: 2257')
