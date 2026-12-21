"""Current-jornada arithmetic, explicitly separate from accounting approval."""
from decimal import Decimal, InvalidOperation, localcontext
import re
import json


def calcular(grafo):
    inventario = grafo['nodos'] + grafo.get('nodos_aut062', [])
    nodos = {n['celda']: n for n in inventario}
    if len(nodos) != len(inventario):
        raise ValueError('Nodos duplicados')
    resultados = {}
    def resolver(celda, pila=()):
        if celda in pila:
            raise ValueError('Dependencia circular')
        if celda in resultados:
            return resultados[celda]
        n = nodos[celda]
        valor = n.get('valor_evidencia')
        refs = n.get('dependencias', [])
        formula = n.get('formula') or ''
        if valor is not None:
            if isinstance(valor, (bool, float)):
                raise ValueError('Importe no exacto')
            try: valor = Decimal(valor)
            except (InvalidOperation, TypeError): raise ValueError('Importe invalido')
            if not valor.is_finite(): raise ValueError('Importe no finito')
            r = (valor, set())
        elif celda in ('F57','F92') and n.get('base_aut063') is not None:
            from app.services.fase2.totales_credibanco_inc46_fix import REGLAS_MEDIDAS_ACTUALES
            expected = ['I55','G78','G65'] if celda == 'F57' else ['F90']
            if formula != REGLAS_MEDIDAS_ACTUALES[celda][2] or refs != expected:
                raise ValueError('Contrato AUT063 incompatible')
            base = n['base_aut063']
            if not isinstance(base, str): raise ValueError('Base AUT063 no exacta')
            base = Decimal(base)
            if not base.is_finite(): raise ValueError('Base AUT063 no finita')
            partes = [resolver(c, pila+(celda,)) for c in refs]
            faltan = set().union(*(x[1] for x in partes))
            with localcontext() as ctx:
                ctx.prec = 80
                r = (None, faltan) if faltan else (base + sum((x[0] for x in partes), Decimal(0)) if celda == 'F57' else base-partes[0][0], set())
        elif celda == 'F97' and n.get('base_aut064') is not None:
            from app.services.fase2.totales_credibanco_inc46_fix import REGLAS_MEDIDAS_ACTUALES
            if formula != REGLAS_MEDIDAS_ACTUALES['F97'][2] or refs != ['F87']:
                raise ValueError('Contrato AUT064 incompatible')
            base = n['base_aut064']
            if not isinstance(base, str): raise ValueError('Base AUT064 no exacta')
            base = Decimal(base)
            if not base.is_finite(): raise ValueError('Base AUT064 no finita')
            v, faltan = resolver('F87', pila+(celda,))
            with localcontext() as ctx:
                ctx.prec = 80
                r = (None, faltan) if faltan else (base-v, set())
        elif celda == 'G95' and formula == '=+IF(F95<0,F95*1,0)' and refs == ['F95']:
            v, faltan = resolver('F95', pila+(celda,))
            r = (None, faltan) if faltan else (min(v, Decimal(0)), set())
        elif refs and re.fullmatch(r'=\+?[+-]?[A-Z]+[0-9]+(?:[+-][A-Z]+[0-9]+)*', formula) and not formula.startswith('=SUM'):
            terms = re.findall(r'([+-]?)([A-Z]+[0-9]+)', formula[1:])
            if list(dict.fromkeys(c for _, c in terms)) != refs:
                raise ValueError('Dependencias incompatibles')
            partes = [(signo, resolver(c, pila+(celda,))) for signo,c in terms]
            faltan = set().union(*(x[1] for _,x in partes))
            with localcontext() as ctx:
                ctx.prec = 80
                r = (None, faltan) if faltan else (sum((-x[0] if signo == '-' else x[0] for signo,x in partes), Decimal(0)), set())
        elif refs and (formula.startswith('=SUM(') or formula == '=+' + '+'.join(refs) or formula == '=+' + refs[0] or formula == '=-'+refs[0] or formula == '=+F210-G210'):
            # SUM only accepts the literal range represented by the graph.
            if formula.startswith('=SUM('):
                m = re.fullmatch(r'=SUM\(([FG])(\d+):\1(\d+)\)', formula)
                if not m: return None, {celda}
                expected = [m[1]+str(i) for i in range(int(m[2]),int(m[3])+1) if m[1]+str(i) not in ('F109','G109','F129','G129')]
                if refs != expected: raise ValueError('Rango incompatible')
            partes = [resolver(x, pila+(celda,)) for x in refs]
            faltan = set().union(*(x[1] for x in partes))
            if faltan: r = (None, faltan)
            else:
                valores = [x[0] for x in partes]
                with localcontext() as ctx:
                    ctx.prec = 80
                    v = valores[0]-valores[1] if formula == '=+F210-G210' else -valores[0] if formula.startswith('=-') else sum(valores, Decimal(0))
                r = (v, set())
        elif n.get('estado') == 'PENDIENTE_FORMULA_INTERNA_JORNADA' and refs:
            from app.services.fase2.aut069_aritmetica import evaluar
            partes = {c: resolver(c, pila+(celda,)) for c in refs}
            faltan = set().union(*(x[1] for x in partes.values()))
            r = (None, faltan) if faltan else (evaluar(formula, refs, {c:x[0] for c,x in partes.items()}), set())
            if r[0] is None and not r[1]: r = (None, {celda})
        else: r = (None, {celda})
        resultados[celda] = r
        return r
    # Partial arithmetic is separate from the definitive amount. Unknown leaves
    # are omitted, never recorded as zero or admitted as accounting evidence.
    parciales = {}
    def parcial(c):
        if c in parciales: return parciales[c]
        v, faltan = resolver(c)
        if v is not None:
            r = (v, {c})
        else:
            n = nodos[c]; f = n.get('formula') or ''; refs = n.get('dependencias', [])
            terms = []
            if re.fullmatch(r'=SUM\(([FG])(\d+):\1(\d+)\)', f):
                terms = [('+', x) for x in refs]
            elif re.fullmatch(r'=\+?[+-]?[A-Z]+[0-9]+(?:[+-][A-Z]+[0-9]+)*', f):
                terms = re.findall(r'([+-]?)([A-Z]+[0-9]+)', f[1:])
            partes = [(signo, parcial(x)) for signo,x in terms]
            with localcontext() as ctx:
                ctx.prec = 80
                r = (sum((-a[0] if signo == '-' else a[0] for signo,a in partes if a[1]), Decimal(0)), set().union(*(a[1] for _,a in partes)))
        parciales[c] = r
        return r
    filas = []
    for o in grafo['objetivos'] + grafo.get('objetivos_aut06', []) + grafo.get('objetivos_aut062', []):
        c = o['celda']; v, faltan = resolver(c)
        filas.append(dict(celda=c, formula=o['formula'], importe=None if v is None else format(v,'f'), faltantes=sorted(faltan), estado='CALCULADO_NO_HOMOLOGADO' if v is not None else 'PENDIENTE_OPERANDOS', certificado=False, homologado=False))
    for fila in filas:
        v, incluidos = parcial(fila['celda'])
        fila['importe_parcial_qa'] = format(v,'f') if incluidos else None
        fila['celdas_incluidas_qa'] = sorted(incluidos)
        fila['parcial_no_es_total'] = fila['importe'] is None
    operandos = []
    for c,n in nodos.items():
        v, faltan = resolver(c)
        candidatos = []
        for e in n.get('candidatos', []):
            for campo in ('valor', 'valor_base', 'valor_proyectado'):
                if e.get(campo) is not None:
                    candidatos.append(dict(campo=campo, importe=str(e[campo]), fuente=e.get('fuente_host') or n.get('fuente'), estado=e.get('estado'), id_archivo=e.get('id_archivo'), archivos=e.get('archivos')))
        if v is not None or candidatos:
            operandos.append(dict(celda=c, cuenta=n.get('cuenta'), importe=None if v is None else format(v,'f'), candidatos=candidatos, estado='CALCULADO_NO_HOMOLOGADO' if v is not None else n.get('estado'), certificado=False))
    return dict(filas=filas, operandos=operandos, certificado=False, imputado=False)


def agregar_hoja(w, cierre):
    s=w.create_sheet('CIERRE MONETARIO QA')
    s.append(['Celda','Formula original','Importe candidato exacto','Operandos pendientes','Estado','Importe parcial QA (no total)','Celdas incluidas'])
    for r in cierre['filas']:
        s.append([r['celda'],r['formula'],r['importe'],', '.join(r['faltantes']),r['estado'],r.get('importe_parcial_qa'),', '.join(r.get('celdas_incluidas_qa',[]))])
        for c in s[s.max_row]:
            if isinstance(c.value,str): c.data_type='s'
    s.append([])
    s.append(['Celda','Cuenta','Importe resuelto','Candidatos (no sumar)','Estado'])
    for r in cierre.get('operandos', []):
        s.append([r['celda'],r['cuenta'],r['importe'],json.dumps(r['candidatos'],ensure_ascii=False),r['estado']])
        for c in s[s.max_row]:
            if isinstance(c.value,str): c.data_type='s'
    s.freeze_panes='A2'; s.auto_filter.ref=s.dimensions
    for col, ancho in zip('ABCDE',(14,36,28,70,35)): s.column_dimensions[col].width=ancho
