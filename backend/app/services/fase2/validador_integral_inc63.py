"""INC63: diagnóstico reproducible VALIDADOR Redeban. No certifica contabilidad.

Módulo aditivo: no modifica el contrato maestro ni requiere conexión a DB.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

ORIGEN = 'E3:U3245'
DESTINO = 'C3:F17'
CAMPOS = ('debito', 'credito', 'neto')


def _decimal(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError('Importe booleano')
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'Importe invalido: {value!r}') from exc
    if not result.is_finite():
        raise ValueError('Importe no finito')
    return result


def _nivel(value):
    return str(value).strip() if value is not None and str(value).strip() else None


def _suma(value):
    return value if value is not None else Decimal(0)


def _decodificar(field, item):
    if type(item).__name__ == 'Missing':
        return None
    if type(item).__name__ == 'Index':
        shared = field.sharedItems
        items = getattr(shared, '_fields', []) if shared is not None else []
        if not isinstance(item.v, int) or not 0 <= item.v < len(items):
            raise ValueError('Indice de cache invalido')
        item = items[item.v]
    return None if type(item).__name__ == 'Missing' else getattr(item, 'v', None)


def _agrupar(filas):
    grupos = defaultdict(lambda: {'debito': Decimal(0), 'credito': Decimal(0), 'neto': Decimal(0), 'filas': []})
    sin_nivel = []
    inconsistencias = []
    vistas = set()
    for fila in filas:
        n = fila['fila_excel']
        if n in vistas:
            raise ValueError(f'Fila duplicada: {n}')
        vistas.add(n)
        nivel = _nivel(fila['nivel_1'])
        valores = {campo: _decimal(fila.get(campo)) for campo in CAMPOS}
        if nivel is None:
            sin_nivel.append({'fila_excel': n, 'codigo_operacion': fila.get('codigo_operacion'),
                              **{f'{k}_original': None if v is None else str(v) for k, v in valores.items()},
                              'certificado': False})
            continue
        grupo = grupos[nivel]
        for campo in CAMPOS:
            grupo[campo] += _suma(valores[campo])
        grupo['filas'].append(n)
        if all(v is not None for v in valores.values()):
            delta = valores['neto'] - valores['debito'] - valores['credito']
            if delta:
                inconsistencias.append({'fila_excel': n, 'nivel': nivel, 'diferencia': str(delta)})
    return grupos, sin_nivel, inconsistencias


def _filas_estructura(ws):
    filas = []
    for n, values in enumerate(ws.iter_rows(min_row=4, max_row=3245, min_col=5, max_col=16, values_only=True), 4):
        filas.append({'fila_excel': n, 'tipo_operacion': values[0], 'codigo_operacion': values[1],
                      'nivel_1': values[2], 'debito': values[9], 'credito': values[10], 'neto': values[11]})
    return filas


def _filas_cache(pivot):
    cache = pivot.cache
    fields = cache.cacheFields
    min_col, min_row, max_col, max_row = range_boundaries(cache.cacheSource.worksheetSource.ref)
    registros = cache.records.r
    if len(registros) != max_row - min_row:
        raise ValueError('Cantidad cache inconsistente con origen')
    result = []
    for i, registro in enumerate(registros):
        raw = registro._fields
        result.append({'fila_excel': min_row + 1 + i,
                       'codigo_operacion': _decodificar(fields[1], raw[1]),
                       'nivel_1': _decodificar(fields[2], raw[2]),
                       'debito': _decodificar(fields[9], raw[9]),
                       'credito': _decodificar(fields[10], raw[10]),
                       'neto': _decodificar(fields[11], raw[11])})
    return result


def _comparar_filas(actual, historico):
    if len(actual) != len(historico):
        raise ValueError('Longitudes cache/origen distintas')
    diferentes = 0
    celdas = 0
    niveles = 0
    ejemplos = []
    for a, b in zip(actual, historico):
        if a['fila_excel'] != b['fila_excel']:
            raise ValueError('Desalineacion de filas cache/origen')
        if _nivel(a['nivel_1']) != _nivel(b['nivel_1']):
            niveles += 1
        diferencias = {}
        for campo in CAMPOS:
            va, vb = _decimal(a[campo]), _decimal(b[campo])
            if _suma(va) != _suma(vb):
                celdas += 1
                diferencias[campo] = {'actual': None if va is None else str(va), 'cache': None if vb is None else str(vb)}
        if diferencias:
            diferentes += 1
            if len(ejemplos) < 20:
                ejemplos.append({'fila_excel': a['fila_excel'], 'nivel': _nivel(a['nivel_1']), 'diferencias': diferencias})
    return {'filas_monetarias_diferentes': diferentes, 'celdas_monetarias_diferentes': celdas,
            'niveles_diferentes_normalizados': niveles, 'ejemplos': ejemplos}


def _indice_pmd(registros):
    indice = {}
    for f in registros:
        if f.get('ES_CONTROL'):
            continue
        codigo = _nivel(f.get('NIVEL'))
        if codigo in indice:
            raise ValueError(f'Nivel PMD duplicado: {codigo}')
        if codigo is not None:
            indice[codigo] = f
    return indice


def diagnosticar_plantilla(ruta, registros_pmd=None, periodos_compatibles=False):
    """Diagnóstico autónomo; PMD puede suministrarse desde parser/repo existente.

    No asocia automáticamente jornadas con fechas distintas.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ValueError('Plantilla inexistente')
    version = sha256(ruta.read_bytes()).hexdigest()
    libro = load_workbook(ruta, read_only=False, data_only=True, keep_links=False)
    try:
        pivotes = [p for p in libro['VALIDADOR']._pivots
                   if p.cache.cacheSource.worksheetSource.sheet == 'ESTRUCTURA'
                   and p.cache.cacheSource.worksheetSource.ref == ORIGEN
                   and p.location.ref == DESTINO]
        if len(pivotes) != 1:
            raise ValueError('Pivote principal no identificado de forma unica')
        actual = _filas_estructura(libro['ESTRUCTURA'])
        historico = _filas_cache(pivotes[0])
        grupos, sin_nivel, inconsistencias = _agrupar(actual)
        cache_grupos, _, _ = _agrupar(historico)
        auditoria = _comparar_filas(actual, historico)
        pmd = _indice_pmd(registros_pmd) if registros_pmd is not None else None
        resultados = []
        for n in range(5, 17):
            ws = libro['VALIDADOR']
            nivel = _nivel(ws[f'C{n}'].value)
            if nivel is None:
                raise ValueError(f'Nivel VALIDADOR ausente en fila {n}')
            actual_g = grupos.get(nivel, {})
            cache_g = cache_grupos.get(nivel, {})
            valores = {k: _suma(actual_g.get(k)) for k in CAMPOS}
            cache_valores = {k: _suma(cache_g.get(k)) for k in CAMPOS}
            almacenados = {k: _decimal(ws[f'{c}{n}'].value) for k, c in zip(CAMPOS, 'DEF')}
            diferencias_cache_validador = {k: str(cache_valores[k] - _suma(almacenados[k])) for k in CAMPOS}
            entrada = {'nivel': nivel, 'fila_validador': n,
                       'estructura_actual': {k: str(v) for k, v in valores.items()},
                       'cache': {k: str(v) for k, v in cache_valores.items()},
                       'validador_almacenado': {k: None if v is None else str(v) for k, v in almacenados.items()},
                       'diferencia_cache_validador': diferencias_cache_validador,
                       'diferencia_cache_estructura': {k: str(cache_valores[k] - valores[k]) for k in CAMPOS},
                       'filas_origen': actual_g.get('filas', []), 'certificado': False}
            if pmd is not None:
                origen = pmd.get(nivel)
                if origen is None:
                    entrada['control_pmd'] = {'estado': 'NIVEL_PMD_AUSENTE', 'certificado': False}
                else:
                    medidas = {}
                    for nombre, campo in [('H', 'DEBITO_NETO'), ('I', 'CREDITO_NETO'), ('J', 'TOTAL')]:
                        valor = _decimal(origen.get(campo))
                        medidas[nombre] = None if valor is None else str(valor)
                    # PMD!C:N indices 6,11,12: DEBITO_NETO, CREDITO_NETO, TOTAL.
                    # El Excel usa L = F + J, donde F es el VALIDADOR almacenado.
                    j = _decimal(origen.get('TOTAL'))
                    l_actual = valores['neto'] + j if j is not None and periodos_compatibles else None
                    l_historico = _suma(almacenados['neto']) + j if j is not None and periodos_compatibles else None
                    entrada['control_pmd'] = {'estado': ('CALCULO_DIAGNOSTICO' if periodos_compatibles and j is not None
                                                          else 'PERIODOS_NO_CONFIRMADOS'),
                                              'medidas': medidas,
                                              'L_estructura_actual': None if l_actual is None else str(l_actual),
                                              'L_validador_historico': None if l_historico is None else str(l_historico),
                                              'certificado': False}
            resultados.append(entrada)
        return {'version_catalogo': version, 'origen': f'ESTRUCTURA!{ORIGEN}',
                'cantidad_registros': len(actual), 'niveles': resultados,
                'filas_sin_nivel': sin_nivel, 'inconsistencias_fila': inconsistencias,
                'auditoria_cache': auditoria, 'estado': 'DIAGNOSTICO_NO_HOMOLOGADO', 'certificado': False}
    finally:
        libro.close()
