"""DEPO INC021: real functions, original QA file and optional PostgreSQL acceptance."""
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import os
from zipfile import ZipFile
import pytest
from app.services.fase2 import clasificacion_depo_integral as d

FECHA='2026-11-30'
ARCHIVO=4583
SHA_DEPO='31e1e83d4f7105485fb3682002d7a3627823b65784038ff779dcf81c5142c898'
SHA_ZIPS={'bb8005434e4a8e6e31d784e458907470d49a8df72f0279f00b6c93cc338d05b4',
          '057f189cb096f87fd05a35a1ae858da05429586e08e7c2c86b7037ad554837cd'}


def fila(n=1, **kw):
    return dict(dict(id_archivo=ARCHIVO, linea_origen=n, fecha_contable=FECHA,
        tipo_movimiento='06',cod_oficina='0017',indicador_cash_back='000',
        marca_amex=False,amex_nacional=None,valor_total='100',
        valor_intercambio_2='90',tasa_de_intercambio=Decimal('10')),**kw)


def td(*filas):
    return d.reconstruir_td_inc021(filas,ARCHIVO,FECHA)


def grupos(r,f):
    return {g['concepto']:(g['cantidad'],Decimal(g['valor'])) for g in r['familias'][f]['grupos']}


def host(debe='100',haber='12',estado='NETO_DIAGNOSTICO_NO_HOMOLOGADO'):
    return dict(estado=estado,debe=debe,haber=haber,certificado=False)


def reglas(r, h=None):
    return {(x['celda'],x['fuente_host']):x for x in d.proyectar_inc021(r,h or {})['reglas']}


def valor(r,celda,fuente=None):
    v=r[(celda,fuente)]['valor_literal']
    return Decimal(v) if v is not None else None


def test_once_destinos_y_fuentes_separadas():
    r=reglas(td(fila()))
    assert len(r)==23 and {k[0] for k in r}==set(d.REGLAS_INC021)
    assert all(x['valor_contable'] is None and x['certificado'] is False for x in r.values())
    assert valor(r,'G100','HA32') is None


def test_as4_se_calcula_antes_de_agrupar():
    r=td(fila(),fila(2,valor_intercambio_2='110',tasa_de_intercambio=Decimal('-10')))
    assert grupos(r,'DE')[d.TII_NAL]==(2,Decimal(0))
    assert valor(reglas(r),'F112')==0


def test_errores_as4_no_se_cancelan():
    r=td(fila(tasa_de_intercambio=Decimal('11')),fila(2,tasa_de_intercambio=Decimal('9')))
    assert r['controles']['as4_inconsistentes']==2
    assert valor(reglas(r),'F112') is None
    assert grupos(r,'AB')[d.NAL]==(2,Decimal(200))


@pytest.mark.parametrize('v',[None,'','X','-1','1.5','1234567890',True,1.0])
def test_as4_operando_invalido_no_es_cero(v):
    r=td(fila(valor_intercambio_2=v))
    assert r['controles']['as4_no_validables']==1
    assert valor(reglas(r),'F112') is None


def test_reversion_26_invierte_signo_y_f101_resta_f105():
    r=td(fila(tipo_movimiento='26',tasa_de_intercambio=Decimal('-10')))
    assert grupos(r,'AB')[d.REV_NAL]==(1,Decimal(100))
    assert grupos(r,'DE')[d.TII_NAL]==(1,Decimal(-10))
    rr=reglas(r,{'196095001838':{'HA32':host(haber='12')}})
    assert valor(rr,'F105','HA32')==88 and valor(rr,'F101','HA32')==12


def test_0090_internacional_cero_explicito():
    r=td(fila(cod_oficina='0090',valor_intercambio_2='100',tasa_de_intercambio=Decimal(0)))
    assert grupos(r,'AB')[d.INT]==(1,Decimal(100))
    assert valor(reglas(r),'F113')==0
    assert valor(reglas(r),'F112') is None


@pytest.mark.parametrize('cnb',sorted(d.CNB))
def test_cnb_no_entra_en_depositos(cnb):
    r=td(fila(indicador_cash_back=cnb))
    assert grupos(r,'AB')=={'017-OP CNBS':(1,Decimal(100))}


