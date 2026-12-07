"""FIX07: lineage of PMD persisted rows and literal ESTRUCTURA operands.

Counts and amounts are diagnostic. Parent and child levels, quantities
repeated in A/B/C and Host sources are never summed by this module.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date
import re
from app.services.fase2.motor_pmd_inc58 import decimal_exacto, normalizar_nivel
from app.services.fase2.integracion_excepcionales_inc65 import COLUMNAS_PMD
from app.services.fase2.excepcionales_redeban_inc65 import INDICES as EXCEPCIONES
from app.services.fase2.excepciones_estructura_inc60 import INDICES, clasificar
from app.services.fase2.cantidades_redeban_inc61 import comparar_cantidad

META = ('id_jornada', 'fecha_contable', 'checksum_sha256', 'total_registros_declarados')


def cobertura(filas, jornada):
    """Only the repeatable-read repository supplies file declaration metadata."""
    if type(jornada) is not int or jornada <= 0:
        raise ValueError('Jornada PMD invalida')
    r = dict(id_jornada=jornada, fecha_contable=None, id_archivo=None,
             checksum_sha256=None, declarados=None, persistidos=len(filas),
             controles=sum(f.get('ES_CONTROL') is True for f in filas),
             completa=False, cobertura_original=False, certificado=False,
             estado='SIN_PMD' if not filas else 'COBERTURA_NO_ACREDITADA')
    if not any(k in f for f in filas for k in META):
        return r
    if not all(all(k in f for k in META) for f in filas):
        raise ValueError('Metadatos PMD incompletos')
    a = filas[0]
    if (type(a['id_archivo']) is not int or a['id_archivo'] <= 0
            or type(a['id_jornada']) is not int or a['id_jornada'] != jornada
            or not isinstance(a['fecha_contable'], str)
            or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', a['fecha_contable'])
            or not isinstance(a['checksum_sha256'], str)
            or not re.fullmatch(r'[0-9a-f]{64}', a['checksum_sha256'])
            or type(a['total_registros_declarados']) is not int
            or a['total_registros_declarados'] != len(filas)):
        raise ValueError('Identidad o cobertura PMD incompatible')
    date.fromisoformat(a['fecha_contable'])
    lineas = set()
    for f in filas:
        if (type(f.get('id_archivo')) is not int or type(f.get('id_jornada')) is not int
                or type(f.get('total_registros_declarados')) is not int
                or any(f[k] != a[k] for k in (*META, 'id_archivo'))
                or type(f.get('numero_linea')) is not int or f['numero_linea'] <= 0
                or f['numero_linea'] in lineas or type(f.get('ES_CONTROL')) is not bool):
            raise ValueError('Detalle PMD inconsistente')
        lineas.add(f['numero_linea'])
    r.update(fecha_contable=a['fecha_contable'], id_archivo=a['id_archivo'],
             checksum_sha256=a['checksum_sha256'], declarados=a['total_registros_declarados'],
             completa=True, estado='COBERTURA_PERSISTIDA_COMPLETA')
    return r


def trazar(catalogo, proyeccion, filas):
    """Bind amounts to exact source measure indices, not category aliases.

    Rows without a PMD candidate remain counted but do not invent evidence.
    Literal rules with multiple PMD matches remain unresolved.
    """
    reglas = {r['fila_excel']: r for r in catalogo['registros']}
    resultados = proyeccion['filas']
    if (len(reglas) != len(catalogo['registros']) or len(resultados) != len(reglas)
            or set(reglas) != {r['fila_excel'] for r in resultados}
            or proyeccion.get('certificado') is not False
            or proyeccion['version_catalogo'] != catalogo['version_catalogo']):
        raise ValueError('Inventario PMD/ESTRUCTURA incompatible')
    niveles = defaultdict(list)
    for f in filas:
        if not f.get('ES_CONTROL'):
            niveles[normalizar_nivel(f['NIVEL'])].append(f)
    estados = Counter()
    detalle = []
    usos = defaultdict(list)
    for p in resultados:
        r = reglas[p['fila_excel']]
        if (p['codigo_operacion'] != r['codigo_operacion'] or p['categoria'] != r['categoria']
                or p['cuenta_contable'] != r['cuenta_contable'] or p.get('certificado') is not False
                or p.get('id_jornada') != proyeccion['id_jornada']
                or p.get('version_catalogo') != catalogo['version_catalogo']):
            raise ValueError('Regla PMD/ESTRUCTURA incompatible')
        estados[p['estado']] += 1
        clas = clasificar(r)
        indices = clas['indices']
        permitido = (clas['estado'] == 'FORMULA_ESTANDAR' and indices == INDICES[r['categoria']]
                    or clas['estado'] == 'FORMULA_EXCEPCIONAL_PENDIENTE'
                    and indices == EXCEPCIONES.get(r['fila_excel']))
        if not permitido:
            if p['neto_diagnostico'] is not None:
                raise ValueError('Formula PMD no acreditada con importe')
            continue
        codigo = normalizar_nivel(r['codigo_operacion'])
        for i in indices:
            usos[(codigo, i)].append(r['fila_excel'])
        candidatas = niveles.get(codigo, [])
        if len(candidatas) != 1:
            if p['neto_diagnostico'] is not None:
                raise ValueError('Neto PMD sin origen univoco')
            if not candidatas:
                continue
        fuente = candidatas[0] if len(candidatas) == 1 else None
        operandos = []
        for lado, indice, signo in zip(('DEBITO','CREDITO'), indices, (1,-1)):
            medida = COLUMNAS_PMD[indice-1]
            v = fuente.get(medida) if fuente is not None else None
            operandos.append(dict(lado=lado, indice=indice, medida=medida, signo=signo,
                                 valor=None if v is None else str(decimal_exacto(v))))
        valores = [o['valor'] for o in operandos]
        if fuente is not None and all(v is not None for v in valores):
            neto = decimal_exacto(valores[0]) - decimal_exacto(valores[1])
            if p['estado'] != 'CALCULO_DIAGNOSTICO' or p['neto_diagnostico'] is None or decimal_exacto(p['neto_diagnostico']) != neto:
                raise ValueError('Neto PMD contradice operandos literales')
        elif p['neto_diagnostico'] is not None or p['estado'] == 'CALCULO_DIAGNOSTICO':
            raise ValueError('Neto PMD con operando ausente')
        cantidades = [comparar_cantidad(r, fuente or {}, lado) for lado in ('DEBITO','CREDITO')
                      if ('cantidad_debito_formula' if lado == 'DEBITO' else 'cantidad_credito_formula') in r]
        detalle.append(dict(fila_excel=r['fila_excel'], cuenta=r['cuenta_contable'],
            nivel=codigo, categoria=r['categoria'], estado=p['estado'], neto=p['neto_diagnostico'],
            origenes=[dict(id_archivo=f.get('id_archivo'), linea=f.get('numero_linea'),
                           producto_servicio=f.get('PRODUCTO_SERVICIO'), nivel=codigo) for f in candidatas],
            operandos=operandos, cantidades=cantidades, certificado=False, homologado=False))
    reuso=[dict(nivel=n, indice=i, filas=fs) for (n,i),fs in sorted(usos.items()) if len(fs)>1]
    return dict(version_catalogo=catalogo['version_catalogo'], cantidad_reglas=len(reglas),
                estados=dict(sorted(estados.items())), reglas_con_candidatos=len(detalle),
                reglas_sin_candidatos_o_no_aplicables=len(reglas)-len(detalle),
                operandos_reutilizados=reuso, detalle=detalle, certificado=False)


def preparar(control, jornada, fecha):
    if control is None:
        return None
    c = control.get('cobertura', {})
    if (control.get('certificado') is not False or c.get('certificado') is not False
            or c.get('id_jornada') != jornada or type(c.get('completa')) is not bool
            or c.get('cobertura_original') is not False
            or c.get('fecha_contable') not in (None, str(fecha))
            or c['completa'] and (c.get('fecha_contable') != str(fecha)
                                 or type(c.get('declarados')) is not int
                                 or c['declarados'] != c.get('persistidos') or c['declarados'] <= 0)):
        raise ValueError('Cobertura PMD FIX07 incompatible')
    for k in ('persistidos','controles'):
        if type(c.get(k)) is not int or c[k] < 0:
            raise ValueError('Conteo PMD invalido')
    if c['controles'] > c['persistidos']:
        raise ValueError('Conteo de controles PMD invalido')
    if c['completa'] and (type(c.get('id_archivo')) is not int or c['id_archivo'] <= 0
                         or not isinstance(c.get('checksum_sha256'), str)
                         or not re.fullmatch(r'[0-9a-f]{64}', c['checksum_sha256'])):
        raise ValueError('Identidad PMD invalida')
    t = control.get('trazabilidad')
    if t is not None:
        if (t.get('certificado') is not False or not isinstance(t.get('detalle'), list)
                or t.get('reglas_con_candidatos') != len(t['detalle'])
                or t.get('cantidad_reglas') != sum(t['estados'].values())
                or len({r['fila_excel'] for r in t['detalle']}) != len(t['detalle'])
                or any(r.get('certificado') is not False or r.get('homologado') is not False for r in t['detalle'])):
            raise ValueError('Trazabilidad PMD FIX07 incompatible')
        for r in t['detalle']:
            ops, origenes = r['operandos'], r['origenes']
            ids = EXCEPCIONES.get(r['fila_excel'], INDICES.get(r['categoria']))
            if (ids is None or len(ops) != 2 or not origenes
                    or [o['indice'] for o in ops] != list(ids)
                    or [o['signo'] for o in ops] != [1,-1]
                    or [o['lado'] for o in ops] != ['DEBITO','CREDITO']
                    or any(o['medida'] != COLUMNAS_PMD[o['indice']-1] for o in ops)
                    or any(o.get('nivel') != r['nivel'] for o in origenes)):
                raise ValueError('Operandos PMD FIX07 incompatibles')
            if c['completa'] and any(o.get('id_archivo') != c['id_archivo']
                    or type(o.get('linea')) is not int or o['linea'] <= 0 for o in origenes):
                raise ValueError('Origen PMD FIX07 diferente del archivo vigente')
            valores = [None if o['valor'] is None else decimal_exacto(o['valor']) for o in ops]
            if r['estado'] == 'CALCULO_DIAGNOSTICO':
                if (len(origenes)!=1 or any(v is None for v in valores) or r['neto'] is None
                        or decimal_exacto(r['neto']) != valores[0]-valores[1]):
                    raise ValueError('Neto PMD FIX07 incompatible')
            elif r['neto'] is not None or (len(origenes)!=1 and any(v is not None for v in valores)):
                raise ValueError('Importe PMD sin evidencia univoca')
    return deepcopy(control)
