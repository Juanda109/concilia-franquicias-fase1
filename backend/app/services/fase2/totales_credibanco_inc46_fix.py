"""Reproduccion verificable de TOTALES A3:D10 (pivot1) para Credibanco.
Referencia Excel solo documental; no requiere archivo XLSX en produccion.
No certifica equivalencia con jornada diferente ni ejecuta cruces Host.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re

def numero(valor, campo):
    if valor is None or isinstance(valor, bool):
        return None
    try:
        d = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{campo}: dato no numerico") from None
    if not d.is_finite():
        raise ValueError(f"{campo}: valor no finito")
    return d

def construir_totales(detalles):
    """Columnas A concepto, B COUNT(TIPO), C SUM(VL INTERC), D SUM(VL TOTAL).
    El conteo solo incluye TIPO no vacio. La suma ignora nulos, pero un
    grupo sin ningun importe conserva None (no un cero ficticio).
    No sumar familias cuenta_880: se trabaja sobre filas originales.
    """
    grupos = defaultdict(lambda: {'B': 0, 'C': Decimal(0), 'D': Decimal(0),
                                  'n_C': 0, 'n_D': 0, 'lineas': [], 'archivos': set()})
    vistos = set()
    for fila in detalles:
        if fila.get('familia') == 'cuenta_880':
            continue
        concepto = fila.get('cuenta')
        if not isinstance(concepto, str) or not concepto.strip():
            continue
        identidad = (fila.get('id_archivo'), fila.get('linea_origen'))
        if None not in identidad:
            if identidad in vistos:
                raise ValueError('Movimiento duplicado por archivo y linea')
            vistos.add(identidad)
        g = grupos[concepto]
        if fila.get('tipo') is not None and str(fila['tipo']).strip():
            g['B'] += 1
        for columna, origen in (('C', 'vl_interc'), ('D', 'vl_total')):
            d = numero(fila.get(origen), origen)
            if d is not None:
                g[columna] += d
                g['n_' + columna] += 1
        if identidad[1] is not None:
            g['lineas'].append(identidad[1])
        if identidad[0] is not None:
            g['archivos'].add(identidad[0])
    salida = []
    for concepto, g in sorted(grupos.items()):
        salida.append({'A': concepto, 'B': g['B'],
                       'C': str(g['C']) if g['n_C'] else None,
                       'D': str(g['D']) if g['n_D'] else None,
                       'archivos': sorted(g['archivos']),
                       'lineas_origen': g['lineas'],
                       'estado': 'PROYECCION_TABLA_DINAMICA_NO_HOMOLOGADA'})
    return salida

def proyectar_a_formulas(filas, catalogo):
    """No confundir B=conteo con importe. Solo vista diagnóstica."""
    indice = {f['A']: f for f in filas}
    resultado = []
    for regla in catalogo['reglas']:
        formula = regla.get('formula_F') or regla.get('formula_G') or ''
        m = re.search(r'VLOOKUP\([^,]+,.*?,([23]),0\)', formula)
        columna = 'C' if m and m.group(1) == '3' else 'B'
        fila = indice.get(regla['concepto'])
        valor = fila.get(columna) if fila else None
        estado = ('PENDIENTE_ORIGEN' if fila is None else
                  'PENDIENTE_DATO' if valor is None else
                  'PENDIENTE_F90' if regla['fila'] == 92 else
                  'PROYECCION_NO_HOMOLOGADA')
        resultado.append({'celda': ('F' if regla.get('formula_F') else 'G') + str(regla['fila']),
                          'cuenta': regla['cuenta'], 'concepto': regla['concepto'],
                          'columna_totales': columna, 'valor_proyectado': valor,
                          'unidad': 'CANTIDAD' if columna == 'B' else 'IMPORTE_ORIGEN',
                          'estado': estado, 'certificado': False})
    return resultado


# Contrato de la estructura _OK: el indice VLOOKUP, no el extremo del
# rango, identifica la medida. B de la estructura actual es cantidad.
# Las funciones historicas anteriores conservan su contrato A/B/C/D.
REGLAS_MEDIDAS_ACTUALES = {
    'F57': ('299095302', '017-CANJE RECIBIDO TARJETA CREDITO', '=IF(ISNA(VLOOKUP(C57,[2]TOTALES!$A$1:$B$1048576,2,0)+I55),0,VLOOKUP(C57,[2]TOTALES!$A$1:$B$1048576,2,0)+I55)+G78+G65', 'VL_INTERC'),
    'G58': ('299095302', '017-CANJE RECIBIDO TARJETA CREDITO PAGOS', '=IF(ISNA(VLOOKUP(C58,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C58,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'G59': ('299095302', '017-CANJE RECIBIDO TARJETA CREDITO REVERSION VENTAS 26 VLR. TOTAL', '=IF(ISNA(VLOOKUP(C59,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C59,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'G60': ('299095302', '017-ORIGINAL REEMBOLSOS CREDITO', '=IF(ISNA(VLOOKUP(C60,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C60,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'G61': ('299095302', '017-CANJE RECIBIDO TC REVERSION AVANCES 22', '=IF(ISNA(VLOOKUP(C61,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C61,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F62': ('299095302', '017-CANJE RECIBIDO TC REVERSION PAGOS 24', '=IF(ISNA(VLOOKUP(C62,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C62,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F66': ('299095301', '017-CANJE RECIBIDO TARJETA DEBITO', '=IF(ISNA(VLOOKUP(C66,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C66,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'G67': ('299095301', '017-CANJE RECIBIDO TARJETA DEBITO REVERSIONES', '=IF(ISNA(VLOOKUP(C67,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C67,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F68': ('299095301', '017-CANJE RECIBIDO TARJETA DEBITO REVERSIONES PAGOS', '=IF(ISNA(VLOOKUP(C68,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C68,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'G69': ('299095301', '017-ORIGINAL REEMBOLSOS DEBITO', '=IF(ISNA(VLOOKUP(C69,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C69,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'F71': ('196095001813', '017-NOTAS DEBITO CANJE RECIBIDO', '=IF(ISNA(VLOOKUP(C71,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C71,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F72': ('259095170', '017-VISA PAGOS', '=IF(ISNA(VLOOKUP(C72,[2]TOTALES!$I$1:$J$1048576,2,0)),0,VLOOKUP(C72,[2]TOTALES!$I$1:$J$1048576,2,0))', 'AJUSTE_RED_POR_CONCEPTO'),
    'F73': ('259095341', '017-CANJE  UTILIZACION VISA VALE', '=IF(ISNA(VLOOKUP(C73,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C73,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'G74': ('299095013', '017-ORIGINAL PAGOS A TARJETAS DEBITO', '=IF(ISNA(VLOOKUP(C74,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C74,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F75': ('299095300', '017-COMISIONES EXIT. TARJETA DEBITO ONLINE', '=IF(ISNA(VLOOKUP(C75,[2]TOTALES!$E$1:$F$1048576,2,0)),0,VLOOKUP(C75,[2]TOTALES!$E$1:$F$1048576,2,0))', 'COMISION_OP_EXITOSAS'),
    'F79': ('196095001813', '017-DEVOLUCION VTA NAL', '=IF(ISNA(VLOOKUP(C79,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C79,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'F80': ('299095038', '017-REPRESENTACION  VENTA NAL (CENTRO 730)', '=IF(ISNA(VLOOKUP(C80,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C80,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F81': ('411514023', '017-T.I CONTRACARGOS ADQ', '=IF(ISNA(VLOOKUP(C81,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C81,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F82': ('299095038', '017-SOLICITUD COPIAS', '=IF(ISNA(VLOOKUP(C82,[2]TOTALES!$A$1:$C$1048576,2,0)),0,VLOOKUP(C82,[2]TOTALES!$A$1:$C$1048576,2,0))', 'VL_INTERC'),
    'F83': ('299095843', '017-CJE REC VISA NAL VR COM EXIT TC BATC', '=IF(ISNA(VLOOKUP(C83,[2]TOTALES!$E$1:$F$1048576,2,0)),"",VLOOKUP(C83,[2]TOTALES!$E$1:$F$1048576,2,0))', 'COMISION_OP_EXITOSAS'),
    'F84': ('299095880', '017-CANJE RECIBIDO TARJETA DEBITO REGALO', '=IF(ISNA(VLOOKUP(C84,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C84,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'G85': ('299095880', '017-CANJE RECIBIDO TARJETA DEBITO REVERSIONES REGALO', '=IF(ISNA(VLOOKUP(C85,[2]TOTALES!$A$1:$C$1048576,3,0)),0,VLOOKUP(C85,[2]TOTALES!$A$1:$C$1048576,3,0))', 'VL_TOTAL'),
    'G87': ('299095303', '017-CJE REC VISA NAL VR COMIS', '=IF(ISNA(VLOOKUP(C87,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C87,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F89': ('411514005', '017-TII RECIBIDA EMISOR VISA OP REVER VENTAS', '=IF(ISNA(VLOOKUP(C89,[2]TOTALES!$E$1:$G$1048576,3,0)),"",VLOOKUP(C89,[2]TOTALES!$E$1:$G$1048576,3,0))', 'TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS'),
    'F92': ('299095843', '017-COMISIONES NO EXITOSAS TD Y TC IMPUTABLES BANCO', '=IF(ISNA(VLOOKUP(C92,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C92,[2]TOTALES!$A$1:$B$1048576,2,0)-F90)', 'VL_INTERC'),
    'F93': ('299095843', '017-COMISIONES NO EXITOSAS TD Y TC  TIPO 15 Y 16', '=IF(ISNA(VLOOKUP(C93,[2]TOTALES!$A$1:$B$1048576,2,0)),0,VLOOKUP(C93,[2]TOTALES!$A$1:$B$1048576,2,0))', 'VL_INTERC'),
    'F97': ('519030010', '017-CUOTA RED CANJE NACIONAL', '=IF(ISNA(VLOOKUP(C97,[2]TOTALES!$I$1:$J$1048576,2,0)),0,VLOOKUP(C97,[2]TOTALES!$I$1:$J$1048576,2,0))-F87', 'AJUSTE_RED_POR_CONCEPTO'),
}


def regla_medida_actual(regla):
    """Verifica identidad, concepto y formula; no adivina por cuenta."""
    fila = int(regla['fila'])
    encontradas = [(lado + str(fila), REGLAS_MEDIDAS_ACTUALES[lado + str(fila)])
                   for lado in 'FG' if lado + str(fila) in REGLAS_MEDIDAS_ACTUALES]
    if not encontradas:
        return None
    celda, (cuenta, concepto, formula, medida) = encontradas[0]
    if (str(regla['cuenta']) != cuenta or regla['concepto'] != concepto
            or regla.get('formula_' + celda[0]) != formula):
        raise ValueError('Regla distinta del contrato INC021: ' + celda)
    return celda, medida


def buscar_concepto_exacto(concepto, filas):
    """Sin alias por sufijo ni primera coincidencia arbitraria.

    Excel VLOOKUP exacto ignora mayusculas, no espacios internos. Los grupos
    persistidos pueden tener normalizacion previa; no la ampliamos aqui.
    """
    hits = [f for f in filas if isinstance(f.get('A'), str)
            and f['A'].casefold() == concepto.casefold()]
    if len(hits) > 1:
        raise ValueError('Concepto duplicado: ' + concepto)
    return hits[0] if hits else None


def proyectar_medida_actual(regla, totales, comisiones=(), *, cobertura=False):
    """Proyeccion de la medida de origen, nunca F/G homologado.

    Una busqueda sin coincidencia no prueba ausencia de operaciones en PG.
    Los ajustes requieren operandos de la misma jornada, escala y naturaleza.
    Se conserva la base por separado y no se completa con ceros historicos.
    """
    identidad = regla_medida_actual(regla)
    if identidad is None:
        return None
    celda, medida = identidad
    dependencias = {'F57': ['I55', 'G78', 'G65'], 'F92': ['F90'],
                    'F97': ['F87']}.get(celda, [])
    campo = {'VL_INTERC': 'C', 'VL_TOTAL': 'D',
             'COMISION_OP_EXITOSAS': 'total_comision',
             'TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS': 'total_tii'}.get(medida)
    familia = ('CUENTA' if medida in ('VL_INTERC', 'VL_TOTAL') else
               'COMISION' if campo else 'RED')
    filas = totales if familia == 'CUENTA' else comisiones if familia == 'COMISION' else ()
    registro = buscar_concepto_exacto(regla['concepto'], filas)
    out = dict(celda=celda, cuenta=str(regla['cuenta']), concepto=regla['concepto'],
               columna_totales={'VL_INTERC':'C','VL_TOTAL':'D',
                   'COMISION_OP_EXITOSAS':'H','TII_RECIBIDA_EMISOR_VISA_OP_REVER_VENTAS':'I',
                   'AJUSTE_RED_POR_CONCEPTO':'L'}[medida],
               unidad='IMPORTE_' + medida, familia=familia,
               valor_base=None, valor_proyectado=None, certificado=False,
               dependencias=dependencias, cobertura_archivos=bool(cobertura),
               sin_coincidencia_excel='VACIO' if celda in ('F83','F89') else '0',
               clave_poblacion=None, archivos=[], estado='PENDIENTE_ORIGEN')
    if familia == 'RED':
        out['estado'] = 'PENDIENTE_AJUSTE_RED_MISMA_JORNADA'
        return out
    if registro is None:
        out['estado'] = 'SIN_COINCIDENCIA_NO_ACREDITA_CERO'
        return out
    out['clave_poblacion'] = familia + ':' + registro['A']
    out['archivos'] = list(registro.get('archivos', []))
    if campo not in registro or registro[campo] is None:
        out['estado'] = 'PENDIENTE_MEDIDA_NO_DISPONIBLE'
        return out
    valor = numero(registro[campo], campo)
    if valor is None:
        out['estado'] = 'PENDIENTE_MEDIDA_NO_DISPONIBLE'
        return out
    out['valor_base'] = format(valor, 'f')
    if not cobertura:
        out['estado'] = 'PENDIENTE_COBERTURA_CAET_CANT'
    elif dependencias:
        out['estado'] = 'DEPENDENCIAS_PENDIENTES'
    else:
        out.update(valor_proyectado=out['valor_base'], estado='PROYECCION_NO_HOMOLOGADA')
    return out
