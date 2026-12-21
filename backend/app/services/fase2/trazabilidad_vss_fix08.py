"""FIX08: inventario documental VSS, independiente de la homologacion.
Las lineas son del texto documental (splitlines), no claves del detalle F1.
Un inventario nunca sustituye la validacion monetaria integral INC018.
"""
from collections import Counter
from copy import deepcopy
from decimal import Decimal

from app.services.fase2.parser_vss_integral_inc018 import (
    CABECERA, PAGINA, IDENTIDADES, FECHA_REPORTE, MONEDA, CLEARING, extraer_resumen,
)
from app.services.fase2.trm_visa_inc017 import decimal_seguro

ESPERADAS = (('VSS-110', 1), ('VSS-115', 1), ('VSS-120', 1), ('VSS-120', 2))
PATRONES = {**IDENTIDADES, 'fecha_reporte': FECHA_REPORTE,
            'moneda_liquidacion': MONEDA, 'moneda_clearing': CLEARING}
CAMPOS = ('reporting_for', 'rollup_to', 'funds', 'fecha_reporte', 'moneda_liquidacion')
PARIDAD = 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA'
VALIDO = 'VSS_VALIDADO_DOCUMENTAL_NO_HOMOLOGADO'


def _controles(reporte, pagina):
    if reporte == 'VSS-110':
        return ('NET SETTLEMENT AMOUNT', 'TOTAL INTERCHANGE VALUE')
    if reporte == 'VSS-115':
        return ('FINAL SETTLEMENT NET AMOUNT', 'TOTAL INTERCHANGE ADQUIRENTE')
    if reporte == 'VSS-120':
        return ('TOTAL ACQUIRER INTERCHANGE', 'NET   ACQUIRER INTERCHANGE') + (
            ('TOTAL ORIGINAL SALE',) if pagina == 1 else ())
    return ()


def _resumen(paginas):
    conteo = Counter((p['reporte'], p['pagina']) for p in paginas)
    faltantes = [list(k) for k in ESPERADAS if k not in conteo]
    duplicadas = [list(k) for k in ESPERADAS if conteo[k] > 1]
    return dict(paginas_esperadas=[list(k) for k in ESPERADAS],
                paginas_encontradas=len(paginas), paginas_faltantes=faltantes,
                paginas_duplicadas=duplicadas,
                paginas_con_identidad_incompleta=sum(bool(p['campos_ausentes']) for p in paginas),
                paginas_con_controles_incompletos=sum(any(len(v) != 1 for v in p['controles'].values()) for p in paginas))


