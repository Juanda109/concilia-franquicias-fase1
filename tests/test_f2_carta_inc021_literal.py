"""Real reference workbook, explicit QA acceptance, isolated edge cases."""
import hashlib
import os
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from app.services.fase2 import carta_inc021 as m

SHA_REF = 'e32a60642e4c08a0dbf97be2ae33a462c15400861ee63cb9e1ed2d50eca6dd0d'
SHA_4572 = 'f53223efba4821def4f50f6983a9a30db76596a45af201d4b336e21a862ceb7d'


def _linea(b, d='1', e='2', f='3', g='4', signo_g=' '):
    linea = list(' '*180)
    linea[:34] = b
    for inicio, v in [(66,d),(88,e),(110,f),(132,g)]:
        linea[inicio-1:inicio+11] = v.rjust(12)
    linea[143] = signo_g
    return ''.join(linea)


def _especial(b, valor, signo=' '):
    linea = list(' '*180); linea[:34] = b
    linea[74:89] = valor.rjust(15); linea[89] = signo
    return ''.join(linea)


def _libro(filas, *, cabecera=True, cierre=True, despedida=True):
    w = Workbook(); s = w.active; s.title = 'carta compensacion 224A'
    if cabecera: s.append(['CAI0224A CARTA DE COMPENSACION'])
    for x in filas: s.append([x])
    if cierre: s.append(['CARGO DE $ 1'])
    if despedida: s.append(['CORDIALMENTE'])
    b = BytesIO(); w.save(b); w.close(); return b.getvalue()


def _base():
    return [_linea(m.FAVOR), _linea(m.CARGO[1])]


def _resultado(filas, **kwargs):
    return m.construir(m.extraer_bytes(_libro(filas, **kwargs)))


def test_tres_variantes_l5_y_cargo():
    r = _resultado([_linea(m.FAVOR), *[_linea(c, d=str(i), g=str(i*10)) for i,c in enumerate(m.CARGO,1)]])
    assert r['l5_literal']['valor'] == '60'
    assert next(x['valor'] for x in r['reglas'] if x['celda']=='F94') == '6'
    assert len(r['l5_literal']['lineas_origen']) == 3
    assert r['certificado'] is False


def test_g_ignora_signo_trailing_como_excel():
    r = _resultado([_linea(m.FAVOR), _linea(m.CARGO[1],g='4',signo_g='-')])
    assert r['l5_literal']['valor'] == '4'
    control = m.control_l5(r,[{'lado':'A_CARGO','motivo_codigo':'TOTAL_CANJE_RECIBIDO','valor_red':Decimal('-4')}])
    assert control['estado']=='DIFERENCIA_SIGNO_O_POBLACION'


@pytest.mark.parametrize('i,signo,esperado', [(0,'-',('5','0')),(0,' ',('0','-5')),(1,'-',('-5','0')),(1,' ',('0','5')),(2,'-',('5','0')),(2,' ',('0','-5'))])
def test_signos_especiales(i,signo,esperado):
    r = _resultado(_base()+[_especial(m.ESPECIALES[i],'5',signo)])
    f = ('50','52','55')[i]; d = {x['celda']:x['valor'] for x in r['reglas']}
    assert (d['F'+f],d['G'+f]) == esperado


def test_ausencia_literal_explicita():
    r = _resultado(_base())
    x = next(x for x in r['reglas'] if x['celda']=='G55')
    assert x['valor']=='0' and x['lineas_origen']==[]
    assert x['estado']=='SIN_COINCIDENCIA_LITERAL_NO_ACREDITA_MOVIMIENTO'


@pytest.mark.parametrize('kwargs',[{'cabecera':False},{'cierre':False},{'despedida':False}])
def test_documento_incompleto(kwargs):
    r = _resultado(_base(),**kwargs)
    assert r['reglas']==[] and r['l5_literal']['valor'] is None


@pytest.mark.parametrize('filas', [[_linea(m.FAVOR)], [_linea(m.CARGO[1])], _base()+['QA SINTETICA'], _base()+['=1+1'], _base()+['T O T A L E S A C A R G O'], [_linea(m.FAVOR,d='x'),_linea(m.CARGO[1])]])
def test_bloqueos(filas):
    assert _resultado(filas)['estado']=='LAYOUT_O_COBERTURA_NO_ACREDITADOS'


def test_contraste_f1():
    c = m.extraer_bytes(_libro(_base()))
    tipados = [dict(linea_origen=n, lado=lado, motivo_codigo=motivo, valor_proceso=Decimal('1'), valor_financiacion=Decimal('2'), valor_fotocopias=Decimal('3'), valor_red=Decimal('4')) for n,lado,motivo in [(2,'A_FAVOR','TOTAL_CANJE_ENVIADO'),(3,'A_CARGO','TOTAL_CANJE_RECIBIDO')]]
    assert m.contrastar_totales(c,tipados)==[]
    assert m.control_l5(m.construir(c),tipados)['estado']=='COINCIDE'
    tipados[0]['valor_proceso']=Decimal('10')
    assert m.contrastar_totales(c,tipados)==[{'linea':2,'campo':'valor_proceso','motivo':'IMPORTE_TIPADO_DISTINTO'}]
    assert m.contrastar_totales(c,tipados[1:])[0]['motivo']=='TOTAL_LITERAL_SIN_TIPADO'


