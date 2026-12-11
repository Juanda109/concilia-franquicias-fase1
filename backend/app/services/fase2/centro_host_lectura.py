"""Normalizacion de CEDESTIN exclusivamente en lecturas F2.

No cambia filas, archivos ni catalogos. Solo reconoce los alias explicitos
observados/compatibles del centro funcional 0017; no elimina caracteres de
otros centros ni convierte valores mediante float/Decimal.
"""


def normalizar_centro_host(valor):
    centro = "" if valor is None else str(valor).strip()
    if centro in ("17", "0017", "17.", "0017."):
        return "0017"
    return centro
