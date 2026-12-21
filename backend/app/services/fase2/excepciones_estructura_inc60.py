"""INC60: clasificacion conservadora de excepciones ESTRUCTURA."""

import re

INDICES = {
    "A": (3, 8),
    "B": (4, 9),
    "C": (5, 10),
}

PATRON = re.compile(
    r"=\+?IFERROR\(VLOOKUP\(\$?F\$?(\d+),PMD!\$C:\$N,(\d+),0\),0\)(\*-1)?",
    re.IGNORECASE,
)


def indice_formula(valor, fila=None, credito=None):
    if not isinstance(valor, str):
        return None
    encontrado = PATRON.fullmatch(re.sub(r"\s+", "", valor))
    if encontrado is None:
        return None
    if fila is not None and int(encontrado.group(1)) != fila:
        return None
    if credito is not None and bool(encontrado.group(3)) != credito:
        return None
    return int(encontrado.group(2))


def clasificar(fila):
    """Clasifica por contenido, sin depender solo del numero Excel."""
    tipo = fila["tipo_operacion"]
    categoria = fila["categoria"]
    codigo = fila["codigo_operacion"]

    base = {
        "fila_excel": fila["fila_excel"],
        "codigo_operacion": codigo,
        "categoria": categoria,
        "cuenta_contable": fila["cuenta_contable"],
        "certificado": False,
    }

    if codigo == "N/A" or tipo.startswith("CANCELACIÓN PARTIDA"):
        return {
            **base,
            "estado": "PARTIDA_MANUAL_NO_HOMOLOGADA",
            "indices": None,
        }

    debito = indice_formula(fila["debito_formula"], fila["fila_excel"], False)
    credito = indice_formula(fila["credito_formula"], fila["fila_excel"], True)
    # Legacy synthetic callers omit neto_formula. The versioned catalog
    # always includes it: when supplied, require the literal same-row sum.
    if "neto_formula" in fila:
        neto = fila["neto_formula"]
        n = fila["fila_excel"]
        if not isinstance(neto, str) or not re.fullmatch(
                rf"=\+?\$?N\$?{n}\+\$?O\$?{n}", re.sub(r"\s+", "", neto), re.I):
            debito = credito = None

    indices = (debito, credito)

    if indices != INDICES[categoria]:
        return {
            **base,
            "estado": "FORMULA_EXCEPCIONAL_PENDIENTE",
            "indices": indices,
        }

    return {
        **base,
        "estado": "FORMULA_ESTANDAR",
        "indices": indices,
    }
