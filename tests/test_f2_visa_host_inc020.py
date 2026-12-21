"""Pruebas de contratos puros. Fixtures sinteticas no son aceptacion QA."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import hashlib
import os
import pytest

from app.services.fase2.visa_host_inc020 import (
    FUENTES, ConfiguracionVSS, validar_meta_vss, leer_original_vss,
    validar_detalle_vss, confirmar_trm, catalogo_visa, proyectar_host,
    construir_diagnostico,
)

FECHA='2026-11-12'
J=1
A=2
CUENTAS=('196095001828','196095001829','259095341','299095240','299095241','299095302','299095303','299095888')


def meta():
    return dict(id_jornada=J,fecha_contable=FECHA,fecha_archivo=FECHA,tipo_archivo='VSS',id_archivo=A,
                estado_insumo='PROCESADO',estado_archivo='PROCESADO',vigentes=1,vigente_del_archivo=1,
                total_registros=1,correlation_id='fixture',checksum_sha256='a'*64)


def detalle():
    r=dict(numero_linea=42,REPORTE='VSS-110',PAGINA=1,MONEDA_LIQUIDACION='USD',MONEDA_COMPENSACION=None,
           FECHA_REPORTE='13NOV26',CONCEPTO='NET SETTLEMENT AMOUNT',VALORES=[Decimal('94.00')],
           SIGNOS=['CR'],TEXTO_ORIGINAL='NET SETTLEMENT AMOUNT 94.00CR',ES_CONTROL=True)
    p={k.lower():v for k,v in r.items() if k!='numero_linea'}
    p.update(linea_origen=42,id_archivo=A,fecha_contable=FECHA,correlation_id='fixture',valores=['94.00'])
    return r,p


def estado_trm():
    return dict(id_jornada=J,fecha_contable=FECHA,estado='TRM_CONFIRMADA',trm=dict(
        id_trm=3,version=1,fecha_referencia=FECHA,trm_aplicada='3326.9600',
        justificacion='NO PUBLICAR',usuario_confirmacion='NO PUBLICAR'))


def cuentas():
    c={k:dict(centro='0017',regla_consulta='ANTERIOR_INICIO') for k in CUENTAS}
    h={k:dict(franquicia_relacionada='VISA' if k=='299095303' else 'REDEBAN|VISA',
              estado_homologacion='PENDIENTE_VALIDACION_MONETARIA') for k in CUENTAS}
    return c,h


def evidencia_host(estado='HOST_DISPONIBLE'):
    fuentes={f:dict(id_archivo=i,estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA',esperados=1,filas_coincidentes=1)
             for i,f in enumerate(FUENTES,10)}
    filas=[dict(fuente=f,id_archivo=i,linea=2,cuenta='259095341',centro='0017',fecha_contable=FECHA,
                fecha_movimiento='2026-11-11',clacon=None if f=='HA32' else 'PCR',
                debe='100.00',haber='10.00',saldo_inicial='5.00' if f=='HA32' else None,sintetico=False)
           for i,f in enumerate(FUENTES,10)]
    if estado!='HOST_DISPONIBLE':
        filas=[]
        for v in fuentes.values():v.update(estado='COBERTURA_DETALLE_INCOMPLETA',detalles=0,normalizados=1)
    return dict(fecha_contable=FECHA,estado=estado,fuentes=fuentes,filas=filas,certificado=False)


def test_meta_valida():
    assert validar_meta_vss(J,FECHA,[meta()])==meta()


@pytest.mark.parametrize('campo,valor', [('id_jornada',3),('fecha_archivo','2026-11-11'),('tipo_archivo','HA22'),
    ('estado_insumo','PENDIENTE'),('estado_archivo','ERROR'),('vigentes',0),('vigentes',2),('vigente_del_archivo',0),
    ('total_registros',0),('correlation_id',None),('checksum_sha256','a'*63),('id_archivo',True)])
def test_meta_rechazo(campo,valor):
    with pytest.raises(ValueError):validar_meta_vss(J,FECHA,[{**meta(),campo:valor}])


@pytest.mark.parametrize('n',[0,2])
def test_meta_ambigua(n):
    with pytest.raises(ValueError):validar_meta_vss(J,FECHA,[meta()]*n)


def test_original_hash_y_raiz(tmp_path):
    root=tmp_path/'root';root.mkdir();p=root/'vss.bin';p.write_bytes(b'VSS original')
    a={**meta(),'ruta_archivo':str(p),'checksum_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    assert leer_original_vss(a,root)==b'VSS original'
    with pytest.raises(ConfiguracionVSS):leer_original_vss(a,None)
    with pytest.raises(ValueError):leer_original_vss({**a,'checksum_sha256':'b'*64},root)
    otro=tmp_path/'otro';otro.mkdir()
    with pytest.raises(PermissionError):leer_original_vss(a,otro)


def test_detalle_valido():
    r,p=detalle();assert validar_detalle_vss(meta(),[r],[p])['filas_coincidentes']==1


@pytest.mark.parametrize('campo,valor',[('id_archivo',3),('fecha_contable','2026-11-11'),('correlation_id','otra'),
    ('reporte','VSS-115'),('pagina',2),('moneda_liquidacion','COP'),('moneda_compensacion','COP'),
    ('fecha_reporte','12NOV26'),('concepto','OTRO'),('valores',['95.00']),('signos',['DB']),
    ('texto_original','OTRO'),('es_control',False),('linea_origen',0)])
def test_detalle_distinto(campo,valor):
    r,p=detalle()
    with pytest.raises(ValueError):validar_detalle_vss(meta(),[r],[{**p,campo:valor}])


def test_detalle_cobertura():
    r,p=detalle()
    for filas in ([],[p,p],[{**p,'linea_origen':43}]):
        with pytest.raises(ValueError):validar_detalle_vss(meta(),[r],filas)


def test_trm_ausente_y_confirmada():
    s=estado_trm();t=confirmar_trm(J,FECHA,s)
    assert t['trm_aplicada']=='3326.9600' and t['version']==1
    assert 'justificacion' not in t and 'usuario_confirmacion' not in t
    assert confirmar_trm(J,FECHA,{**s,'estado':'SIN_TRM_CONFIRMADA','trm':None}) is None


@pytest.mark.parametrize('campo,valor',[('version',True),('version',0),('id_trm',None),
    ('fecha_referencia','2026-11-11'),('trm_aplicada','NaN'),('trm_aplicada','0'),('trm_aplicada','1.00001')])
def test_trm_invalida(campo,valor):
    s=estado_trm();s['trm'][campo]=valor
    with pytest.raises(ValueError):confirmar_trm(J,FECHA,s)


@pytest.mark.parametrize('campo,valor',[('id_jornada',3),('fecha_contable','2026-11-11'),('estado','OTRO')])
def test_trm_contexto_invalido(campo,valor):
    with pytest.raises(ValueError):confirmar_trm(J,FECHA,{**estado_trm(),campo:valor})


def test_catalogo_ocho_y_siete_compartidas():
    c,h=cuentas();r=catalogo_visa(c,h)
    assert len(r)==8 and sum(v['compartida'] for v in r.values())==7
    assert r['299095303']['estado']=='PENDIENTE_HOMOLOGACION'
    assert r['259095341']['estado']=='PENDIENTE_SEGREGACION_FRANQUICIA'
    assert all(v['diferencia_contable'] is None for v in r.values())
    h.pop('259095341')
    with pytest.raises(ValueError):catalogo_visa(c,h)


def test_host_sin_agregacion_y_saldo_separado():
    r=proyectar_host(evidencia_host(),catalogo_visa(*cuentas()))
    assert r['cobertura_host_completa'] is True and len(r['cuentas_candidatas'])==8
    for f in FUENTES:
        c=r['host'][f]['cuentas']['259095341']
        assert c['neto_cop'] is c['debe_cop'] is c['haber_cop'] is None
        assert c['estado']=='PENDIENTE_SEGREGACION_FRANQUICIA'
        assert c['lineas'][0]['fecha_movimiento']=='2026-11-11'
        assert c['lineas'][0]['debe_host_no_atribuido_cop']=='100.00'
    c=r['host']['HA32']['cuentas']['259095341']
    assert c['uso']=='SALDO_SEPARADO_NO_AGREGAR' and c['lineas'][0]['saldo_inicial_host_no_atribuido_cop']=='5.00'


@pytest.mark.parametrize('estado',['HOST_PENDIENTE','HOST_SIN_DETALLE_HISTORICO','HOST_TRAZABILIDAD_INCOMPLETA'])
def test_host_no_inventa_cero(estado):
    r=proyectar_host(evidencia_host(estado),catalogo_visa(*cuentas()))
    assert not r['cobertura_host_completa'] and all(not v['cuentas'] for v in r['host'].values())


def test_host_sintetico_bloquea_importes():
    e=evidencia_host();e['filas'][0]['sintetico']=True
    r=proyectar_host(e,catalogo_visa(*cuentas()))['host']['HA22']['cuentas']['259095341']
    assert r['estado']=='BLOQUEADO_SINTETICO' and r['lineas'][0]['debe_host_no_atribuido_cop'] is None


@pytest.mark.parametrize('cambio',['duplicada','incompleta','fecha','archivo'])
def test_host_rechaza_inconsistencia(cambio):
    e=evidencia_host()
    if cambio=='duplicada':
        e['filas'].append(deepcopy(e['filas'][0]));e['fuentes']['HA22'].update(esperados=2,filas_coincidentes=2)
    elif cambio=='incompleta':e['filas'].pop()
    elif cambio=='fecha':e['filas'][0]['fecha_contable']='2026-11-11'
    else:e['filas'][0]['id_archivo']=99
    with pytest.raises(ValueError):proyectar_host(e,catalogo_visa(*cuentas()))


@pytest.mark.parametrize('var,sha,neto,fecha_doc',[
    ('VSS_REF_JULIO','f40aa2a184dc2a0193932a75c677db0f0fae06c5c6a1f022c2406b61a7135075','363512.54','03JUL26'),
    ('VSS_REF_NOVIEMBRE','f4b3742a703dc02a47ffb29d5c2affcece98dc4b1fd1b212c762c6d6025d0540','256072.64','13NOV26')],ids=['julio','noviembre'])
def test_inc020_original_conversion(var,sha,neto,fecha_doc):
    if os.environ.get('CONCILIA_VISA_VSS120_QA')!='1':pytest.skip('Activar originales VSS')
    b=Path(os.environ[var]).read_bytes();assert hashlib.sha256(b).hexdigest()==sha
    # La tasa y jornada de este caso son fixtures; no son una confirmacion real de esos originales.
    ctx=dict(id_jornada=J,fecha_contable=FECHA,contenido=b.decode('utf-8-sig'),
             control_vss=dict(id_archivo=A,estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA',certificado=False),
             trm_confirmada=confirmar_trm(J,FECHA,estado_trm()),
             host=proyectar_host(evidencia_host(),catalogo_visa(*cuentas())))
    r=construir_diagnostico(ctx);s=r['visa']['resumen_monetario']
    assert s['liquidacion_neta_usd']==neto and r['visa']['fecha_reporte']==fecha_doc
    assert s['liquidacion_neta_cop']==str((Decimal(neto)*Decimal('3326.9600')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    assert r['diferencia_contable'] is None and r['certificado'] is False
    ctx['trm_confirmada']=None
    assert construir_diagnostico(ctx)['visa']['resumen_monetario']['liquidacion_neta_cop'] is None
