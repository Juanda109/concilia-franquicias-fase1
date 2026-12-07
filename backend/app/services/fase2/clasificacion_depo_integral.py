"""Clasificacion diagnostica DEPO; reglas de plantilla AU, no asiento contable."""
from decimal import Decimal

CNB = frozenset({'010','011','012','110','111','112'})

def clasificar(tipo, oficina, indicador, amex):
    tipo = str(tipo or '').strip()
    oficina = str(oficina or '').strip()
    indicador = str(indicador or '').strip()
    amex = str(amex or '').strip().upper()
    if tipo == '05':
        return 'CONTROL_RESUMEN_EXCLUIDO'
    if indicador in CNB:
        return '017-OP CNBS'
    if tipo == '06':
        if oficina != '0090' and amex in ('', 'AMEX NACIONAL'):
            return '017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS'
        if (oficina == '0090' and amex != 'AMEX INTERNACIONAL') or (oficina != '0090' and amex == 'AMEX INTERNACIONAL'):
            return '017-VR. DEPOSITOS ELECTRONICOS INTERNACIONAL CONSIGNADOS'
    if tipo == '26':
        if oficina != '0090' and amex in ('', 'AMEX NACIONAL'):
            return '017-VR. REVERSIONES D.E. NACIONAL'
        if oficina in ('0090','0075') and amex in ('', 'AMEX INTERNACIONAL'):
            return '017-VR. REVERSIONES D.E. INTERNACIONAL'
    if tipo == '02' and oficina != '0090':
        return '017-VR. RET ATMs ADQUIRIENTES EN BBV NAL'
    return 'SIN_CLASIFICACION_AU'

def agrupar(filas):
    """Filas: archivo,linea,tipo,oficina,indicador,amex,valor_total.
    Ningun importe crudo se interpreta como COP.
    """
    grupos = {}
    claves = set()
    for archivo, linea, tipo, oficina, indicador, amex, valor in filas:
        clave = (int(archivo), int(linea))
        if clave in claves:
            raise ValueError('Linea DEPO duplicada')
        claves.add(clave)
        concepto = clasificar(tipo, oficina, indicador, amex)
        if concepto == 'CONTROL_RESUMEN_EXCLUIDO':
            continue
        g = grupos.setdefault(concepto, {'concepto': concepto, 'cantidad': 0,
            'suma': Decimal('0'), 'invalidos': 0, 'lineas_origen': []})
        g['cantidad'] += 1
        texto = str(valor or '').strip()
        if texto.isdigit():
            g['suma'] += Decimal(texto)
        else:
            g['invalidos'] += 1
        g['lineas_origen'].append({'id_archivo': clave[0], 'linea_origen': clave[1]})
    resultado = []
    for concepto in sorted(grupos):
        g = grupos[concepto]
        resultado.append({'concepto': concepto, 'cantidad': g['cantidad'],
            'valor_total_crudo': str(g['suma']) if not g['invalidos'] else None,
            'registros_sin_valor': g['invalidos'], 'unidad': 'UNIDADES_CRUDAS',
            'cuenta': None, 'valor_franquicia': None, 'total_host': None,
            'diferencia': None, 'certificado_monetario': False,
            'estado': 'DIAGNOSTICO_NO_HOMOLOGADO', 'lineas_origen': g['lineas_origen']})
    return resultado


# INC021: reconstruccion literal de las poblaciones DEPO. No cambia la
# clasificacion historica ni imputa valores contables.
import re
from decimal import InvalidOperation

