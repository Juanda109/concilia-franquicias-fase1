"""Listado Host PMRD8000 - GEN-ARCH-OUTG-ASCRED (programa MRLS78xx).

"GENERACION ARCHIVO OUTGOING - ASCREDIBANCO / CANJE ENVIADO DEL DD-MM-AAAA".
Spool de 133 columnas con control de carro ASA en la columna 1. Cada pagina:

  1 0013 BBV - BANCO GANADERO        MRLS7801          PAGINA:   n
    0017 DEPARTAMENTO DE TARJETAS                      FECHA: DD-MM-AAAA
              GENERACION ARCHIVO OUTGOING - ASCREDIBANCO
                   CANJE ENVIADO DEL DD-MM-AAAA
  0 DETALLE   N.REG.  VLR.OPERACIONES  VLR.PROPINAS  VLR.TOTAL  VLR.DESCUENTO  VLR.INTERCAMBIO
  0                                    VLR.IVA
  -

Despues vienen secciones con el titulo en letras espaciadas
("A D Q U I R I E N T E   V I S A"), lineas de concepto ("ORIGINAL PAGOS")
seguidas de su linea de valores, y el total de la seccion ("T O T A L" con los
valores en la misma linea). Cada fila de valores tiene una segunda linea con
VLR.IVA.

Los valores van alineados a la derecha: cada numero se asigna a la columna
del encabezado cuyo final queda mas cerca del final del numero.
"""
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.ingestion.result import IngestionResult, RecordError
from app.parsers._listado_host import leer_texto
from app.parsers.base import Parser

# Titulo de columna -> campo; VLR.IVA esta en la segunda linea del encabezado.
COLUMNAS = {
    "N.REG.": "numero_registros",
    "VLR.OPERACIONES": "valor_operaciones",
    "VLR.PROPINAS": "valor_propinas",
    "VLR.TOTAL": "valor_total",
    "VLR.DESCUENTO": "valor_descuento",
    "VLR.INTERCAMBIO": "valor_intercambio",
}
# Fin de columna (1-based) por defecto, por si el encabezado no se pudo leer.
FIN_DEFECTO = {"numero_registros": 38, "valor_operaciones": 57, "valor_propinas": 76, "valor_total": 95,
               "valor_descuento": 114, "valor_intercambio": 133}
FIN_IVA_DEFECTO = 76

_RE_NUMERO = re.compile(r"(?<!\S)-?\d[\d,]*(?:\.\d+)?-?(?!\S)")
_RE_ESPACIADO = re.compile(r"^\S(?: {1,3}\S)+$")
_MARCAS_CABECERA = ("PAGINA:", "FECHA:", "GENERACION ARCHIVO", "CANJE ENVIADO DEL")


def _sin_espaciado(texto: str) -> str:
    """'A D Q U I R I E N T E   V I S A' -> 'ADQUIRIENTE VISA'."""
    palabras = re.split(r" {2,}", texto.strip())
    return " ".join(p.replace(" ", "") for p in palabras)


def _es_espaciado(texto: str) -> bool:
    t = texto.strip()
    return bool(_RE_ESPACIADO.match(t)) and all(len(p) == 1 for p in t.split())


def _decimal(texto: str) -> Decimal:
    t = texto.replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    return Decimal(t)