def test_duplicado_y_huella():
    c=m.extraer_bytes(_libro(_base())); h=m.huella(c)
    c['registros'].append(c['registros'][0].copy())
    assert m.huella(c)!=h
    with pytest.raises(ValueError,match='duplicadas'): m.construir(c)


def test_snapshot_identidad():
    c=m.extraer_bytes(_libro(_base())); f=dict(id_jornada=1,fecha_contable='2026-11-09',correlation_id='a',checksum_sha256=c['sha256'])
    s=dict(f,checksum_archivo=c['sha256'],contenido=c,huella=m.huella(c),certificado=False)
    assert m._validar_snapshot(s,f)==c
    for campo, valor in [('id_jornada',2),('fecha_contable','2026-11-10'),('correlation_id','b'),('huella','x'),('certificado',True)]:
        with pytest.raises(ValueError):m._validar_snapshot(dict(s,**{campo:valor}),f)


def test_referencia_excel_real():
    nombre=os.getenv('CONCILIA_CARTA_ESTRUCTURA')
    if not nombre: pytest.skip('Configurar CONCILIA_CARTA_ESTRUCTURA')
    p=Path(nombre); data=p.read_bytes(); assert hashlib.sha256(data).hexdigest()==SHA_REF
    c=m.extraer_bytes(data,referencia=True); r=m.construir(c)
    assert r['estado']=='CALCULADO_LITERAL_NO_HOMOLOGADO',r
    # Independent expected values from the actual Excel intermediate columns.
    w=load_workbook(BytesIO(data),read_only=True,data_only=True,keep_links=False)
    try:
        s=w['CARTA']; s.reset_dimensions(); filas=list(s.iter_rows(min_col=2,max_col=7,values_only=True))
        def sumar(criterios,col):
            return sum((Decimal(str(f[ord(col)-ord('B')])) for f in filas if f[0] in criterios),Decimal(0))
        esperado={x:sumar((m.FAVOR,),col) for x,col in [('G38','D'),('G39','E'),('G40','F'),('G41','G')]}
        esperado.update(F94=sumar(m.CARGO,'D'),F95=sumar(m.CARGO,'E'))
        for i,f in enumerate(('50','52','55')):
            v=sumar((m.ESPECIALES[i],),'C'); signo=1 if i==1 else -1
            esperado['F'+f]=v*signo if v<0 else Decimal(0)
            esperado['G'+f]=v*signo if v>0 else Decimal(0)
        assert {x['celda']:Decimal(x['valor']) for x in r['reglas']}==esperado
        assert Decimal(r['l5_literal']['valor'])==sumar(m.CARGO,'G')==Decimal('52777008')
    finally:w.close()
    assert p.read_bytes()==data


def test_qa_5159_snapshot_y_servicio():
    if os.getenv('CONCILIA_CARTA_INC021_QA')!='1': pytest.skip('Activar CONCILIA_CARTA_INC021_QA=1')
    from app.services.fase2.carta_integracion_v6 import consultar
    pre=m.enriquecer(5159,SHA_4572,False)
    assert pre['estado']=='CALCULADO_LITERAL_NO_HOMOLOGADO',pre
    assert pre['snapshot_existente'] is True
    r=consultar(5159)['inc021']
    assert r['id_archivo']==4572 and r['fecha_contable']=='2026-11-09'
    assert r['sha256']==SHA_4572 and r['certificado'] is False
    assert len(r['reglas'])==12 and r['reglas']==pre['reglas']
    assert r['l5_literal']==pre['l5_literal'] and r['control_l5']==pre['control_l5']
    from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar
    cierre=ejecutar(5159)
    control=cierre['control_canje_carta']
    assert Decimal(control['L6_evidencia']['valor'])==Decimal('2963074106')
    assert cierre['certificado'] is False
    print('JORNADA:',5159,'L5:',r['l5_literal']['valor'],'CONTROL:',r['control_l5']['estado'])
    print('L3/L5/L6/L8 V67:',control)


def test_original_sintetica_5160_bloqueada():
    nombre=os.getenv('CONCILIA_CREDIBANCO_5160_ZIP')
    if not nombre: pytest.skip('Configurar CONCILIA_CREDIBANCO_5160_ZIP')
    from zipfile import ZipFile
    with ZipFile(nombre) as z:
        data=z.read('originales/Carta_F261130.xlsx')
    assert hashlib.sha256(data).hexdigest()=='574361323188b93cd3d85d2964e1573de5af468481ffa8b181cdb9c773e6784e'
    c=m.extraer_bytes(data)
    assert any(x['motivo']=='MUESTRA_IDENTIFICADA_COMO_SINTETICA' for x in c['problemas'])
    assert m.construir(c)['reglas']==[]