VERSION_INC021 = 'DEPO-INC021-LITERAL-1'
SHA_ESTRUCTURA = '59c316da5db1443050d971f45748d6f64dd102c4eafd190b2614ed4b43a6d073'
SHA_MAESTRA = 'c8770ee9f6a2f639fb5dfc99d4e5b451789ef6c9a4ddb8b85d125a024aa9a130'
REGLAS_INC021 = {'G100': ('196095001838',
          '017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS',
          "=VLOOKUP(C100,'[3]td cuadre'!$N$1:$O$1048576,2,0)"),
 'F101': ('196095001838',
          '017-VR. REVERSIONES D.E. NACIONAL',
          "=IF(ISNA(VLOOKUP(C101,'[3]td cuadre'!$A$1:$B$1048576,2,0)),0,VLOOKUP(C101,'[3]td "
          "cuadre'!$A$1:$B$1048576,2,0))-F105"),
 'G103': ('299095037',
          '017-RECHAZOS DEPOSITOS ELECTRONICOS NAL',
          "=IF(ISNA(VLOOKUP(C103,'[3]td cuadre'!$N$1:$O$1048576,2,0)),0,VLOOKUP(C103,'[3]td "
          "cuadre'!$N$1:$O$1048576,2,0))"),
 'G104': ('299095037',
          '017-RECHAZOS DEPOSITOS ELECTRONICOS INT',
          "=IF(ISNA(VLOOKUP(C104,'[3]td cuadre'!$N$1:$O$1048576,2,0)),0,VLOOKUP(C104,'[3]td "
          "cuadre'!$N$1:$O$1048576,2,0))"),
 'F105': ('299095037',
          '017-RECHAZOS DEPOSITOS ELECTRONICOS NAL 26',
          "=IF(ISNA(VLOOKUP(C105,'[3]td cuadre'!$N$1:$O$1048576,2,0)),0,VLOOKUP(C105,'[3]td "
          "cuadre'!$N$1:$O$1048576,2,0))"),
 'F106': ('299095037',
          '017-RECHAZOS DEPOSITOS ELECTRONICOS INT 26',
          "=IF(ISNA(VLOOKUP(C106,'[3]td cuadre'!$N$1:$O$1048576,2,0)),0,VLOOKUP(C106,'[3]td "
          "cuadre'!$N$1:$O$1048576,2,0))"),
 'G108': ('196095001884',
          '017-VR. RET ATMs ADQUIRIENTES EN  BBV NAL',
          "=VLOOKUP(C108,'[3]td cuadre'!$A$1:$B$1048576,2,0)"),
 'F112': ('299095882',
          '017-ASC -CANJE ENVI. ADQUIRENTE- BINES NAL T. I.-MP TII NAL',
          "=VLOOKUP(C112,'[3]td cuadre'!$D$1:$E$1048576,2,0)"),
 'F113': ('299095888',
          '017-TASA INTERBAN  TD-TC D.E.  VISA TII INTER',
          "=VLOOKUP(C113,'[3]td cuadre'!$D$1:$E$1048576,2,0)"),
 'G115': ('196095001839', '017-TII AMEX INTERNACIONAL', "=VLOOKUP(C115,'[3]td cuadre'!$D$1:$E$1048576,2,0)"),
 'G116': ('196095001918',
          '017-VR. COMISIONES ADQ EN ATMs BBV  $3.088',
          "=VLOOKUP(C116,'[3]td cuadre'!$N$1:$O$1048576,2,0)")}

NAL = '017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS'
INT = '017-VR. DEPOSITOS ELECTRONICOS INTERNACIONAL CONSIGNADOS'
REV_NAL = '017-VR. REVERSIONES D.E. NACIONAL'
REV_INT = '017-VR. REVERSIONES D.E. INTERNACIONAL'
ATM = REGLAS_INC021['G108'][1]
TII_NAL = REGLAS_INC021['F112'][1]
TII_INT = REGLAS_INC021['F113'][1]
TII_AMEX = REGLAS_INC021['G115'][1]
COM_ATM = REGLAS_INC021['G116'][1]
TARIFA_LITERAL_ATM = Decimal('7460')  # td cuadre!O4; NO tarifa aprobada.
FUENTES_INC021 = ('HA22', 'HA26', 'HA32')


def _entero_crudo(v):
    # Los campos de origen T y AN son de nueve posiciones, enteros no negativos.
    if not isinstance(v, str) or not re.fullmatch(r'[0-9]{1,9}', v.strip()):
        return None
    return Decimal(v.strip())


def _exacto(v):
    if v is None or isinstance(v, (bool, float)):
        return None
    try:
        n = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return n if n.is_finite() else None