class PMRD8000Parser(Parser):
    tipo_insumo = "PMRD8000"

    def parse(self, source: Path):
        result = IngestionResult(self.tipo_insumo)
        lineas = leer_texto(source, result, self.tipo_insumo)
        if lineas is None:
            return result
        # Mismo criterio que los demas parsers: si el encabezado del listado no
        # esta, un unico HEADER_INVALIDO y no se revisa fila por fila.
        texto = "\n".join(lineas)
        faltan = [m for m in ("GENERACION ARCHIVO OUTGOING", "N.REG.", "VLR.OPERACIONES") if m not in texto]
        if faltan:
            result.errors.append(RecordError(1, None, "HEADER_INVALIDO",
                                             "Encabezado PMRD8000 no coincide: no se encontro "
                                             + ", ".join(f"'{m}'" for m in faltan)
                                             + " del listado GENERACION ARCHIVO OUTGOING - ASCREDIBANCO"))
            return result
        fines = dict(FIN_DEFECTO)
        fin_iva = FIN_IVA_DEFECTO
        programa = None
        seccion = None
        concepto = None
        ultima = None          # fila que espera su linea de VLR.IVA
        vio_encabezado = False
        for n, linea in enumerate(lineas, start=1):
            cuerpo = linea[1:].rstrip()
            # La columna 1 es el control de carro ASA ('0', '1', '-'): se
            # blanquea para que no se lea como numero; las posiciones no cambian.
            linea = " " + cuerpo
            if not cuerpo.strip():
                continue
            limpio = cuerpo.strip()
            if "MRLS" in cuerpo and "PAGINA:" in cuerpo:
                m = re.search(r"\bMRLS\d{4}\b", cuerpo)
                programa = m.group() if m else programa
                ultima = None
                continue
            if any(marca in cuerpo for marca in _MARCAS_CABECERA) or "DEPARTAMENTO DE TARJETAS" in cuerpo:
                ultima = None
                continue
            if limpio.startswith("DETALLE") and "N.REG." in cuerpo:
                vio_encabezado = True
                for titulo, campo in COLUMNAS.items():
                    pos = linea.find(titulo)
                    if pos >= 0:
                        fines[campo] = pos + len(titulo)
                ultima = None
                continue
            if limpio == "VLR.IVA":
                fin_iva = linea.find("VLR.IVA") + len("VLR.IVA")
                continue
            numeros = list(_RE_NUMERO.finditer(linea))
            etiqueta = linea[1:numeros[0].start()].strip() if numeros else limpio
            # Segunda linea de una fila: solo VLR.IVA.
            if (ultima is not None and not etiqueta and len(numeros) == 1
                    and abs(numeros[0].end() - fin_iva) <= 6):
                try:
                    ultima["valor_iva"] = _decimal(numeros[0].group())
                except InvalidOperation:
                    result.errors.append(RecordError(n, "VALOR_IVA", "VALOR_INVALIDO", "VLR.IVA no numerico",
                                                     numeros[0].group()))
                ultima = None
                continue
            if not numeros:
                if _es_espaciado(limpio):
                    seccion = _sin_espaciado(limpio)
                    concepto = None
                else:
                    concepto = limpio
                ultima = None
                continue
            # Fila de valores (con la etiqueta en la misma linea, ej. TOTAL, o
            # en la linea anterior, ej. ORIGINAL PAGOS).
            detalle = (_sin_espaciado(etiqueta) if _es_espaciado(etiqueta) else etiqueta) if etiqueta else concepto
            if seccion is None:
                result.errors.append(RecordError(n, "SECCION", "FILA_SIN_SECCION",
                                                 "Fila de valores antes de cualquier seccion", limpio[:200]))
                continue
            fila = {"numero_linea": n, "seccion": seccion, "detalle": detalle or None, "numero_registros": None,
                    "valor_operaciones": None, "valor_propinas": None, "valor_iva": None, "valor_total": None,
                    "valor_descuento": None, "valor_intercambio": None}
            for m in numeros:
                campo = min(fines, key=lambda c: abs(fines[c] - m.end()))
                if abs(fines[campo] - m.end()) > 6 or fila[campo] is not None:
                    result.errors.append(RecordError(n, None, "VALOR_FUERA_DE_COLUMNA",
                                                     f"El valor '{m.group()}' (columna {m.end()}) no cae bajo ningun encabezado",
                                                     m.group()))
                    continue
                try:
                    if campo == "numero_registros":
                        fila[campo] = int(m.group().replace(",", ""))
                    else:
                        fila[campo] = _decimal(m.group())
                except (InvalidOperation, ValueError):
                    result.errors.append(RecordError(n, campo.upper(), "VALOR_INVALIDO", "Valor no numerico",
                                                     m.group()))
            result.records.append(fila)
            ultima = fila
            if not etiqueta:
                concepto = None
        if not vio_encabezado:
            result.errors.append(RecordError(1, None, "HEADER_INVALIDO",
                                             "Encabezado PMRD8000 no coincide: falta la linea DETALLE / N.REG. / VLR.OPERACIONES"))
        if result.errors:
            result.records.clear()
            return result
        result.controls.append({"codigo": "PROGRAMA", "obtenido": programa})
        result.controls.append({"codigo": "TOTAL_FILAS", "obtenido": len(result.records)})
        return result