@pytest.mark.parametrize('marca,amex',[(True,None),(None,None),(False,'AMEX NACIONAL')])
def test_amex_no_homologado_bloquea_familias(marca,amex):
    r=td(fila(marca_amex=marca,amex_nacional=amex),fila(2))
    assert r['controles']['amex_pendientes']==1
    rr=reglas(r,{'196095001838':{'HA32':host()}})
    assert valor(rr,'G103','HA32') is None and valor(rr,'F112') is None


def test_atm_tarifa_literal_no_etiqueta():
    r=td(fila(tipo_movimiento='02'),fila(2,tipo_movimiento='42'),fila(3,tipo_movimiento='02',cod_oficina='0090'))
    rr=reglas(r)
    assert valor(rr,'G108')==100
    assert valor(rr,'G116')==14920
    assert rr[('G116',None)]['tarifa_aprobada'] is False
    assert rr[('G116',None)]['valor_contable'] is None


@pytest.mark.parametrize('filas',[(fila(),fila()),(fila(fecha_contable='2026-11-29'),),(fila(tipo_movimiento='05'),),()])
def test_poblacion_no_valida_bloquea(filas):
    r=td(*filas)
    assert all(x['bloqueos'] for x in r['familias'].values())


def test_host_debe_no_neto_y_no_mezcla_fuentes():
    r=td(fila())
    rr=reglas(r,{'196095001838':{'HA22':host('30','40'), 'HA32':host('100','50')}})
    assert valor(rr,'G100','HA22')==30 and valor(rr,'G100','HA32')==100
    assert valor(rr,'G103','HA22')==70 and valor(rr,'G103','HA32')==0
    assert valor(rr,'G103','HA26') is None
    assert valor(rr,'F105','HA32') is None # F1 no acredita ausencia de reversiones.


def test_host_ambiguo_no_calcula():
    rr=reglas(td(fila()),{'196095001838':{'HA32':host(estado='MULTIPLES_CENTROS_NO_HOMOLOGADOS')}})
    assert valor(rr,'G100','HA32') is None and valor(rr,'G103','HA32') is None


def original():
    ruta=os.getenv('CONCILIA_CREDIBANCO_5160_ZIP')
    if not ruta:
        pytest.skip('Configurar CONCILIA_CREDIBANCO_5160_ZIP')
    p=Path(ruta)
    assert hashlib.sha256(p.read_bytes()).hexdigest() in SHA_ZIPS
    with ZipFile(p) as z:
        m=json.loads(z.read('manifest.json'))
        f=next(x for x in m['fuentes'] if x['tipo_insumo']=='DEPO')
        assert m['jornada']==5160 and f['id_archivo']==ARCHIVO and f['sha256']==SHA_DEPO
        b=z.read(f['ruta_zip'])
    assert hashlib.sha256(b).hexdigest()==SHA_DEPO
    filas=[]
    for n,l in enumerate(b.decode('ascii').splitlines(),1):
        assert len(l)==282 and l[:2]=='06' and l[58:60]!='03'
        total=l[122:131]; segundo=l[245:254]
        filas.append(fila(n,tipo_movimiento=l[:2],cod_oficina=l[51:55],indicador_cash_back=l[264:267],
                          valor_total=total,valor_intercambio_2=segundo,tasa_de_intercambio=Decimal(total)-Decimal(segundo)))
    return d.reconstruir_td_inc021(filas,ARCHIVO,FECHA)


def test_original_5160_poblaciones_y_medidas():
    r=original()
    assert r['controles']['registros']==178
    assert grupos(r,'AB')=={d.NAL:(153,Decimal('7605183038')),d.INT:(25,Decimal('1240980277'))}
    assert grupos(r,'DE')[d.TII_NAL][1]==Decimal('96483734')
    assert grupos(r,'DE')[d.TII_INT]==(25,Decimal(0))
    assert all(not f['bloqueos'] for f in r['familias'].values())