def reconstruir_td_inc021(filas, id_archivo, fecha_contable):
    """Reconstruye A:B, D:E y G:H sobre filas persistidas, no sobre cache Excel.

    marca_amex es un booleano derivado de posiciones originales verificables;
    nunca se recibe ni publica el numero de tarjeta. Sin catalogo vigente, una
    marca AMEX o desconocida bloquea las familias que dependen de AT.
    """
    fecha = str(fecha_contable)
    familias = {k: {} for k in ('AB', 'DE', 'GH')}
    bloqueos = {k: set() for k in familias}
    lineas = set()
    controles = dict(registros=0, controles_05=0, amex_pendientes=0,
                     filas_invalidas=0, as4_inconsistentes=0, as4_no_validables=0)

    def bloquear(familias_afectadas, motivo):
        for k in familias_afectadas:
            bloqueos[k].add(motivo)

    def agregar(familia, concepto, valor):
        if not concepto:
            return
        g = familias[familia].setdefault(concepto, [0, Decimal(0)])
        g[0] += 1
        g[1] += valor

    for f in filas:
        controles['registros'] += 1
        linea = f.get('linea_origen')
        if (f.get('id_archivo') != id_archivo or str(f.get('fecha_contable')) != fecha
                or type(linea) is not int or linea <= 0 or linea in lineas):
            controles['filas_invalidas'] += 1
            bloquear(familias, 'IDENTIDAD_FECHA_O_LINEA_INVALIDA')
            continue
        lineas.add(linea)
        tipo = str(f.get('tipo_movimiento') or '').strip()
        if tipo == '05':
            controles['controles_05'] += 1
            # F1 excluye 05. Si aparece persistido, no acreditar cobertura.
            bloquear(familias, 'CONTROL_05_PERSISTIDO')
            continue
        oficina = str(f.get('cod_oficina') or '').strip()
        cnb = str(f.get('indicador_cash_back') or '').strip()
        if not re.fullmatch(r'[0-9]{2}', tipo) or not re.fullmatch(r'[0-9]{4}', oficina):
            controles['filas_invalidas'] += 1
            bloquear(familias, 'TIPO_U_OFICINA_INVALIDOS')
            continue
        # AW es independiente de AT y AS. No se usa el importe de la etiqueta.
        if tipo in ('02', '42') and oficina != '0090':
            agregar('GH', COM_ATM, Decimal(1))
        marca = f.get('marca_amex')
        amex = str(f.get('amex_nacional') or '').strip()
        if marca is not False or amex:
            controles['amex_pendientes'] += 1
            bloquear(('AB', 'DE'), 'AT_AMEX_SIN_CATALOGO_VIGENTE_O_MARCA_INCIERTA')
            continue
        if not re.fullmatch(r'[0-9]{3}', cnb):
            bloquear(('AB',), 'INDICADOR_CNB_INCOMPLETO')
        total = _entero_crudo(f.get('valor_total'))
        segundo = _entero_crudo(f.get('valor_intercambio_2'))
        if total is None:
            bloquear(('AB',), 'VALOR_TOTAL_INVALIDO')
        elif re.fullmatch(r'[0-9]{3}', cnb):
            concepto = clasificar(tipo, oficina, cnb, '')
            if concepto == '017-VR. RET ATMs ADQUIRIENTES EN BBV NAL':
                concepto = ATM  # etiqueta literal AU4 (dos espacios)
            if concepto != 'SIN_CLASIFICACION_AU':
                agregar('AB', concepto, total)
        if total is None or segundo is None:
            controles['as4_no_validables'] += 1
            bloquear(('DE',), 'OPERANDO_AS4_INVALIDO')
            continue
        tasa = total - segundo
        if tipo == '26':
            tasa = -tasa
        persistida = _exacto(f.get('tasa_de_intercambio'))
        if persistida is None or persistida != tasa:
            controles['as4_inconsistentes'] += 1
            bloquear(('DE',), 'AS4_DIFIERE_DE_PERSISTENCIA')
            continue
        # AV se evalua por registro, ANTES de sumar: dos tasas opuestas
        # siguen siendo dos registros de la poblacion, aunque sumen cero.
        if oficina == '0090' and tipo in ('02', '06', '26'):
            agregar('DE', TII_INT, tasa)
        elif tasa != 0:
            agregar('DE', TII_NAL, tasa)
    if not controles['registros']:
        bloquear(familias, 'SIN_REGISTROS_DEPO')
    return dict(version=VERSION_INC021, id_archivo=id_archivo, fecha_contable=fecha,
                certificado=False, cobertura_original=False, controles=controles,
                familias={k: dict(bloqueos=sorted(bloqueos[k]), grupos=[
                    dict(concepto=c, cantidad=g[0], valor=format(g[1], 'f'))
                    for c,g in sorted(v.items())]) for k,v in familias.items()})


