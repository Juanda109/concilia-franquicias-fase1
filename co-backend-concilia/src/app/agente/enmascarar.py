"""Ultima barrera contra numeros de tarjeta (PAN) hacia el modelo de IA.

Las columnas que traen PAN no estan en la lista blanca de app.agente.consultas;
esto cubre los textos libres (observaciones, descripciones, motivos de error) y
lo que el usuario escriba en el chat.
"""
from __future__ import annotations

import re

# 13 o mas digitos seguidos, o agrupados 4-4-4-x / 4-6-5. Un importe con
# decimales (1234567890123.0000) no es un PAN y se deja.
_RE_PAN = re.compile(
    r"(?<![\d.,])\d{13,}(?!\d|[.,]\d)"
    r"|(?<!\d)\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}(?!\d)"
    r"|(?<!\d)3[47]\d{2}([ -])\d{6}\2\d{5}(?!\d)"
)
# Cuentas contables (pueden medir 15 digitos) y huellas: nunca son un PAN.
_CLAVES_EXENTAS = frozenset({"cuenta", "nucta", "cuenta_host", "cuentas_comisiones", "cuenta_880", "sha256"})


def enmascarar(texto: str) -> str:
    def _tapar(m: re.Match) -> str:
        digitos = re.sub(r"\D", "", m.group())
        return "*" * (len(digitos) - 4) + digitos[-4:]

    return _RE_PAN.sub(_tapar, texto)


def limpiar(valor, clave: str = ""):
    """Enmascara todos los textos de una estructura, salvo las cuentas contables."""
    if isinstance(valor, dict):
        return {k: limpiar(v, str(k).lower()) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [limpiar(v, clave) for v in valor]
    if isinstance(valor, str) and clave not in _CLAVES_EXENTAS:
        return enmascarar(valor)
    return valor
