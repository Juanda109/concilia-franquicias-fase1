"""Regla TII de parte!T2: no sustituir operandos ausentes por cero.

No modifica el catalogo BIN, el filtro funcional ni las unidades monetarias.
"""
import re


class ErrorTII(ValueError):
    codigo = 'TII_OPERANDO_INVALIDO'


def _entero(valor, campo):
    if type(valor) is int:
        return valor
    if isinstance(valor, str) and re.fullmatch(r'[+-]?[0-9]+', valor.strip()):
        return int(valor.strip())
    # No incluir el contenido crudo del campo en el mensaje de error.
    raise ErrorTII(campo + ': operando TII ausente o invalido')


def calcular_tii(tipo, tx, vl_total, vl_interc):
    """TII = VL_TOTAL - VL_INTERC para CREDITO/TX26; None si no aplica."""
    if tipo != 'CREDITO' or tx != '26':
        return None
    return _entero(vl_total, 'VL_TOTAL') - _entero(vl_interc, 'VL_INTERC')
