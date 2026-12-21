"""Reglas documentales SS; fixtures declaradas y originales independientes."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import hashlib
import os
import pytest
from app.services.fase2.visa_ss_international_f2 import (
    resumir_ss, validar_detalle_ss, validar_meta_ss, comparar_ss_vss,
)
from app.services.fase2.integracion_vss_inc018 import integrar_vss

J = 1
F = '2026-07-03'
MUESTRAS = [
    ('JULIO','b4ea4a0153bf37a71232fae9300f0c77ec4d1a60b6f1c5d1fc70b9b259454a97',
     'f40aa2a184dc2a0193932a75c677db0f0fae06c5c6a1f022c2406b61a7135075','2026-07-03',
     ('363512.54','1606698.17','1062.40'),'-1244248.03','1971273.11'),
    ('NOVIEMBRE','2f12fa603b4c9ad40a5cbf9653299ea34cb722ffa41f896ac5d6b40e4133e392',
     'f4b3742a703dc02a47ffb29d5c2affcece98dc4b1fd1b212c762c6d6025d0540','2026-11-13',
     ('256072.64','1172797.99','293.51'),'-917018.86','1429164.14'),
]


def fila(n=1, ftsre='1000804671', naturaleza='CR', importe='100.00', fecha=F):
    return dict(numero_linea=n,PAGINA=(n-1)//100000+1,FTSRE=ftsre,NOMBRE_ENTIDAD='Entidad de prueba',
                MONEDA='USD',IMPORTE_NETO=Decimal(importe),TIPO_MOVIMIENTO=naturaleza,
                FECHA_VALOR=date.fromisoformat(fecha),FECHA_PROCESAMIENTO=date.fromisoformat(fecha))


def meta():
    return dict(id_jornada=J,fecha_contable=F,fecha_archivo=F,tipo_archivo='VISA_SS_INTERNATIONAL',
                id_archivo=2,estado_insumo='PROCESADO',estado_archivo='PROCESADO',vigentes=1,
                vigente_del_archivo=1,total_registros=1,correlation_id='prueba',checksum_sha256='a'*64)


def persistida(r):
    return {**{k.lower():v for k,v in r.items() if k!='numero_linea'},
            'linea_origen':r['numero_linea'],'id_archivo':2,'fecha_contable':F,'correlation_id':'prueba'}


def trm():
    return dict(estado='TRM_CONFIRMADA',confirmada=True,id_jornada=J,fecha_referencia=F,
                version=1,trm_aplicada='3326.9600')


def test_medidas_y_grupos():
    r=resumir_ss([fila(),fila(2,'9000737875','DB','150.00'),fila(3,'9000737875','DB','20.00')],id_jornada=J,fecha_contable=F)
    assert r['total_documental']==dict(registros=3,credito_usd='100.00',debito_usd='170.00',bruto_usd='270.00',neto_usd='-70.00',
                                     credito_cop=None,debito_cop=None,bruto_cop=None,neto_cop=None)
    assert len(r['grupos'])==2 and r['certificado'] is False


def test_cero_neto_no_cero_bruto():
    r=resumir_ss([fila(),fila(2,naturaleza='DB')],id_jornada=J,fecha_contable=F,trm_confirmada=trm())
    assert r['total_documental']['neto_cop']=='0.00' and r['total_documental']['bruto_cop']=='665392.00'


def test_fecha_valor_separada():
    a=fila();b=fila(2);b['FECHA_VALOR']=date(2026,7,4)
    r=resumir_ss([a,b],id_jornada=J,fecha_contable=F)
    assert len(r['grupos'])==2 and r['fechas_valor']==['2026-07-03','2026-07-04']


@pytest.mark.parametrize('campo,valor',[('MONEDA','COP'),('TIPO_MOVIMIENTO','XX'),('IMPORTE_NETO',0),
    ('IMPORTE_NETO',Decimal('-1')),('IMPORTE_NETO',Decimal('1.001')),('IMPORTE_NETO',1.1),
    ('IMPORTE_NETO',Decimal('NaN')),('FTSRE','100'),('PAGINA',2),('FECHA_VALOR','2026-02-30'),('numero_linea',0)])
def test_rechazo_registro(campo,valor):
    with pytest.raises(ValueError):resumir_ss([{**fila(),campo:valor}],id_jornada=J,fecha_contable=F)


@pytest.mark.parametrize('registros',[[],[fila(),fila()]])
def test_cobertura_registros(registros):
    with pytest.raises(ValueError):resumir_ss(registros,id_jornada=J,fecha_contable=F)


@pytest.mark.parametrize('campo,valor',[('confirmada',False),('id_jornada',2),('fecha_referencia','2026-07-04'),
    ('version',0),('trm_aplicada','0'),('trm_aplicada','1.00001')])
def test_trm_invalida(campo,valor):
    with pytest.raises(ValueError):resumir_ss([fila()],id_jornada=J,fecha_contable=F,trm_confirmada={**trm(),campo:valor})


def test_meta_y_detalle():
    a=validar_meta_ss(J,F,[meta()]);r=fila();c=validar_detalle_ss(a,[r],[persistida(r)])
    assert c['filas_coincidentes']==1 and c['certificado'] is False


@pytest.mark.parametrize('campo,valor',[('tipo_archivo','VSS'),('vigentes',2),('vigente_del_archivo',0),
    ('fecha_archivo','2026-07-04'),('estado_archivo','ERROR'),('total_registros',0),('checksum_sha256','a')])
def test_meta_invalida(campo,valor):
    with pytest.raises(ValueError):validar_meta_ss(J,F,[{**meta(),campo:valor}])


@pytest.mark.parametrize('campo,valor',[('id_archivo',3),('fecha_contable','2026-07-04'),('correlation_id','otro'),
    ('pagina',2),('ftsre','9000737875'),('nombre_entidad','otro'),('moneda','COP'),('importe_neto',Decimal('99.99')),
    ('tipo_movimiento','DB'),('fecha_valor',date(2026,7,4)),('fecha_procesamiento',date(2026,7,4)),('linea_origen',2)])
def test_detalle_invalido(campo,valor):
    r=fila()
    with pytest.raises(ValueError):validar_detalle_ss(meta(),[r],[{**persistida(r),campo:valor}])


def _originales(m):
    var,hpdf,hvss,f,importes,neto,bruto=m
    p=Path(os.environ['SS_REF_'+var]);v=Path(os.environ['VSS_REF_'+var])
    assert hashlib.sha256(p.read_bytes()).hexdigest()==hpdf
    assert hashlib.sha256(v.read_bytes()).hexdigest()==hvss
    return p,v.read_text(encoding='utf-8-sig')


def _documental(m,registros,contenido):
    _,_,_,f,importes,neto,bruto=m
    ss={**resumir_ss(registros,id_jornada=J,fecha_contable=f),'estado':'PARIDAD_INTERNA_F1_NO_HOMOLOGADA'}
    v=integrar_vss(id_jornada=J,id_archivo=2,fecha_contable=f,contenido=contenido)
    assert ss['total_documental']['neto_usd']==neto and ss['total_documental']['bruto_usd']==bruto
    c=comparar_ss_vss(ss,v,contenido)
    assert c['estado']=='COINCIDE_DOCUMENTAL_NO_HOMOLOGADO' and c['ftsre']=='1000804671'
    assert c['importe_ss_usd']==c['importe_vss_usd']==importes[0] and c['diferencia_documental_usd']=='0.00'
    assert c['certificado'] is False and ss['total_documental']['neto_usd']!=c['importe_vss_usd']
    return ss,v,c


@pytest.mark.parametrize('m',MUESTRAS,ids=['julio','noviembre'])
def test_documentos_independientes(m):
    """Contraste independiente de importes literales PDF con motor VSS real.
    No sustituye la prueba del parser F1, que se ejecuta aparte en QA.
    """
    import fitz
    p,contenido=_originales(m);f,importes=m[3:5]
    with fitz.open(p) as d:
        assert d.page_count==1
        texto=d[0].get_text(sort=True)
    filas=[]
    for n,(ident,naturaleza,importe) in enumerate(zip(('1000804671','9000737875','9000817304'),('CR','DB','DB'),importes),1):
        lineas=[l for l in texto.splitlines() if l.strip().startswith(ident+' ')]
        assert len(lineas)==1 and 'USD' in lineas[0] and naturaleza in lineas[0]
        assert f'{Decimal(importe):,.2f}' in lineas[0]
        filas.append(fila(n,ident,naturaleza,importe,f))
    ss,v,c=_documental(m,filas,contenido)
    assert comparar_ss_vss({**ss,'estado':'SS_BLOQUEADO'},v,contenido)['estado']=='SS_BLOQUEADO'
    for modificacion,estado in [('ftsre','SS_SIN_CORRESPONDENCIA_DOCUMENTAL'),('fecha_valor','SS_SIN_CORRESPONDENCIA_DOCUMENTAL'),
                                ('fecha_procesamiento','SS_SIN_CORRESPONDENCIA_DOCUMENTAL'),('naturaleza','DIFERENCIA_DOCUMENTAL')]:
        otras=[dict(r) for r in ss['filas']];otras[0][modificacion]={'ftsre':'1000804672','fecha_valor':'2026-01-01',
                 'fecha_procesamiento':'2026-01-01','naturaleza':'DB'}[modificacion]
        assert comparar_ss_vss({**ss,'filas':otras},v,contenido)['estado']==estado
    assert comparar_ss_vss({**ss,'filas':ss['filas']+[dict(ss['filas'][0],linea_origen=9)]},v,contenido)['estado']=='SS_CORRESPONDENCIA_AMBIGUA'
    with pytest.raises(ValueError):comparar_ss_vss({**ss,'id_jornada':99},v,contenido)


@pytest.mark.parametrize('m',MUESTRAS,ids=['julio','noviembre'])
def test_original_parser_f1(m):
    from app.parsers.visa_ss_international import VisaSSInternationalParser
    p,contenido=_originales(m);r=VisaSSInternationalParser().parse(p)
    assert not r.errors and len(r.records)==3
    _documental(m,r.records,contenido)


def test_inc020_transporte_aditivo():
    from app.services.fase2.visa_host_inc020 import construir_diagnostico,proyectar_host,catalogo_visa
    from test_f2_visa_host_inc020 import evidencia_host,cuentas,FECHA
    _,contenido=_originales(MUESTRAS[1])
    ctx=dict(id_jornada=J,fecha_contable=FECHA,contenido=contenido,
             control_vss=dict(id_archivo=2,estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA',certificado=False),
             trm_confirmada=None,host=proyectar_host(evidencia_host(),catalogo_visa(*cuentas())))
    anterior=construir_diagnostico(ctx)
    ss={**resumir_ss([fila(1,importe='256072.64',fecha='2026-11-13')],id_jornada=J,fecha_contable=FECHA),
        'estado':'PARIDAD_INTERNA_F1_NO_HOMOLOGADA','id_archivo':3}
    actual=construir_diagnostico({**ctx,'international_ss':ss})
    assert actual.pop('international_ss')['control_vss']['estado']=='COINCIDE_DOCUMENTAL_NO_HOMOLOGADO'
    assert actual==anterior and actual['diferencia_contable'] is None
