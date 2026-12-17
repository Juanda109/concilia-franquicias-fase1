"""Enmascarado de numeros de tarjeta (PCI DSS) antes de persistir.

Se conservan los 6 primeros digitos (BIN) y los 4 ultimos; el resto va con
'*'. Lo usan los listados PMPD1322 y los planos de canje/depositos (CAET,
CANT, DEPO), donde la tarjeta llega en un campo de 19 posiciones con ceros a
la izquierda (ej. "000" + PAN de 16): esos ceros no son parte del PAN, asi que
se dejan tal cual y se enmascara solo el numero.
"""
import re

_RE_DIGITOS = re.compile(r"(?<!\d)\d{13,19}(?!\d)")


def _luhn(numero: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(numero)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def enmascarar_tarjeta(numero: str) -> str:
    numero = (numero or "").strip()
    if len(numero) < 13:
        return numero
    return numero[:6] + "*" * (len(numero) - 10) + numero[-4:]


def enmascarar_linea(linea: str) -> str:
    """Enmascara toda secuencia de 13-19 digitos que pase Luhn."""
    return _RE_DIGITOS.sub(lambda m: enmascarar_tarjeta(m.group()) if _luhn(m.group()) else m.group(), linea)


def enmascarar_campo_tarjeta(campo: str) -> str:
    """Campo de tarjeta de ancho fijo (CAET/CANT TARJETA, DEPO NO_TARJETA).
    Conserva los ceros de relleno a la izquierda y enmascara el PAN que sigue.
    Un campo sin digitos significativos suficientes (vacio, ceros, o texto que
    no es un numero) se deja igual: no es un PAN."""
    campo = campo or ""
    if not campo.isdigit():
        return campo
    pan = campo.lstrip("0")
    if len(pan) < 13:
        return campo
    return campo[:len(campo) - len(pan)] + enmascarar_tarjeta(pan)