def construir(control, contenido, visa=None):
    """Solo inventario de presencia/identidad; la decision monetaria es INC018."""
    if not isinstance(contenido, str):
        raise ValueError('Contenido VSS incompatible')
    paginas = []
    actual = None
    seccion = None
    cabeceras_invalidas = []
    for n, linea in enumerate(contenido.splitlines(), 1):
        if linea.lstrip().startswith('REPORT ID:'):
            r, p = CABECERA.search(linea), PAGINA.search(linea)
            actual = None
            seccion = None
            if not r or not p or int(p[1]) <= 0:
                cabeceras_invalidas.append(n)
                continue
            if r[1] not in {k[0] for k in ESPERADAS}:
                continue
            actual = dict(reporte=r[1], pagina=int(p[1]), linea_cabecera=n,
                          campos={}, controles={k: [] for k in _controles(r[1], int(p[1]))})
            paginas.append(actual)
            continue
        if actual is None:
            continue
        for k, patron in PATRONES.items():
            m = patron.search(linea)
            if m:
                valor = ' '.join(m[1].split())
                actual['campos'].setdefault(k, set()).add(valor)
        l = linea.strip()
        if l in ('ACQUIRER TRANSACTIONS', 'ISSUER TRANSACTIONS', 'OTHER TRANSACTIONS'):
            seccion = l
        for k in actual['controles']:
            if (k == 'TOTAL INTERCHANGE ADQUIRENTE' and seccion == 'ACQUIRER TRANSACTIONS' and l.startswith('TOTAL INTERCHANGE ')) or (k != 'TOTAL INTERCHANGE ADQUIRENTE' and l.startswith(k)):
                actual['controles'][k].append(n)
    for p in paginas:
        campos = p.pop('campos')
        requeridos = CAMPOS + (('moneda_clearing',) if p['reporte'] == 'VSS-120' else ())
        p['campos_ausentes'] = [k for k in requeridos if not campos.get(k)]
        p['campos_contradictorios'] = sorted(k for k, v in campos.items() if len(v) != 1)
        # No duplicar nombres o texto original del documento en la exportacion.
        for k in ('fecha_reporte', 'moneda_liquidacion', 'moneda_clearing'):
            valores = campos.get(k, set())
            p[k] = next(iter(valores)) if len(valores) == 1 else None
    netos = []
    ventas = None
    if visa is not None:
        netos = [{k: e[k] for k in ('reporte','pagina','linea_origen','importe','signo','valor_firmado')}
                 for e in extraer_resumen(contenido)['evidencias']
                 if e['concepto'] in ('LIQUIDACION_NETA','LIQUIDACION_NETA_CONTROL')]
        venta = next(e for e in visa['detalle_vss120'] if e['pagina']==1 and e['concepto']=='TOTAL_ORIGINAL_SALE')
        ventas = dict(linea_origen=venta['linea_origen'], **venta['clearing'])
    return dict(version='FIX08', id_archivo=control['id_archivo'],
                checksum_sha256=control['checksum_sha256'], filas_coincidentes=control['filas_coincidentes'],
                unidad_linea='LINEA_TEXTO_DOCUMENTAL', paginas=paginas,
                cabeceras_invalidas=cabeceras_invalidas, **_resumen(paginas),
                validacion_integral=visa is not None,
                medidas_por_pagina=deepcopy(visa['controles_vss120']) if visa is not None else [],
                netos_control=netos, ventas_control=ventas,
                certificado=False, homologado_contablemente=False)


