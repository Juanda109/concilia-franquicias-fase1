"""003B: evidencia descriptiva PMD, sin asignar importes ni homologar."""
from collections import Counter, defaultdict


def conceptos_pmd(filas, correspondencias=()):
    por_nivel = defaultdict(list)
    for f in filas:
        if not f.get('ES_CONTROL'):
            por_nivel[str(f['NIVEL']).strip()].append(f)
    usos = Counter(str(c['codigo_operacion']).strip() for c in correspondencias)
    asociados = []
    vinculados = set()
    for c in correspondencias:
        codigo = str(c['codigo_operacion']).strip()
        cuenta = str(c.get('cuenta_contable') or '').strip()
        if not cuenta.isdigit():
            continue
        registros = por_nivel[codigo]
        unico = len(registros) == 1 and usos[codigo] == 1
        f = registros[0] if unico else {}
        if unico:
            vinculados.add(codigo)
        asociados.append(dict(cuenta=cuenta, codigo=codigo,
            concepto=f.get('PRODUCTO_SERVICIO') or c.get('nombre_operacion'),
            centro=c.get('centro_costos'), insumo='PMD',
            cantidad_operaciones=None,
            cantidad_debito=f.get('DEBITO_CANTIDAD'),
            cantidad_credito=f.get('CREDITO_CANTIDAD'),
            id_archivo=f.get('id_archivo'), referencia=f.get('numero_linea'),
            fila_catalogo=c.get('fila_excel'),
            estado_concepto='CUENTA_CANDIDATA_NO_HOMOLOGADA' if unico else
                'CORRESPONDENCIA_AMBIGUA' if registros else 'CATALOGO_SIN_MOVIMIENTOS',
            certificado=False))
    pendientes = [dict(cuenta=None, codigo=nivel, concepto=f.get('PRODUCTO_SERVICIO'),
        insumo='PMD', cantidad_debito=f.get('DEBITO_CANTIDAD'),
        cantidad_credito=f.get('CREDITO_CANTIDAD'), id_archivo=f['id_archivo'],
        referencia=f['numero_linea'], estado_concepto='SIN_ASIGNACION_CONTABLE', certificado=False)
        for nivel, registros in por_nivel.items() if nivel not in vinculados for f in registros]
    return asociados, pendientes
