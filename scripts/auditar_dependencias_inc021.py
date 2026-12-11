"""Auditoria de dependencias de la plantilla INC021, sin DB ni Excel externo.

Los valores de cache se usan exclusivamente como comparador de resultados.
No se consultan archivos externos ni se convierte evidencia en contabilizacion.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, DecimalException
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote

from openpyxl import load_workbook
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import TokenizerError
from openpyxl.utils.cell import column_index_from_string, range_boundaries

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT / 'backend'))
from app.services.fase2.paridad_plantilla_inc021 import (
    CELDAS_OBJETIVO, DependenciaNoResuelta, cargar_celdas_estrictas,
    evaluar_estricto,
)

CATALOGO = ROOT / 'backend/app/services/fase2/catalogo_plantilla_maestra_v13.json'
# Primer bloqueante reportado por pytest en la entrega del 04-12-2026.
# No es una lista exhaustiva de dependencias transitivas.
PRIMER_BLOQUEO_QA = {
    'G42': 'G38', 'F56': 'F50', 'G56': 'G50', 'F98': 'F57',
    'G98': 'G58', 'F99': 'F57', 'G99': 'G58', 'F122': 'F101',
    'G122': 'G100', 'F210': 'F101', 'G210': 'G100', 'G211': 'F101',
}
REF = re.compile(r'^([A-Z]{1,3})([1-9][0-9]*)$')
EXTERNA = re.compile(r'^\[(\d+)\](.+)$')


def sha256(ruta):
    h = hashlib.sha256()
    with Path(ruta).open('rb') as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b''):
            h.update(bloque)
    return h.hexdigest()


def tokens_formula(formula):
    """Conserva referencias reales; no confunde texto entre comillas con celdas."""
    return [(t.subtype, t.value) for t in Tokenizer(formula).items
            if t.type == 'OPERAND' and t.subtype in ('RANGE', 'ERROR')]


def destino_externo(token):
    if '!' not in token:
        return None
    hoja, rango = token.rsplit('!', 1)
    m = EXTERNA.fullmatch(hoja.strip("'"))
    if m:
        return {'vinculo': int(m[1]), 'hoja': m[2].replace("''", "'"),
                'rango': rango}
    return None


def catalogar_raices(catalogo):
    por_celda = {}
    for fila in catalogo['filas']:
        for c in ('F', 'G'):
            f = fila.get('formula_' + c)
            if isinstance(f, str) and f.startswith('='):
                por_celda[c + str(fila['fila'])] = f
    raices = []
    for celda in sorted(set(PRIMER_BLOQUEO_QA.values())):
        f = por_celda.get(celda)
        referencias = []
        if f:
            for tipo, token in tokens_formula(f):
                ext = destino_externo(token) if tipo == 'RANGE' else None
                if ext and ext not in referencias:
                    referencias.append(ext)
        raices.append({'celda': celda, 'formula_catalogo': f,
                       'referencias_externas': referencias,
                       'objetivos_primer_bloqueo_qa': [k for k,v in PRIMER_BLOQUEO_QA.items() if v==celda],
                       'estado': 'REFERENCIA_CATALOGADA_NO_RESUELTA' if referencias else 'REQUIERE_ORIGINAL'})
    return raices


def trazar(objetivo, celdas, *, max_visitas=100000, max_profundidad=200):
    """Grafo estatico A:AJ; un camino por celda origen y referencia bloqueante.
    No enumera todos los caminos alternativos a la misma celda.

    No interpreta IF ni selecciona ramas: la lista de referencias es conservadora.
    Rangos internos se recorren por celdas presentes, sin expandir columnas vacias.
    """
    bloqueos = {}
    visitadas = set()
    activos = set()
    coordenadas = []
    for ref in celdas:
        m = REF.fullmatch(ref)
        if m:
            coordenadas.append((ref,column_index_from_string(m[1]),int(m[2])))
    def bloquear(codigo, ref, camino, **extra):
        clave=(codigo, camino[-1], ref, json.dumps(extra, sort_keys=True, ensure_ascii=False))
        bloqueos.setdefault(clave, dict(codigo=codigo, referencia=ref, camino=list(camino), **extra))
    def visita(ref, camino):
        if ref in activos:
            bloquear('CIRCULARIDAD', ref, camino+[ref]); return
        if ref in visitadas: return
        if len(camino) >= max_profundidad or len(visitadas) >= max_visitas:
            bloquear('TRAZA_LIMITADA', ref, camino+[ref]); return
        visitadas.add(ref)
        activos.add(ref)
        camino = camino + [ref]
        try:
            formula = celdas.get(ref)
            if isinstance(formula, tuple):
                if formula[0] != 'LITERAL_TEXTO':
                    bloquear(formula[0], ref, camino)
                return
            if not isinstance(formula, str) or not formula.startswith('='):
                return
            try:
                ts = tokens_formula(formula)
            except TokenizerError:
                bloquear('FORMULA_NO_TOKENIZABLE', ref, camino); return
            for tipo, token in ts:
                if tipo == 'ERROR':
                    bloquear('ERROR_EXCEL', token, camino); continue
                ext = destino_externo(token)
                if ext:
                    bloquear('VINCULO_EXTERNO', token, camino, **ext); continue
                if '!' in token:
                    bloquear('OTRA_HOJA_NO_EVALUADA', token, camino); continue
                if '[' in token or ']' in token:
                    bloquear('REFERENCIA_ESTRUCTURADA_O_EXTERNA', token, camino); continue
                try:
                    x1,y1,x2,y2 = range_boundaries(token.upper().replace('$',''))
                except ValueError:
                    bloquear('NOMBRE_O_REFERENCIA_NO_ADMITIDA', token, camino); continue
                if None in (x1,y1,x2,y2):
                    bloquear('RANGO_ABIERTO_NO_EVALUADO', token, camino); continue
                if not (1<=x1<=x2<=36 and 1<=y1<=y2<=1048576):
                    bloquear('FUERA_DE_ALCANCE_A_AJ', token, camino); continue
                for vecino,x,y in coordenadas:
                    if x1<=x<=x2 and y1<=y<=y2:
                        visita(vecino, camino)
        finally:
            activos.remove(ref)
    visita(objetivo, [])
    return {'celdas_presentes_visitadas':len(visitadas), 'bloqueantes':list(bloqueos.values()),
            'traza_limitada':any(b['codigo']=='TRAZA_LIMITADA' for b in bloqueos.values())}


def resumir_dependencias(resultados):
    """Cobertura estatica de formulas origen; sin inferir importes ni rutas alternativas."""
    grupos = {}
    celdas_externas = set()
    ocurrencias = 0
    objetivos_bloqueados = set()
    for objetivo, resultado in resultados.items():
        for bloqueo in resultado['traza_estatica']['bloqueantes']:
            if bloqueo['codigo'] != 'VINCULO_EXTERNO':
                continue
            clave = (bloqueo['vinculo'], bloqueo['hoja'])
            grupo = grupos.setdefault(clave, {'celdas': set(), 'objetivos': set(),
                                              'ocurrencias': 0})
            origen = bloqueo['camino'][-1]
            grupo['celdas'].add(origen)
            grupo['objetivos'].add(objetivo)
            grupo['ocurrencias'] += 1
            celdas_externas.add(origen)
            objetivos_bloqueados.add(objetivo)
            ocurrencias += 1
    return {
        'celdas_origen_externo_distintas': len(celdas_externas),
        'ocurrencias_por_objetivo_celda_referencia': ocurrencias,
        'objetivos_con_vinculo_externo': sorted(objetivos_bloqueados),
        'grupos': [dict(vinculo=k[0], hoja=k[1], celdas_origen=sorted(v['celdas']),
                        objetivos=sorted(v['objetivos']), ocurrencias=v['ocurrencias'])
                   for k, v in sorted(grupos.items())],
        'traza_limitada': any(r['traza_estatica']['traza_limitada'] for r in resultados.values()),
        'certificado': False,
    }


def auditar_original(ruta, catalogo):
    ruta = Path(ruta)
    esperado = catalogo['sha256'].lower()
    actual = sha256(ruta)
    if actual != esperado:
        raise ValueError('SHA256 de Plantilla Maestra no coincide con el catalogo V13')
    formulas = cargar_celdas_estrictas(ruta)
    libro = load_workbook(ruta, read_only=True, data_only=True, keep_links=True)
    try:
        hoja = libro[catalogo['hoja']]
        cache = {c:hoja[c].value for c in CELDAS_OBJETIVO}
        vinculos = []
        for i, link in enumerate(libro._external_links, 1):
            destino = getattr(getattr(link, 'file_link', None), 'Target', None)
            nombre = unquote(destino).replace('\\', '/').rsplit('/', 1)[-1] if destino else None
            vinculos.append({'vinculo': i, 'nombre_archivo': nombre,
                             'fuente_abierta': False, 'sha256_fuente': None})
    finally:
        libro.close()
    resultados={}
    for c in CELDAS_OBJETIVO:
        r={'traza_estatica':trazar(c,formulas),'valor_calculado':None,
           'valor_excel_cache_comparador':None,'certificado':False}
        ref=cache[c]
        if type(ref) in (int,float,Decimal):
            d=Decimal(str(ref))
            if d.is_finite():r['valor_excel_cache_comparador']=str(d)
        try:
            valor=evaluar_estricto(c,formulas)
            r['valor_calculado']=str(valor)
            base=r['valor_excel_cache_comparador']
            r['estado']=('SIN_COMPARADOR_EXCEL' if base is None else
                         'COINCIDE_ARITMETICA' if valor==Decimal(base) else 'DIFERENCIA_ARITMETICA')
        except (DependenciaNoResuelta, ValueError, DecimalException, RecursionError) as e:
            r['estado']='DEPENDENCIA_O_CALCULO_PENDIENTE'
            # No incluir rutas o datos crudos ajenos a las formulas.
            r['detalle']=str(e)
        resultados[c]=r
    if sha256(ruta)!=actual:raise ValueError('La plantilla cambio durante la auditoria')
    return {'estado':'AUDITORIA_REAL_EJECUTADA','sha256':actual,
            'vinculos_declarados':vinculos,'celdas':resultados,
            'resumen_dependencias':resumir_dependencias(resultados),
            'certificado':False,'homologado':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plantilla',default=os.getenv('CONCILIA_INC021_PLANTILLA'))
    p.add_argument('--catalogo',type=Path,default=CATALOGO)
    p.add_argument('--solo-catalogo',action='store_true')
    p.add_argument('--salida',type=Path)
    a=p.parse_args()
    catalogo=json.loads(a.catalogo.read_text(encoding='utf-8'))
    salida={'catalogo_sha256_archivo':sha256(a.catalogo),
            'sha256_plantilla_referencia':catalogo['sha256'],
            'raices_qa_20261204':catalogar_raices(catalogo),
            'certificado':False,'homologado':False}
    salida['original']=(auditar_original(a.plantilla,catalogo) if a.plantilla and not a.solo_catalogo else
                        {'estado':'SIN_PLANTILLA_ORIGINAL_CONFIGURADA','certificado':False})
    texto=json.dumps(salida,ensure_ascii=False,indent=2)+'\n'
    if a.salida:
        a.salida.parent.mkdir(parents=True,exist_ok=True)
        # Evitar sobrescribir un original, incluso por error de argumento.
        with a.salida.open('x',encoding='utf-8') as f:f.write(texto)
        print('Evidencia:',a.salida)
    else:print(texto,end='')


if __name__=='__main__':main()
