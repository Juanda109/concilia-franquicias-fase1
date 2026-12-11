"""Carta literal: partial contributions, no inferred accounting amounts."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook
from app.services.fase2 import carta_inc021 as carta
from app.services.fase2.carta_maestra_inc021 import preparar, proyectar, CALCULADO, SIN_MOV
from app.services.fase2.evidencia_v12 import integrar
from app.services.fase2.partidas_maestra_fix05 import CATALOGO, construir
from app.services.fase2.exportacion_maestra_v13 import generar
from test_f2_carta_maestra_inc021 import fuente, datos, JORNADA, FECHA
from test_f2_carta_inc021_literal import SHA_REF, SHA_4572


def modelo(inc):
    return construir(integrar(*datos(inc)))


def subtotales(inc):
    return {r['celda']: r for r in modelo(inc)['carta_inc021']['subtotales']}


def regla(inc, celda):
    return next(r for r in inc['reglas'] if r['celda']==celda)


@pytest.mark.parametrize('celda,esperado,refs', [
    ('F42',None,[]), ('G42','3907506',['G38','G39','G40','G41']),
    ('F56','418506',['F50','F52','F55']), ('G56','529630706',['G50','G52','G55']),
])
def test_aporte_parcial(celda,esperado,refs):
    r=subtotales(fuente())[celda]
    assert r['valor_aporte_carta_literal']==esperado
    assert r['celdas_carta']==refs
    assert r['celdas_pendientes_otras_fuentes']
    assert r['valor_subtotal'] is None and r['valor_contable'] is None
    assert r['certificado'] is False and r['homologado'] is False


@pytest.mark.parametrize('celda',['G42','F56','G56'])
def test_snapshot_ausente(celda):
    r=subtotales(carta.pendiente('SNAPSHOT_LITERAL_PENDIENTE'))[celda]
    assert r['valor_aporte_carta_literal'] is None
    assert r['celdas_carta_pendientes']==r['celdas_carta']
    assert r['valor_subtotal'] is None


def test_no_coincidencia_no_es_movimiento():
    r=subtotales(fuente(especial=False))['G56']
    assert r['valor_aporte_carta_literal']=='0'
    assert r['celdas_sin_coincidencia_literal']==['G50','G52','G55']
    assert r['estado']=='APORTE_LITERAL_SIN_COINCIDENCIAS_NO_HOMOLOGADO'
    assert r['valor_subtotal'] is None


def test_cero_acreditado_diferente_a_ausente():
    r=subtotales(fuente())['G56']
    assert 'G50' not in r['celdas_sin_coincidencia_literal']
    assert 'G50' in r['celdas_carta_calculadas']


@pytest.mark.parametrize('celda,valor',[('F50','-1'),('G50','1'),('F52','1'),('G52','-1'),('F55','-1'),('G55','1')])
def test_signos_literal_no_admite_contrato_alterado(celda,valor):
    inc=fuente();regla(inc,celda)['valor']=valor
    with pytest.raises(ValueError,match='Signo'):
        preparar(inc,JORNADA,FECHA)


@pytest.mark.parametrize('celda,valor',[('F52','-1'),('G55','-1')])
def test_no_dos_lados_no_cero(celda,valor):
    inc=fuente();regla(inc,celda)['valor']=valor
    with pytest.raises(ValueError,match='lados'):
        preparar(inc,JORNADA,FECHA)


@pytest.mark.parametrize('celda',['G38','G39','G40','G41','F94','F95'])
def test_totales_obligatorios_no_pueden_desaparecer(celda):
    inc=fuente();regla(inc,celda).update(valor='0',lineas_origen=[],estado=SIN_MOV)
    with pytest.raises(ValueError,match='obligatoria'):
        preparar(inc,JORNADA,FECHA)


@pytest.mark.parametrize('celda',['G39','F95','G52'])
def test_mismo_criterio_mismas_lineas(celda):
    inc=fuente();regla(inc,celda)['lineas_origen']=[999]
    with pytest.raises(ValueError,match='criterio'):
        preparar(inc,JORNADA,FECHA)


def test_criterios_distintos_no_comparten_linea():
    inc=fuente();n=regla(inc,'G38')['lineas_origen']
    for c in ('F94','F95'): regla(inc,c)['lineas_origen']=n
    with pytest.raises(ValueError,match='criterios distintos'):
        preparar(inc,JORNADA,FECHA)


def test_no_acepta_subtotal_inyectado():
    d=integrar(*datos(fuente()))
    d['evidencia_v12']['carta_inc021']['subtotales']=[dict(celda='G42',valor_subtotal='123')]
    assert construir(d)['carta_inc021']['subtotales'][1]['valor_subtotal'] is None


def test_exportacion_no_imputa_y_conserva_formula_literal():
    d=integrar(*datos(fuente())); m=construir(d)
    w=load_workbook(BytesIO(generar(d)),data_only=False)
    try:
        s=w['CARTA SUBTOTALES']
        assert s.max_row==5 and s['B3'].value=='=SUM(G6:G41)' and s['B3'].data_type=='s'
        assert s['C3'].value=='3907506' and s['D3'].value is None
        assert s['C2'].value is None
        assert not w._external_links
        assert all(w.active[c].value is None for c in ('G38','G39','G40','G41','F50','G50','F52','G52','F55','G55'))
        assert all(r['valor_subtotal'] is None for r in m['carta_inc021']['subtotales'])
    finally:w.close()


def test_excel_real_carta_y_formulas_maestra():
    p=os.getenv('CONCILIA_CARTA_ESTRUCTURA')
    maestra=os.getenv('CONCILIA_INC021_PLANTILLA')
    if not p or not maestra: pytest.skip('Configurar estructuras Excel originales')
    raw=Path(p).read_bytes(); assert hashlib.sha256(raw).hexdigest()==SHA_REF
    mraw=Path(maestra).read_bytes(); assert hashlib.sha256(mraw).hexdigest()=='c8770ee9f6a2f639fb5dfc99d4e5b451789ef6c9a4ddb8b85d125a024aa9a130'
    # Test-only adapter identity; the workbook is not a jornada 5159 upload.
    inc=dict(carta.construir(carta.extraer_bytes(raw,referencia=True)),id_archivo=1,id_jornada=JORNADA,fecha_contable=FECHA)
    z=subtotales(inc)
    assert {c:r['valor_aporte_carta_literal'] for c,r in z.items()}=={'F42':None,'G42':'1889452','F56':'0','G56':'271155479'}
    w=load_workbook(maestra,read_only=True,data_only=False)
    try:
        s=w['PLANTILLA (2)']
        for c,r in z.items(): assert s[c].value==r['formula'] and r['valor_subtotal'] is None
    finally:w.close()
    assert Path(p).read_bytes()==raw and Path(maestra).read_bytes()==mraw


def test_qa_5159_subtotales_api_exportacion():
    if os.getenv('CONCILIA_CARTA_FIX04_QA')!='1': pytest.skip('Activar CONCILIA_CARTA_FIX04_QA=1')
    pre=carta.enriquecer(JORNADA,SHA_4572,False)
    assert pre['estado']==CALCULADO and pre['snapshot_existente'] is True and pre['id_archivo']==4572
    from app.services.fase2.carta_integracion_v6 import consultar
    actual=consultar(JORNADA)['inc021']; assert actual['reglas']==pre['reglas']
    assert actual['sha256']==SHA_4572 and actual['fecha_contable']==FECHA
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app,client=('127.0.0.1',50000)) as cli:
        ruta=f'/api/v1/jornadas/{JORNADA}'
        r=cli.get(ruta+'/conciliacion-v11'); assert r.status_code==200,r.text[:500]
        z=r.json()['plantilla_fix05']['carta_inc021']; assert z['sha256']==SHA_4572
        por={x['celda']:Decimal(x['valor']) for x in pre['reglas']}
        esperado={'F42':None,'G42':sum((por[c] for c in ('G38','G39','G40','G41')),Decimal(0)),
                  'F56':sum((por[c] for c in ('F50','F52','F55')),Decimal(0)),
                  'G56':sum((por[c] for c in ('G50','G52','G55')),Decimal(0))}
        for s in z['subtotales']:
            v=s['valor_aporte_carta_literal']; assert (Decimal(v) if v is not None else None)==esperado[s['celda']]
            assert s['valor_subtotal'] is None and s['certificado'] is False
        res=cli.get(ruta+'/plantilla-maestra.xlsx'); assert res.status_code==200,res.text[:500]
        w=load_workbook(BytesIO(res.content),data_only=True)
        try:
            assert all(w.active[c].value is None for c in esperado)
            assert w['CARTA SUBTOTALES'].max_row==5
        finally:w.close()