def controlar_cobertura_persistida(archivo, agregados, td, fecha_contable):
    """Verify both SQL readings against F1 metadata, not against Excel cache.

    Counts include every persisted row, including unclassified concepts. A
    complete population does not validate the original file or AS4 amounts.
    """
    fecha = str(fecha_contable)
    motivos = set()
    id_archivo = archivo.get('id_archivo') if archivo else None
    declarado = archivo.get('total_registros') if archivo else None
    if type(declarado) is not int or declarado < 0:
        declarado = None
        motivos.add('CONTEO_DECLARADO_INVALIDO')
    if (not archivo or type(id_archivo) is not int or id_archivo <= 0
            or archivo.get('tipo_archivo') != 'DEPO'
            or archivo.get('fecha_contable') is None or str(archivo['fecha_contable']) != fecha
            or archivo.get('estado_archivo') != 'PROCESADO'
            or archivo.get('estado_insumo') != 'PROCESADO'):
        motivos.add('SIN_ARCHIVO_DEPO_VALIDADO')
    controles = td.get('controles') if isinstance(td, dict) else None
    familias = td.get('familias') if isinstance(td, dict) else None
    compatible = bool(archivo and isinstance(td, dict) and td.get('version') == VERSION_INC021
        and type(td.get('id_archivo')) is int and td['id_archivo'] == id_archivo
        and fecha_contable is not None and td.get('fecha_contable') == fecha
        and td.get('certificado') is False and td.get('cobertura_original') is False
        and isinstance(controles, dict) and isinstance(familias, dict)
        and set(familias) == {'AB', 'DE', 'GH'}
        and all(isinstance(f, dict) and isinstance(f.get('bloqueos'), list)
            and isinstance(f.get('grupos'), list) for f in familias.values()))
    observados = None
    if not compatible:
        motivos.add('DETALLE_INC021_NO_COMPATIBLE')
    else:
        observados = controles.get('registros')
        if type(observados) is not int or observados < 0:
            observados = None
            motivos.add('CONTEO_DETALLE_INVALIDO')
        if any(type(controles.get(k)) is not int or controles[k] != 0
               for k in ('filas_invalidas', 'controles_05')):
            motivos.add('IDENTIDAD_FECHA_LINEA_O_CONTROL_05_INVALIDO')
    cuenta = 0
    claves = set()
    for g in agregados:
        n = g.get('cantidad')
        if (type(g.get('id_archivo')) is not int or g['id_archivo'] != id_archivo
                or g.get('fecha_contable') is None or str(g['fecha_contable']) != fecha
                or type(n) is not int or n <= 0 or str(g.get('tipo_movimiento')).strip() == '05'):
            motivos.add('GRUPO_SQL_INCONSISTENTE')
            continue
        clave = tuple(g.get(k) for k in ('id_archivo', 'fecha_contable', 'concepto',
                    'tipo_movimiento', 'cod_oficina', 'indicador_cash_back', 'amex_nacional'))
        if clave in claves:
            motivos.add('GRUPO_SQL_DUPLICADO')
            continue
        claves.add(clave)
        cuenta += n
    if declarado is None or declarado != observados or declarado != cuenta:
        motivos.add('CONTEOS_NO_COINCIDEN')
    return dict(id_archivo=id_archivo, fecha_contable=fecha, declarados=declarado,
                registros_detalle=observados, registros_agregados=cuenta if archivo else None,
                td_compatible=compatible, completa=not motivos,
                motivos=sorted(motivos), unidad='REGISTROS_PERSISTIDOS_COUNT_STAR',
                cobertura_original=False, certificado=False)


def vincular_cobertura(td, control):
    """Never publish partial groups as a complete DEPO population."""
    from copy import deepcopy
    if not control['td_compatible']:
        return None
    out = deepcopy(td)
    out['control_cobertura_persistida'] = deepcopy(control)
    if not control['completa']:
        for familia in out['familias'].values():
            familia['bloqueos'] = sorted(set(familia['bloqueos']) | {'COBERTURA_PERSISTIDA_INCOMPLETA'})
            familia['grupos'] = []
    return out