def validar(v):
    """Verifica el contrato de proyeccion; no vuelve a leer ni autentica el original."""
    c = v['control_persistencia']; d = v.get('cobertura_documental')
    if c is None:
        if d is not None: raise ValueError('Inventario sin persistencia VSS')
        return
    if not isinstance(d, dict) or d.get('version') != 'FIX08' or d.get('unidad_linea') != 'LINEA_TEXTO_DOCUMENTAL':
        raise ValueError('Inventario documental VSS ausente')
    if any(d.get(k) != c[k] for k in ('id_archivo','checksum_sha256','filas_coincidentes')) or d.get('certificado') is not False or d.get('homologado_contablemente') is not False:
        raise ValueError('Identidad inventario VSS incompatible')
    paginas = d['paginas']
    if any(d.get(k) != val for k, val in _resumen(paginas).items()):
        raise ValueError('Conteo documental VSS incompatible')
    lineas = [p['linea_cabecera'] for p in paginas]
    if any(type(n) is not int or n <= 0 for n in lineas) or lineas != sorted(set(lineas)):
        raise ValueError('Cabeceras VSS invalidas')
    for i, p in enumerate(paginas):
        if p['reporte'] not in {k[0] for k in ESPERADAS} or type(p['pagina']) is not int or p['pagina'] <= 0 or set(p['controles']) != set(_controles(p['reporte'],p['pagina'])):
            raise ValueError('Pagina documental incompatible')
        refs = [n for ll in p['controles'].values() for n in ll]
        if len(refs) != len(set(refs)) or any(type(n) is not int or n <= lineas[i] or (i+1 < len(lineas) and n >= lineas[i+1]) for n in refs):
            raise ValueError('Linea documental incompatible')
    valido = v['estado'] == VALIDO
    if d['validacion_integral'] is not valido:
        raise ValueError('Estado documental incompatible')
    medidas = d['medidas_por_pagina']
    if not valido:
        if medidas or d['netos_control'] or d['ventas_control'] is not None:
            raise ValueError('VSS bloqueado con medidas documentales')
        return
    if (set((p['reporte'],p['pagina']) for p in paginas) != set(ESPERADAS)
            or len(paginas) != len(ESPERADAS) or d['cabeceras_invalidas']
            or any(p['campos_ausentes'] or p['campos_contradictorios'] or p['fecha_reporte'] != v['fecha_reporte']
                   or p['moneda_liquidacion'] != 'USD' or any(len(ll)!=1 for ll in p['controles'].values()) for p in paginas)):
        raise ValueError('Inventario integral VSS incompleto')
    if len(medidas) != 2 or [p['pagina'] for p in medidas] != [1,2]:
        raise ValueError('Medidas VSS-120 incompletas')
    dec = lambda x: decimal_seguro(x, decimales=2)
    cr = db = Decimal('0.00')
    for p, moneda in zip(medidas, ('COP','USD')):
        ref = next(x for x in paginas if x['reporte']=='VSS-120' and x['pagina']==p['pagina'])
        a,b = dec(p['credito_usd']),dec(p['debito_usd'])
        if (p['moneda_clearing'] != moneda or ref['moneda_clearing'] != moneda or a < 0 or b < 0 or dec(p['neto_usd'])!=a-b
                or ref['controles']['TOTAL ACQUIRER INTERCHANGE'] != [p['linea_total']]
                or ref['controles']['NET   ACQUIRER INTERCHANGE'] != [p['linea_control']]):
            raise ValueError('Traza monetaria VSS-120 incompatible')
        dec(p['clearing_neto']); cr += a; db += b
    r = v['resumen_monetario']
    if (cr != dec(r['interchange_credito_usd']) or db != dec(r['interchange_debito_usd'])
            or cr-db != dec(r['interchange_neto_usd']) or dec(medidas[0]['clearing_neto']) != dec(r['clearing_neto_cop'])):
        raise ValueError('Medidas agregadas VSS incompatibles')
    # Los dos netos son controles del mismo cierre: no se suman.
    netos = d['netos_control']
    if len(netos) != 2 or {n['reporte'] for n in netos} != {'VSS-110','VSS-115'}:
        raise ValueError('Controles netos VSS incompletos')
    for n in netos:
        p = next(p for p in paginas if p['reporte']==n['reporte'] and p['pagina']==1)
        etiqueta = 'NET SETTLEMENT AMOUNT' if n['reporte']=='VSS-110' else 'FINAL SETTLEMENT NET AMOUNT'
        importe = dec(n['importe']); signo = n['signo']
        if (n['pagina'] != 1 or p['controles'][etiqueta] != [n['linea_origen']] or importe < 0
                or signo not in ('CR','DB',None) or (signo is None and importe != 0)
                or dec(n['valor_firmado']) != (-importe if signo=='DB' else importe)
                or dec(n['valor_firmado']) != dec(r['liquidacion_neta_usd'])):
            raise ValueError('Control neto VSS incompatible')
    if netos[0]['signo'] != netos[1]['signo']:
        raise ValueError('Naturaleza neta VSS incompatible')
    venta = d['ventas_control']
    p = next(p for p in paginas if p['reporte']=='VSS-120' and p['pagina']==1)
    if (not isinstance(venta,dict) or p['controles']['TOTAL ORIGINAL SALE'] != [venta['linea_origen']]
            or venta['signo'] not in ('CR',None) or dec(venta['importe']) < 0
            or (venta['signo'] is None and dec(venta['importe']) != 0)
            or dec(venta['importe']) != dec(venta['valor_firmado'])
            or dec(venta['valor_firmado']) != dec(r['clearing_ventas_cop'])):
        raise ValueError('Control ventas VSS incompatible')