def test_qa_5160_original_postgresql_reporte():
    if os.getenv('CONCILIA_DEPO_INC021_QA')!='1':
        pytest.skip('Activar CONCILIA_DEPO_INC021_QA=1')
    from app.repositories.database import connection
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    from app.services.fase2.reporte_credibanco_productivo import construir
    assert os.getenv('DB_NAME')=='concilia_test'
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute('SELECT current_database()')
        assert cur.fetchone()[0]=='concilia_test'
    ref=original()
    cierre=ejecutar(5160)
    real=cierre['depo_inc021']
    # Compare the entire prior literal contract and independently require the new control.
    control = real['control_cobertura_persistida']
    assert control == cierre['control_cobertura_depo']
    assert control['completa'] is True
    assert control['declarados'] == control['registros_detalle'] == control['registros_agregados'] == ref['controles']['registros']
    assert {k:v for k,v in real.items() if k!='control_cobertura_persistida'}==ref, 'Diferencia de poblacion, clasificacion o AS4 entre original y PostgreSQL'
    reporte=construir(cierre)
    rr={(x['celda'],x['fuente_host']):x for x in reporte['depo_inc021']['reglas']}
    assert valor(rr,'G100','HA32')==Decimal('7605183038')
    assert valor(rr,'G103','HA32')==valor(rr,'G104','HA32')==0
    assert valor(rr,'F112')==Decimal('96483734') and valor(rr,'F113')==0
    assert all(x['valor_contable'] is None and x['certificado'] is False for x in rr.values())
    assert reporte['certificado'] is False
    from fastapi.testclient import TestClient
    from app.main import app
    cliente=TestClient(app, client=('127.0.0.1',50000))
    try:
        respuesta=cliente.get('/api/v1/jornadas/5160/conciliacion-v11')
        assert respuesta.status_code==200,respuesta.text[:1000]
        data=respuesta.json()
    finally:
        cliente.close()
    assert data['evidencia_v12']['depo_inc021']==reporte['depo_inc021']
    assert len(data['cuentas'])==29 and data['certificado'] is False
    assert len(data['plantilla_fix05']['partidas'])==43
    print('DEPO 5160: 178 registros; G100=7605183038; G103=G104=0; F112=96483734; F113=0; certificado=False')


def test_reporte_real_propaga_sin_imputar():
    from app.services.fase2.reporte_credibanco_productivo import construir
    informe=dict(id_jornada=5160,fecha_contable=FECHA,certificado=False,depo_inc021=td(fila()),
        host_por_cuenta_y_fuente=[dict(cuenta='196095001838',fuente='HA32',centro='0017',
            debe='100',haber='20',cantidad=1,fechas=[FECHA],archivos=[1],sinteticos=0,
            estado='PENDIENTE_HOMOLOGACION_NATURALEZA_Y_FUENTE')])
    r=construir(informe)
    assert r['depo_inc021']['id_jornada']==5160
    rr={(x['celda'],x['fuente_host']):x for x in r['depo_inc021']['reglas']}
    assert valor(rr,'G100','HA32')==100 and valor(rr,'G103','HA32')==0
    assert all(x['total_host_homologado'] is None and x['diferencia_homologada'] is None for x in r['filas'])


def test_evidencia_v12_no_modifica_partidas_ni_cuentas():
    from app.services.fase2.evidencia_v12 import integrar
    b=dict(id_jornada=5160,fecha_contable=FECHA,certificado=False,
           cuentas=[dict(cuenta=str(i),diferencia_original=None) for i in range(29)])
    c=dict(id_jornada=5160,fecha_contable=FECHA,certificado=False,filas=[],
           depo_inc021=dict(d.proyectar_inc021(td(fila()),{}),id_jornada=5160))
    red=dict(id_jornada=5160,certificado=False,diagnostico_pmd_inc59=dict(id_jornada=5160,certificado=False,detalle_niveles=[]))
    r=integrar(b,c,red)
    assert r['evidencia_v12']['depo_inc021']==c['depo_inc021']
    assert len(r['cuentas'])==29 and all(not x['evidencia_origen_v12'] for x in r['cuentas'])
    c['depo_inc021']['reglas'][0]['valor_contable']='1'
    with pytest.raises(ValueError,match='DEPO INC021'):
        integrar(b,c,red)


def test_legacy_no_publica_suma_parcial_de_tasas():
    from app.services.fase2.reporte_credibanco_productivo import _derivados_depo
    g=dict(tasa_intercambio_calculada_cruda='10',estado_tasa_as4='VALIDADA_CON_PERSISTENCIA')
    assert _derivados_depo([g,g])['tasa_intercambio_calculada_cruda']=='20'
    assert _derivados_depo([g,dict(g,estado_tasa_as4='TASA_DISCREPANTE')])['tasa_intercambio_calculada_cruda'] is None
    assert _derivados_depo([g,dict(g,tasa_intercambio_calculada_cruda=None)])['tasa_intercambio_calculada_cruda'] is None