def proyectar_inc021(td, host_por_cuenta):
    """Once reglas literales; cada dependencia Host conserva su propia fuente.

    No infiere ausencia de movimiento a partir de una poblacion filtrada F1.
    No aplica escala ni tolerancia. Los valores son evidencia aritmetica, nunca
    se asignan a F/G, ni se suman entre fuentes.
    """
    if td.get('version') != VERSION_INC021 or td.get('certificado') is not False:
        raise ValueError('Contrato DEPO INC021 incompatible')
    if td.get('cobertura_original') is not False:
        raise ValueError('Cobertura original no acreditada por este servicio')
    def buscar(familia, concepto):
        f = td['familias'][familia]
        if f['bloqueos']:
            return None, 'BLOQUEADO_' + familia + ':' + '|'.join(f['bloqueos'])
        grupos = [g for g in f['grupos'] if g['concepto'] == concepto]
        if len(grupos) != 1:
            return None, 'SIN_COINCIDENCIA_NO_ACREDITA_CERO' if not grupos else 'GRUPO_DUPLICADO'
        v = _exacto(grupos[0]['valor'])
        return (v, 'CALCULADO_POBLACION_PERSISTIDA_NO_HOMOLOGADO') if v is not None else (None, 'IMPORTE_INVALIDO')
    def h(fuente, cuenta, campo):
        control = host_por_cuenta.get(cuenta, {}).get(fuente, {})
        if control.get('estado') != 'NETO_DIAGNOSTICO_NO_HOMOLOGADO' or control.get('certificado') is not False:
            return None, 'HOST_NO_VALIDADO:' + str(control.get('estado') or 'SIN_GRUPO_HOST')
        v = _exacto(control.get(campo))
        return (v, 'EVIDENCIA_HOST_NO_HOMOLOGADA') if v is not None else (None, 'HOST_IMPORTE_INVALIDO')
    def resta(a,b):
        if a[0] is None:
            return a
        if b[0] is None:
            return b
        return a[0]-b[0], 'ARITMETICA_CRUDA_NO_HOMOLOGADA'
    reglas=[]
    def emitir(celda, valor_estado, fuente, deps, **extra):
        cuenta, concepto, formula = REGLAS_INC021[celda]
        valor, estado = valor_estado
        reglas.append(dict(celda=celda, cuenta=cuenta, concepto=concepto, formula=formula,
                           fuente_host=fuente, dependencias=deps, valor_literal=format(valor,'f') if valor is not None else None,
                           estado=estado, valor_contable=None, certificado=False, **extra))
    for fuente in FUENTES_INC021:
        d2=h(fuente,'196095001838','debe'); d3=h(fuente,'196095001838','haber')
        d4=h(fuente,'196095001839','debe'); d5=h(fuente,'196095001839','haber')
        nal=buscar('AB',NAL); inter=buscar('AB',INT)
        rn=buscar('AB',REV_NAL); ri=buscar('AB',REV_INT)
        f105=resta(rn,d3)
        emitir('G100',d2,fuente,['td cuadre!O7','datos contabilidad!D2'])
        emitir('G103',resta(nal,d2),fuente,['td cuadre!O5','A:B nacional','datos contabilidad!D2'])
        emitir('G104',resta(inter,d4),fuente,['td cuadre!O6','A:B internacional','datos contabilidad!D4'])
        emitir('F105',f105,fuente,['td cuadre!O8','A:B reversion nacional','datos contabilidad!D3'])
        emitir('F106',resta(ri,d5),fuente,['td cuadre!O9','A:B reversion internacional','datos contabilidad!D5'])
        emitir('F101',resta(rn,f105),fuente,['A:B reversion nacional','F105'])
    for celda,familia,concepto in [('G108','AB',ATM),('F112','DE',TII_NAL),('F113','DE',TII_INT),('G115','DE',TII_AMEX)]:
        emitir(celda,buscar(familia,concepto),None,[familia, 'AX' if celda=='G115' else 'AU' if familia=='AB' else 'AV'])
    cantidad, estado=buscar('GH',COM_ATM)
    emitir('G116',(cantidad*TARIFA_LITERAL_ATM,'TARIFA_LITERAL_NO_APROBADA') if cantidad is not None else (None,estado),None,
           ['td cuadre!O4','G:H cantidad','AW'],cantidad_atm=format(cantidad,'f') if cantidad is not None else None,
           tarifa_literal='7460',tarifa_aprobada=False)
    return dict(td, reglas=reglas, estado='EVIDENCIA_LITERAL_NO_HOMOLOGADA')
