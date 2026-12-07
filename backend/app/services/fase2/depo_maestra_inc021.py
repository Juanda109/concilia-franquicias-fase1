"""DEPO INC021 diagnostic projection, without selecting HOST or imputing F/G."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import re
from app.services.fase2.clasificacion_depo_integral import (
    REGLAS_INC021, VERSION_INC021, FUENTES_INC021, TARIFA_LITERAL_ATM,
)

DEPENDIENTES_HOST = frozenset(('G100','F101','G103','G104','F105','F106'))
ESTADO = 'EVIDENCIA_LITERAL_NO_HOMOLOGADA'


def _decimal(v):
    if v is None:
        return None
    if not isinstance(v, str) or not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', v):
        raise ValueError('Importe DEPO INC021 no decimal exacto')
    try:
        n = Decimal(v)
    except InvalidOperation as exc:
        raise ValueError('Importe DEPO INC021 invalido') from exc
    if not n.is_finite():
        raise ValueError('Importe DEPO INC021 no finito')
    return n


def proyectar(data, catalogo):
    """Validate the complete producer contract; do not recalculate or sum sources."""
    if data.get('certificado') is not False:
        raise ValueError('Solo evidencia DEPO no certificada')
    evidencia = data.get('evidencia_v12', {})
    inc = evidencia.get('depo_inc021')
    control = evidencia.get('control_cobertura_depo')
    if inc is None:
        return dict(estado='SIN_CONTRATO_DEPO_INC021', reglas=[], certificado=False,
                    **({'control_cobertura_persistida': deepcopy(control)} if control is not None else {}))
    if (not isinstance(inc, dict) or inc.get('version') != VERSION_INC021
            or inc.get('estado') != ESTADO or inc.get('certificado') is not False
            or inc.get('cobertura_original') is not False
            or inc.get('id_jornada') != data['id_jornada']
            or inc.get('fecha_contable') != str(data['fecha_contable'])
            or type(inc.get('id_archivo')) is not int or inc['id_archivo'] <= 0):
        raise ValueError('Contrato DEPO INC021 incompatible')
    cobertura = inc.get('control_cobertura_persistida')
    if control is not None and control != cobertura:
        raise ValueError('Cobertura DEPO INC021 contradictoria')
    if cobertura is not None and (not isinstance(cobertura, dict)
            or type(cobertura.get('completa')) is not bool
            or cobertura.get('certificado') is not False or cobertura.get('cobertura_original') is not False
            or cobertura.get('id_archivo') != inc['id_archivo']
            or cobertura.get('fecha_contable') != inc['fecha_contable']
            or cobertura.get('td_compatible') is not True
            or (cobertura['completa'] and (type(cobertura.get('declarados')) is not int
                or cobertura['declarados'] < 0
                or any(type(cobertura.get(k)) is not int or cobertura[k] != cobertura['declarados']
                       for k in ('registros_detalle', 'registros_agregados'))
                or cobertura.get('motivos') != []))):
        raise ValueError('Control de cobertura DEPO INC021 incompatible')
    esperadas = {(celda, fuente) for celda in REGLAS_INC021
                 for fuente in (FUENTES_INC021 if celda in DEPENDIENTES_HOST else (None,))}
    reglas = inc.get('reglas')
    if not isinstance(reglas, list) or len(reglas) != len(esperadas):
        raise ValueError('Cobertura DEPO INC021 incompleta')
    ids = {str(c['cuenta']) for c in data['cuentas']}
    por = {}
    for r in reglas:
        if not isinstance(r, dict):
            raise ValueError('Regla DEPO INC021 invalida')
        celda, fuente = r.get('celda'), r.get('fuente_host')
        if not isinstance(celda,str) or (fuente is not None and not isinstance(fuente,str)):
            raise ValueError('Identidad DEPO INC021 invalida')
        clave = (celda, fuente)
        if clave not in esperadas or clave in por:
            raise ValueError('Destino DEPO INC021 invalido o duplicado')
        cuenta, concepto, formula = REGLAS_INC021[celda]
        deps = r.get('dependencias')
        if (r.get('cuenta') != cuenta or r.get('concepto') != concepto or r.get('formula') != formula
                or r.get('certificado') is not False or r.get('certificable') is True
                or 'valor_contable' not in r or r['valor_contable'] is not None
                or not isinstance(r.get('estado'),str) or not r['estado']
                or not isinstance(deps,list) or not deps or any(not isinstance(d,str) or not d for d in deps)
                or 'valor_literal' not in r):
            raise ValueError('Regla DEPO INC021 incompatible: '+celda)
        valor = _decimal(r['valor_literal'])
        if cobertura is not None and not cobertura['completa'] and celda != 'G100' and valor is not None:
            raise ValueError('Importe DEPO con cobertura persistida incompleta')
        estados_valor = {'CALCULADO_POBLACION_PERSISTIDA_NO_HOMOLOGADO',
                         'EVIDENCIA_HOST_NO_HOMOLOGADA','ARITMETICA_CRUDA_NO_HOMOLOGADA',
                         'TARIFA_LITERAL_NO_APROBADA'}
        if (valor is not None) != (r['estado'] in estados_valor):
            raise ValueError('Estado e importe DEPO INC021 incompatibles: '+celda)
        if celda == 'G116':
            cantidad = _decimal(r.get('cantidad_atm'))
            if (r.get('tarifa_aprobada') is not False
                    or _decimal(r.get('tarifa_literal')) != TARIFA_LITERAL_ATM
                    or (cantidad is None) != (valor is None)
                    or (cantidad is not None and (cantidad < 0 or cantidad != cantidad.to_integral_value()
                         or valor != cantidad*TARIFA_LITERAL_ATM))):
                raise ValueError('Tarifa DEPO INC021 incompatible')
        fila = int(celda[1:])
        ps = [p for p in catalogo['filas'] if p.get('fila') == fila and p.get('tipo') == 'CUENTA']
        if (len(ps)!=1 or ps[0]['cuenta']!=cuenta or ps[0]['concepto']!=concepto
                or ps[0].get('formula_'+celda[0])!=formula):
            raise ValueError('Destino DEPO INC021 distinto del catalogo: '+celda)
        por[clave] = dict(deepcopy(r), fila=fila, en_catalogo=cuenta in ids)
    # Preserve producer order; each (cell, source) occurs exactly once.
    return dict(deepcopy(inc), reglas=[por[(r['celda'],r['fuente_host'])] for r in reglas])


CABECERA = ['Cuenta','Celda','Concepto','Fuente Host','Importe literal (texto decimal)',
            'Estado','Dependencias','En catalogo de 29','Formula original (texto)',
            'Cantidad ATM','Tarifa literal no aprobada','Archivo DEPO','Jornada',
            'Fecha contable','Version','Cobertura original acreditada','Certificado']


def agregar_hoja(w, depo):
    """One row per reference, exact text; no active formulas or external links."""
    s = w.create_sheet('DEPO INC021')
    s.append(CABECERA)
    for r in depo['reglas']:
        s.append([r['cuenta'],r['celda'],r['concepto'],r['fuente_host'],r['valor_literal'],
                  r['estado'],', '.join(r['dependencias']),
                  'SI' if r['en_catalogo'] else 'NO - REFERENCIA EXTERNA',r['formula'],
                  r.get('cantidad_atm'),r.get('tarifa_literal'),depo['id_archivo'],
                  depo['id_jornada'],depo['fecha_contable'],depo['version'],'NO','NO'])
        for c in s[s.max_row]:
            if isinstance(c.value,str):
                c.data_type='s'
    if not depo['reglas']:
        s.append([None,None,None,None,None,depo['estado']])
    return s


def agregar_cobertura(w, depo):
    control = depo.get('control_cobertura_persistida')
    if control is None:
        return None
    s = w.create_sheet('DEPO COBERTURA')
    s.append(['Archivo DEPO', 'Declarados F1', 'Detalle leido', 'COUNT SQL valido',
              'Cobertura persistida completa', 'Motivos', 'Cobertura original', 'Certificado'])
    s.append([control['id_archivo'], control['declarados'], control['registros_detalle'],
              control['registros_agregados'], 'SI' if control['completa'] else 'NO',
              ' | '.join(control['motivos']), 'NO', 'NO'])
    for c in s[2]:
        if isinstance(c.value, str):
            c.data_type = 's'
    return s
