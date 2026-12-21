"""FIX06: trace current-jornada evidence to the literal INC021 subtotals.

This is a diagnostic dependency graph, not a new accounting engine. Never
activate historical inputs, infer a missing zero or select a HOST source.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import localcontext
import re

from app.services.fase2.carta_maestra_inc021 import REGLAS_CARTA
from app.services.fase2.clasificacion_depo_integral import REGLAS_INC021 as REGLAS_DEPO
from app.services.fase2.cierre_credibanco_v67 import decimal_exacto
from app.services.fase2.paridad_plantilla_inc021 import CELDAS_OBJETIVO
from app.services.fase2.totales_credibanco_inc46_fix import (
    REGLAS_MEDIDAS_ACTUALES as REGLAS_CANJE, proyectar_medida_actual,
)

VERSION = 'INC021-DEPENDENCIAS-FIX06-1'
# Literal totals checked against PLANTILLA (2), not the historical value cache.
FORMULAS = {}
for total, ini, fin in ((42, 6, 41), (56, 43, 55), (98, 57, 97),
                        (122, 100, 121), (134, 126, 133), (207, 135, 206)):
    for lado in 'FG':
        FORMULAS[f'{lado}{total}'] = f'=SUM({lado}{ini}:{lado}{fin})'
for lado in 'FG':
    FORMULAS[f'{lado}99'] = f'=+{lado}98+{lado}56+{lado}42'
    FORMULAS[f'{lado}208'] = f'=+{lado}207+{lado}134'
    FORMULAS[f'{lado}210'] = f'=+{lado}208+{lado}122+{lado}99+{lado}4+{lado}5'
FORMULAS['G211'] = '=+F210-G210'
# Only these rows are structural blanks, not account inputs, inside SUM ranges.
BLANCOS_ESTRUCTURALES = frozenset(('F109', 'G109', 'F129', 'G129'))
DEPENDENCIAS_ESPECIALES = {'F57': ('I55', 'G78', 'G65'), 'F92': ('F90',),
                          'F97': ('F87',), 'F101': ('F105',), 'G95': ('F95',)}
REF = re.compile(r'\$?([A-Z]{1,2})\$?([1-9][0-9]*)')
SUM = re.compile(r'=SUM\(([FG])([1-9][0-9]*):\1([1-9][0-9]*)\)')


def _orden(celda):
    m = REF.fullmatch(celda)
    return (int(m[2]), m[1])


def _importe(v):
    if v is None:
        return None
    if not isinstance(v, str) or not v.strip():
        raise ValueError('Importe INC021 no es texto decimal exacto')
    return decimal_exacto(v, 'INC021', admite_nulo=False)


def _cobertura_canje(control, jornada, fecha):
    """A legacy flag is not proof of coverage. Require the FIX03 contract."""
    if (not isinstance(control, dict) or control.get('completa') is not True
            or control.get('certificado') is not False
            or control.get('id_jornada') != jornada or control.get('fecha_contable') != fecha
            or control.get('unidad') != 'REGISTROS_PERSISTIDOS_COUNT_STAR'):
        return set()
    archivos = control.get('archivos')
    if not isinstance(archivos, list) or len(archivos) != 2:
        return set()
    if any(not isinstance(a, dict) or a.get('completa') is not True
           or a.get('filas_inconsistentes') is not False
           or type(a.get('id_archivo')) is not int or a['id_archivo'] <= 0
           or type(a.get('declarados')) is not int or a['declarados'] < 0
           or type(a.get('registros_validos')) is not int
           or a['registros_validos'] != a['declarados'] for a in archivos):
        return set()
    if {a.get('insumo') for a in archivos} != {'CAET', 'CANT'}:
        return set()
    ids = {a['id_archivo'] for a in archivos}
    return ids if len(ids) == 2 else set()


def _canje(data, por_fila):
    """Collect all 27 producer projections, including outside the 29 accounts."""
    ev = data.get('evidencia_v12', {})
    control = ev.get('control_cobertura_canje')
    ids = _cobertura_canje(control, data['id_jornada'], data['fecha_contable'])
    ids_con_registros = {a['id_archivo'] for a in control['archivos'] if a['declarados'] > 0} if ids else set()
    cuentas = {str(c['cuenta']) for c in data['cuentas']}
    grupos = [(str(c['cuenta']), c.get('evidencia_origen_v12', [])) for c in data['cuentas']]
    grupos.append((None, ev.get('sin_cuenta', [])))
    por = {}
    for cuenta, evidencias in grupos:
        for e in evidencias:
            if e.get('fuente') != 'CREDIBANCO':
                continue
            d = e['detalle']
            if d.get('insumo') != 'CAET/CANT' or d.get('proyeccion_inc021') is None:
                continue
            r = d['proyeccion_inc021']
            celda = r.get('celda') if isinstance(r, dict) else None
            if not isinstance(celda, str) or celda not in REGLAS_CANJE or celda in por:
                raise ValueError('Destino Canje INC021 invalido o duplicado')
            fila = int(celda[1:]); p = por_fila[fila]
            canon = proyectar_medida_actual(p, [], [])
            keys = ('celda', 'cuenta', 'concepto', 'columna_totales', 'unidad',
                    'familia', 'dependencias', 'sin_coincidencia_excel', 'certificado')
            if (e.get('certificado') is not False or e.get('homologado') is not False
                    or r.get('certificado') is not False or d.get('certificable') is True
                    or any(r.get(k) != canon[k] for k in keys)
                    or d.get('cuenta') != p['cuenta'] or d.get('concepto') != p['concepto']
                    or d.get('fila_plantilla') != fila or d.get('formula_plantilla') != p['formula_'+celda[0]]
                    or (cuenta is None and p['cuenta'] in cuentas)
                    or (cuenta is not None and cuenta != p['cuenta'])):
                raise ValueError('Identidad Canje INC021 incompatible: '+celda)
            base, valor = _importe(r.get('valor_base')), _importe(r.get('valor_proyectado'))
            archivos = r.get('archivos')
            if (not isinstance(archivos, list) or any(type(i) is not int or i <= 0 for i in archivos)
                    or len(set(archivos)) != len(archivos) or type(r.get('cobertura_archivos')) is not bool
                    or not isinstance(r.get('estado'), str) or not r['estado']):
                raise ValueError('Trazabilidad Canje INC021 incompatible: '+celda)
            if valor is not None and (base != valor or r['estado'] != 'PROYECCION_NO_HOMOLOGADA'
                    or not r['cobertura_archivos'] or r['dependencias'] or celda in ('F84','G85')
                    or r.get('clave_poblacion') != r['familia']+':'+p['concepto']):
                raise ValueError('Importe Canje INC021 incompatible: '+celda)
            if valor is not None and r['familia'] == 'CUENTA':
                campo = {'IMPORTE_VL_INTERC':'vl_interc','IMPORTE_VL_TOTAL':'vl_total'}[r['unidad']]
                if (_importe(d.get(campo)) != valor or type(d.get('cantidad_operaciones')) is not int
                        or d['cantidad_operaciones'] <= 0):
                    raise ValueError('Medida principal Canje INC021 incompatible: '+celda)
            if _importe(d.get('valor_origen')) != valor:
                raise ValueError('Importe origen y proyeccion Canje distintos: '+celda)
            # Even a valid legacy projection without the complete population
            # control remains evidence only; never turn it into a subtotal.
            acreditado = bool(ids and archivos and set(archivos) <= ids_con_registros and valor is not None)
            base_admitida = bool(celda in ('F57','F92') and ids and archivos
                and set(archivos) <= ids_con_registros and base is not None
                and valor is None and r['cobertura_archivos']
                and r['estado'] == 'DEPENDENCIAS_PENDIENTES'
                and r['clave_poblacion'] == 'CUENTA:'+p['concepto']
                and type(d.get('cantidad_operaciones')) is int
                and d['cantidad_operaciones'] > 0
                and _importe(d.get('vl_interc')) == base)
            por[celda] = dict(deepcopy(r), base_aut063_admitida=base_admitida, formula=p['formula_'+celda[0]],
                              en_catalogo=p['cuenta'] in cuentas,
                              evidencia_admitida=acreditado)
    completa = set(por) == set(REGLAS_CANJE)
    # Do not count one population as two independent operands.
    claves = Counter(r['clave_poblacion'] for r in por.values() if r['evidencia_admitida'] or r['base_aut063_admitida'])
    for r in por.values():
        if (r['evidencia_admitida'] or r['base_aut063_admitida']) and claves[r['clave_poblacion']] != 1:
            r['evidencia_admitida'] = False
            r['base_aut063_admitida'] = False
    if not completa:
        for r in por.values():
            r['evidencia_admitida'] = False
            r['base_aut063_admitida'] = False
    return dict(reglas=[por[c] for c in sorted(por,key=_orden)],
                cobertura_persistida_completa=bool(ids), inventario_completo=completa,
                archivos=sorted(ids), certificado=False)


def _refs(celda, formula):
    if celda in DEPENDENCIAS_ESPECIALES:
        return list(DEPENDENCIAS_ESPECIALES[celda])
    if not formula or '[' in formula or '!' in formula or '#REF!' in formula:
        return []
    m = SUM.fullmatch(formula)
    if m:
        return [m[1]+str(i) for i in range(int(m[2]),int(m[3])+1)
                if m[1]+str(i) not in BLANCOS_ESTRUCTURALES]
    return list(dict.fromkeys(a+b for a,b in REF.findall(formula)))


def construir(data, catalogo, carta, depo, *, ajustes_red=None):
    """Trace 19 objectives and all their current-jornada operands.

    Carta/DEPO inputs have already passed their respective V13 validators.
    No partial sum across different measures, families or HOST sources is
    created here. Only the literal G96=-G95 derivation is additionally admitted.
    """
    if data.get('certificado') is not False:
        raise ValueError('Solo diagnostico INC021')
    filas = catalogo['filas']
    por_fila = {p['fila']:p for p in filas}
    if len(por_fila) != len(filas):
        raise ValueError('Catalogo INC021 con filas duplicadas')
    if any(int(c[1:]) in por_fila for c in BLANCOS_ESTRUCTURALES):
        raise ValueError('Estructura INC021 alterada')
    # Check the literal contracts even when the current jornada has no files.
    for c, (cuenta, formula) in REGLAS_CARTA.items():
        p = por_fila.get(int(c[1:]), {})
        if p.get('cuenta') != cuenta or p.get('formula_'+c[0]) != formula:
            raise ValueError('Catalogo Carta INC021 incompatible: '+c)
    for reglas in (REGLAS_CANJE, REGLAS_DEPO):
        for c, (cuenta, concepto, formula, *_) in reglas.items():
            p = por_fila.get(int(c[1:]), {})
            if p.get('cuenta') != cuenta or p.get('concepto') != concepto or p.get('formula_'+c[0]) != formula:
                raise ValueError('Catalogo INC021 incompatible: '+c)
    if por_fila.get(95, {}).get('formula_G') != '=+IF(F95<0,F95*1,0)' or por_fila.get(96, {}).get('formula_G') != '=-G95':
        raise ValueError('Catalogo derivacion Carta INC021 incompatible')
    cuentas = {str(c['cuenta']) for c in data['cuentas']}
    canje = _canje(data, por_fila)
    pc = {r['celda']:r for r in carta['reglas']}
    pk = {r['celda']:r for r in canje['reglas']}
    pd = defaultdict(list)
    for r in depo['reglas']:
        pd[r['celda']].append(r)
    cobertura_depo = (depo.get('control_cobertura_persistida') or {}).get('completa') is True
    # Explicit server-side input only; never consume arbitrary data payloads.
    ajustes = {}
    if ajustes_red is not None:
        if not isinstance(ajustes_red, list):
            raise ValueError('Contrato ajustes AUT064 invalido')
        for a in ajustes_red:
            if not isinstance(a, dict) or a.get('celda') not in ('F72','F97'):
                raise ValueError('Destino ajuste AUT064 invalido')
            c = a['celda']; cuenta, concepto, _, _ = REGLAS_CANJE[c]
            if (c in ajustes or a.get('cuenta') != cuenta or a.get('concepto') != concepto
                    or a.get('id_jornada') != data['id_jornada']
                    or a.get('fecha_contable') != data['fecha_contable']
                    or a.get('unidad') != 'IMPORTE_AJUSTE_RED_POR_CONCEPTO'
                    or a.get('cobertura_completa') is not True
                    or a.get('certificado') is not False
                    or type(a.get('id_archivo')) is not int or a['id_archivo'] <= 0
                    or not isinstance(a.get('sha256'), str)
                    or not re.fullmatch(r'[0-9a-f]{64}', a['sha256'])
                    or _importe(a.get('importe')) is None):
                raise ValueError('Evidencia ajuste AUT064 incompatible: '+c)
            ajustes[c] = deepcopy(a)
    nodos = {}
    pila = set()

    def visitar(celda):
        if celda in pila:
            raise ValueError('Dependencia circular INC021: '+celda)
        if celda in nodos:
            return nodos[celda]
        pila.add(celda)
        p = por_fila.get(int(REF.fullmatch(celda)[2]), {})
        lado = REF.fullmatch(celda)[1]
        formula = FORMULAS.get(celda) or p.get('formula_'+lado)
        refs = _refs(celda, formula)
        n = dict(celda=celda, cuenta=p.get('cuenta') if lado in ('F','G') else None,
                 formula=formula, dependencias=refs, fuente=None, valor_evidencia=None,
                 valor_contable=None, homologado=False, certificado=False,
                 en_catalogo=p.get('cuenta') in cuentas if lado in ('F','G') else False,
                 estado='PENDIENTE_OPERANDO_JORNADA', candidatos=[])
        if celda in FORMULAS:
            n['estado'] = 'TOTAL_SIN_HOMOLOGACION'
        elif celda == 'G65':
            n['estado'] = 'PENDIENTE_HOMOLOGACION_G65_BATCH_HOST'
        elif celda in REGLAS_CARTA or celda == 'G95':
            n.update(fuente='CARTA_INC021', estado='PENDIENTE_EVIDENCIA_CARTA')
            r = pc.get(celda)
            if r and r['valor'] is not None:
                n.update(valor_evidencia=r['valor'], estado=r['estado'],
                         candidatos=[dict(valor=r['valor'], id_archivo=r['id_archivo'],
                                          sha256=r['sha256'], lineas_origen=r['lineas_origen'])])
        elif celda in REGLAS_CANJE:
            n.update(fuente='CAET/CANT_INC021', estado='PENDIENTE_EVIDENCIA_CANJE')
            r = pk.get(celda)
            if r:
                n['candidatos'] = [deepcopy(r)]
                n['estado'] = r['estado']
                if r['base_aut063_admitida']:
                    n['base_aut063'] = r['valor_base']
                if r['evidencia_admitida']:
                    n['valor_evidencia'] = r['valor_proyectado']
                elif r['valor_proyectado'] is not None:
                    n['estado'] = 'PENDIENTE_COBERTURA_O_INVENTARIO_CANJE'
            if celda in ajustes:
                a = ajustes[celda]
                n.update(fuente='AJUSTE_RED_AUT064', estado='AJUSTE_RED_CANDIDATO',
                         candidatos=[dict(a, valor=a['importe'])])
                if celda == 'F72':
                    n['valor_evidencia'] = a['importe']
                else:
                    n['base_aut064'] = a['importe']
        elif celda in REGLAS_DEPO:
            n.update(fuente='DEPO_INC021', estado='PENDIENTE_EVIDENCIA_DEPO')
            rs = pd.get(celda, [])
            n['candidatos'] = [dict(fuente_host=r['fuente_host'], valor=r['valor_literal'],
                                    estado=r['estado'], dependencias=r['dependencias'],
                                    id_archivo=depo.get('id_archivo')) for r in rs]
            if any(r['fuente_host'] is not None for r in rs):
                n['estado'] = 'PENDIENTE_SELECCION_HOST_NO_SUMAR'
            elif rs:
                r = rs[0]
                n['estado'] = r['estado']
                if celda == 'G116':
                    n['estado'] = 'PENDIENTE_APROBACION_TARIFA_ATM'
                elif cobertura_depo and r['valor_literal'] is not None:
                    n['valor_evidencia'] = r['valor_literal']
                elif r['valor_literal'] is not None:
                    n['estado'] = 'PENDIENTE_COBERTURA_DEPO'
        elif formula:
            n['estado'] = 'PENDIENTE_FORMULA_INTERNA_JORNADA'
        elif lado in ('F','G') and p.get('literal_'+lado) is not None:
            n['estado'] = 'LITERAL_HISTORICO_NO_ACREDITA_JORNADA'
        for ref in refs:
            visitar(ref)
        # Explicitly verified original derivation only. Never use literal G65,
        # historical F90, missing refs or different HOST candidates here.
        if celda == 'G96' and formula == '=-G95' and nodos['G95']['valor_evidencia'] is not None:
            with localcontext() as ctx:
                valor = _importe(nodos['G95']['valor_evidencia'])
                ctx.prec = max(28,len(valor.as_tuple().digits)+2)
                n.update(fuente='CARTA_INC021', valor_evidencia=format(-valor,'f'),
                         estado='DERIVACION_LITERAL_NO_HOMOLOGADA')
        pila.remove(celda)
        nodos[celda] = n
        return n

    externas = set(REGLAS_CARTA) | set(REGLAS_CANJE) | set(REGLAS_DEPO)

    def hojas(celda):
        """Unique unresolved operands and available evidence, no repeated sum."""
        visitados = set(); pendientes = set(); disponibles = set()
        def recorrer(c):
            if c in visitados:
                return
            visitados.add(c)
            n = nodos[c]
            if n['valor_evidencia'] is not None:
                disponibles.add(c)
            elif c not in FORMULAS:
                pendientes.add(c)
            for d in n['dependencias']:
                recorrer(d)
        recorrer(celda)
        return (sorted(disponibles,key=_orden), sorted(pendientes,key=_orden),
                sorted(visitados & externas,key=_orden))

    objetivos = []
    for celda in CELDAS_OBJETIVO:
        n = visitar(celda)
        disponibles, pendientes, ext = hojas(celda)
        objetivos.append(dict(celda=celda, formula=FORMULAS[celda], dependencias=n['dependencias'],
                              celdas_con_evidencia=disponibles, celdas_pendientes=pendientes,
                              celdas_externas=ext,
                              valor_subtotal=None, valor_contable=None, certificado=False, homologado=False,
                              estado='PENDIENTE_OPERANDOS_Y_HOMOLOGACION' if pendientes
                              else 'OPERANDOS_DIAGNOSTICOS_SIN_HOMOLOGACION'))
    if len(externas)!=50 or not externas <= nodos.keys():
        raise ValueError('Grafo INC021 sin las 50 celdas externas')
    # AUT06: complementary Carta controls, without changing the 19 legacy objectives.
    from app.services.fase2.carta_aut04 import FORMULAS as CARTA_FORMULAS, validar_extension
    ext = validar_extension(carta.get('totales_aut04'))
    adicionales = []
    if ext is not None:
        if (carta.get('id_jornada') != data['id_jornada'] or
                carta.get('fecha_contable') != data['fecha_contable']):
            raise ValueError('Jornada AUT06 incompatible')
        for c in ('I40','I90','H40','H90','J40','J90'):
            if c in nodos:
                raise ValueError('Destino AUT06 duplicado: '+c)
            r = ext['reglas'].get(c)
            f = CARTA_FORMULAS[c]
            refs = _refs(c, f)
            if any(ref not in nodos for ref in refs):
                raise ValueError('Dependencia AUT06 ausente: '+c)
            nodos[c] = dict(celda=c, cuenta=None, formula=f, dependencias=refs,
                            fuente='CARTA_AUT04' if r else 'DERIVACION_AUT06',
                            valor_evidencia=r['valor'] if r else None,
                            valor_contable=None, homologado=False, certificado=False,
                            en_catalogo=False, estado=r['estado'] if r else 'PENDIENTE_OPERANDOS_JORNADA',
                            candidatos=[])
            adicionales.append(dict(celda=c, formula=f))
    nodos_base = set(nodos)
    # AUT06.2: preserve the legacy objective contract; L162 is a manual
    # operand and must not be inferred from a historical literal.
    for c, f in (('L162', None), ('I162', '=+L162'),
                 ('H162', '=+G207+G134-F207-F134'),
                 ('J162', '=+H162+I162'), ('G212', '=+G211+J162')):
        refs = _refs(c, f)
        if c in nodos:
            if nodos[c]['formula'] != f or nodos[c]['dependencias'] != refs:
                raise ValueError('Contrato AUT062 incompatible: '+c)
        else:
            if any(ref not in nodos for ref in refs):
                raise ValueError('Dependencia AUT062 ausente: '+c)
            nodos[c] = dict(celda=c, cuenta=None, formula=f, dependencias=refs,
                            fuente='DERIVACION_AUT062', valor_evidencia=None,
                            valor_contable=None, homologado=False, certificado=False,
                            en_catalogo=False, estado='PENDIENTE_OPERANDO_JORNADA', candidatos=[])
    adicionales_062 = [dict(celda=c, formula=nodos[c]['formula'])
                        for c in ('H162','I162','J162','G212')]
    return dict(objetivos_aut062=adicionales_062, objetivos_aut06=adicionales, version=VERSION,id_jornada=data['id_jornada'],fecha_contable=data['fecha_contable'],
                certificado=False,homologado=False,canje=canje,objetivos=objetivos,
                nodos=[nodos[c] for c in sorted(nodos_base,key=_orden)],
                nodos_aut062=[nodos[c] for c in sorted(set(nodos)-nodos_base,key=_orden)],
                resumen=dict(objetivos=len(objetivos), celdas_externas=len(externas),
                             externas_con_evidencia=sum(nodos[c]['valor_evidencia'] is not None for c in externas),
                             externas_pendientes=sum(nodos[c]['valor_evidencia'] is None for c in externas),
                             por_fuente={'CARTA':len(REGLAS_CARTA),'CAET_CANT':len(REGLAS_CANJE),'DEPO':len(REGLAS_DEPO)},
                             estados=dict(sorted(Counter(nodos[c]['estado'] for c in externas).items()))))
