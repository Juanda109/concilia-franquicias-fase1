"""Pruebas unitarias de auditoria de referencias; no son pruebas de negocio."""
import hashlib
import json

import pytest
from openpyxl import Workbook

from scripts.auditar_dependencias_inc021 import (
    CATALOGO, auditar_original, catalogar_raices, trazar, tokens_formula,
)


def test_catalogo_siete_raices_tres_hojas():
    c=json.loads(CATALOGO.read_text(encoding='utf-8'))
    raices=catalogar_raices(c)
    assert {r['celda'] for r in raices}=={'G38','F50','G50','F57','G58','F101','G100'}
    assert sum(len(r['objetivos_primer_bloqueo_qa']) for r in raices)==12
    assert {(v['vinculo'],v['hoja']) for r in raices for v in r['referencias_externas']}=={
        (1,'CARTA'),(2,'TOTALES'),(3,'td cuadre')}


def test_traza_dos_dependencias_sin_abrir_externos():
    c={'F42':'=SUM(F6:F7)','F6':'=[1]CARTA!A1','F7':"='[3]td cuadre'!B2"}
    b=trazar('F42',c)['bloqueantes']
    assert {(x['vinculo'],tuple(x['camino'])) for x in b}=={(1,('F42','F6')),(3,('F42','F7'))}


def test_texto_no_es_referencia():
    assert tokens_formula('=IF(A1="[1]CARTA!A1",1,2)')==[('RANGE','A1')]


def test_circular_y_fuera_de_alcance():
    b=trazar('F42',{'F42':'=F6+AK1','F6':'=F42'})['bloqueantes']
    assert {r['codigo'] for r in b}=={'CIRCULARIDAD','FUERA_DE_ALCANCE_A_AJ'}


def test_auditoria_no_usa_cache_ni_modifica_original(tmp_path):
    ruta=tmp_path/'maestra_unitaria.xlsx'
    w=Workbook();s=w.active;s.title='PLANTILLA (2)'
    s['F42']='=SUM(F6:F7)';s['F6']=12;s['F7']=8
    s['G42']='=G38+1';s['G38']='=[1]CARTA!A1'
    w.save(ruta);w.close()
    antes=ruta.read_bytes();h=hashlib.sha256(antes).hexdigest()
    cat={'sha256':h,'hoja':'PLANTILLA (2)'}
    r=auditar_original(ruta,cat)
    assert r['celdas']['F42']['valor_calculado']=='20'
    assert r['celdas']['F42']['estado']=='SIN_COMPARADOR_EXCEL'
    assert r['celdas']['G42']['valor_calculado'] is None
    assert r['celdas']['G42']['traza_estatica']['bloqueantes'][0]['vinculo']==1
    assert r['certificado'] is False and ruta.read_bytes()==antes
    with pytest.raises(ValueError,match='SHA256'):auditar_original(ruta,dict(cat,sha256='0'*64))


def test_limite_de_recorrido_es_explicito():
    r=trazar('A1',{'A1':'=A2','A2':'=A3','A3':'=A4'},max_visitas=1)
    assert r['traza_limitada'] is True


def test_vinculo_identifica_archivo_sin_abrirlo_ni_exponer_ruta(tmp_path):
    from openpyxl.workbook.external_link.external import ExternalLink, ExternalBook, ExternalSheetNames
    from openpyxl.packaging.relationship import Relationship
    ruta=tmp_path/'vinculo_unitario.xlsx'
    w=Workbook();w.active.title='PLANTILLA (2)';w.active['G42']='=[1]CARTA!A1'
    el=ExternalLink(externalBook=ExternalBook(sheetNames=ExternalSheetNames(sheetName=['CARTA']),id='rId1'))
    el.file_link=Relationship(type='externalLinkPath',Target='file:///C:/privado/Estructura%20Carta.xlsx',TargetMode='External',Id='rId1')
    w._external_links.append(el);w.save(ruta);w.close()
    r=auditar_original(ruta,{'sha256':hashlib.sha256(ruta.read_bytes()).hexdigest(),'hoja':'PLANTILLA (2)'})
    assert r['vinculos_declarados']==[{'vinculo':1,'nombre_archivo':'Estructura Carta.xlsx','fuente_abierta':False,'sha256_fuente':None}]
    assert r['celdas']['G42']['valor_calculado'] is None


def test_conserva_celdas_origen_con_mismo_rango_externo():
    # Dos conceptos pueden consultar exactamente el mismo rango de un libro.
    # Un registro por rango perdia el segundo concepto y su trazabilidad.
    c={'F42':'=SUM(F6:F8)',
       'F6':'=SUMIF([1]CARTA!B1:B9,"A",[1]CARTA!D1:D9)',
       'F7':'=SUMIF([1]CARTA!B1:B9,"B",[1]CARTA!D1:D9)',
       'F8':'=F6+F7'}
    b=trazar('F42',c)['bloqueantes']
    assert {(x['camino'][-1],x['referencia']) for x in b}=={
        (f,'[1]CARTA!'+r) for f in ('F6','F7') for r in ('B1:B9','D1:D9')}
    assert len(b)==4


def test_resumen_no_confunde_ocurrencias_con_celdas():
    from scripts.auditar_dependencias_inc021 import resumir_dependencias
    c={'F42':'=F6+F7','F43':'=F7','F6':'=[1]CARTA!A1','F7':'=[1]CARTA!A1'}
    r=resumir_dependencias({k:{'traza_estatica':trazar(k,c)} for k in ('F42','F43')})
    assert r['celdas_origen_externo_distintas']==2
    assert r['ocurrencias_por_objetivo_celda_referencia']==3
    assert r['grupos']==[{'vinculo':1,'hoja':'CARTA','celdas_origen':['F6','F7'],
                         'objetivos':['F42','F43'],'ocurrencias':3}]
    assert r['certificado'] is False and not r['traza_limitada']


def test_original_inc021_recuperado_conserva_cobertura_completa():
    import os
    from pathlib import Path
    nombre=os.getenv('CONCILIA_INC021_PLANTILLA')
    if not nombre:
        pytest.skip('Configurar CONCILIA_INC021_PLANTILLA')
    p=Path(nombre)
    cat=json.loads(CATALOGO.read_text(encoding='utf-8'))
    r=auditar_original(p,cat)
    resumen=r['resumen_dependencias']
    assert resumen['celdas_origen_externo_distintas']==50
    assert resumen['ocurrencias_por_objetivo_celda_referencia']==254
    assert len(resumen['objetivos_con_vinculo_externo'])==12
    assert {(g['vinculo'],len(g['celdas_origen'])) for g in resumen['grupos']}=={(1,12),(2,27),(3,11)}
    assert not resumen['traza_limitada']
    assert all(r['celdas'][c]['valor_calculado'] is None for c in resumen['objetivos_con_vinculo_externo'])
