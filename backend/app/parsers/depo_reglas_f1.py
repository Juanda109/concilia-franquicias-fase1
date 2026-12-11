"""DEPO-F1-001: decisiones de persistencia sin imputar valores ausentes.

No clasifica AMEX nacional/internacional sin catalogo acreditado. La marca
literal de AT4 solo permite detectar que esa decision podria ser necesaria.
"""
import re

TIPOS_PERSISTIBLES = frozenset(('02', '06', '26', '42'))
CNB = frozenset(('010', '011', '012', '110', '111', '112'))
LONGITUD_MINIMA_MOVIMIENTO = 267  # ultimo campo necesario para el filtro: AQ


class ErrorReglaDEPO(ValueError):
    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo = codigo


def _num(v):
    """Importe crudo de nueve posiciones; cero explicito != ausente."""
    if not isinstance(v, str) or re.fullmatch(r'[0-9]{1,9}', v.strip()) is None:
        return None
    return int(v.strip())


def _tasa_intercambio(row):
    total = _num(row.get('VALOR_TOTAL'))
    segundo = _num(row.get('VALOR_INTERCAMBIO_2'))
    if total is None or segundo is None:
        return None
    diff = total - segundo
    return -diff if row['TIPO_MOVIMIENTO'] == '26' else diff


def marca_amex(tarjeta):
    """AT4: posiciones 59 y 60 del plano; no devolver el numero de tarjeta."""
    if not isinstance(tarjeta, str) or re.fullmatch(r'[0-9]{19}', tarjeta) is None:
        return None
    return tarjeta[3:5] == '03'


def _persiste(row):
    """Filtro ordenado. Un resultado indeterminado es un error, no False."""
    tipo = row['TIPO_MOVIMIENTO']
    if tipo == '05':
        return False
    if not isinstance(tipo, str) or re.fullmatch(r'[0-9]{2}', tipo) is None:
        raise ErrorReglaDEPO('TIPO_MOVIMIENTO_INVALIDO', 'Tipo DEPO invalido')
    tasa = row.get('TASA_DE_INTERCAMBIO')
    if type(tasa) is not int:
        raise ErrorReglaDEPO('AS4_OPERANDO_INVALIDO', 'VALOR_TOTAL o VALOR_INTERCAMBIO_2 ausente o invalido')
    if tipo in TIPOS_PERSISTIBLES:
        return True
    if row.get('INDICADOR_CASH_BACK') in CNB:
        return True
    # Regla AMEX: no hay catalogo vigente acreditado. Si otra regla basta,
    # conservar el registro sin inventar AMEX_NACIONAL. Si no, no descartarlo.
    if tasa != 0:
        return True
    marca = marca_amex(row.get('NO_TARJETA'))
    if marca is not False:
        raise ErrorReglaDEPO('AMEX_ELEGIBILIDAD_PENDIENTE', 'Marca AMEX o identidad incierta sin catalogo vigente; elegibilidad no demostrada')
    return False


def evaluar_filtro(row, longitud):
    """Devuelve (persistir, tasa). No muta la fila ni convierte errores a cero."""
    if row['TIPO_MOVIMIENTO'] == '05':
        return False, None
    if longitud < LONGITUD_MINIMA_MOVIMIENTO:
        raise ErrorReglaDEPO('LONGITUD_INVALIDA', 'Registro DEPO no contiene todos los campos del filtro')
    tasa = _tasa_intercambio(row)
    return _persiste(dict(row, TASA_DE_INTERCAMBIO=tasa)), tasa
