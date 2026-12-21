"""Carta 485 evidence and explicit manual candidates; no accounting writes."""
from decimal import Decimal, InvalidOperation


def decimal_exacto(value):
    if isinstance(value, (bool, float)) or not isinstance(value, (str, int, Decimal)):
        raise ValueError('Importe invalido')
    try:
        d = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError('Importe invalido') from exc
    if not d.is_finite():
        raise ValueError('Importe no finito')
    return d


def construir(conceptos, id_archivo):
    evidencia = []
    vistos = set()
    ambiguos = False
    for r in conceptos:
        hoja = ''.join(c for c in str(r.get('hoja_origen', '')).upper() if c.isalnum())
        if hoja not in ('BAI485A', 'BAI0485A'):
            continue
        if r.get('concepto') not in ('FACTOR DOLAR', 'VALORES DE INTERCAMBIO', 'VALOR EN PESOS A CARGO'):
            continue
        try:
            linea = r['linea_origen']
            if not isinstance(linea, int) or isinstance(linea, bool) or linea <= 0:
                raise ValueError('Linea invalida')
            clave = (hoja, linea, r['concepto'], r['campo_monetario'])
            if clave in vistos:
                ambiguos = True
                continue
            vistos.add(clave)
            evidencia.append(dict(hoja=r['hoja_origen'], linea=linea, concepto=r['concepto'], campo=r['campo_monetario'], importe=str(decimal_exacto(r['importe'])), naturaleza=r.get('naturaleza'), moneda=r.get('moneda'), id_archivo=id_archivo))
        except (KeyError, ValueError):
            ambiguos = True
    return dict(certificado=False, imputado=False, carta485=evidencia,
                estado='EVIDENCIA_AMBIGUA_O_INVALIDA' if ambiguos else 'EVIDENCIA_NO_HOMOLOGADA' if evidencia and id_archivo else 'SIN_EVIDENCIA',
                diferencia_cambiaria=dict(importe=None, cuenta_debito='519095145', cuenta_credito='411595196', formula_original='=+L163', estado='PENDIENTE_OPERANDOS_L163'),
                interoperabilidad=[dict(rol=rol, cuenta_candidata='299095038', importe=None, estado='SIN_EVIDENCIA') for rol in ('EMISOR','ADQUIRENTE')],
                extracompensacion=dict(cuenta='196095001221', fila=43, prefijo='14', importe=None, estado='SIN_EVIDENCIA'))
