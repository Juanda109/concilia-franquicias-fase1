"""Listado Host PMRD8000 - GEN-ARCH-OUTG-ASCRED (programa MRLS78xx).

"GENERACION ARCHIVO OUTGOING - ASCREDIBANCO / CANJE ENVIADO DEL DD-MM-AAAA".
Spool de 133 columnas con control de carro ASA en la columna 1 (en produccion
los renglones vacios del formulario vienen rellenos con NUL y con un VLR.IVA
0.00 suelto despues de cada fila). Cada pagina:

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

Validaciones tomadas del parser "Host batch" (rama feature/fase1-host-batch-
consolidacion) y adaptadas al formato real (lineas recortadas a la derecha,
no siempre de 133 bytes):
  - "CANJE ENVIADO DEL dd-mm-aaaa" obligatorio y unico (HEADER_INVALIDO); se
    devuelve como control FECHA_CONTENIDO y el orquestador lo compara con la
    jornada (desfase_contenido = 0: el canje enviado del dd-mm se carga en la
    jornada de ese mismo dia, igual que la fecha del nombre).
  - Un solo TOTAL por seccion (TOTAL_REPETIDO).
  - Diagnosticos no bloqueantes: concepto sin linea de importes, fila sin
    VLR.IVA, fila con columnas vacias, seccion sin TOTAL y conceptos cuya suma
    no coincide (en valor absoluto: el TOTAL viene con el signo invertido) con
    el TOTAL de la seccion.
"""
import re
from datetime import datetime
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
_RE_CANJE = re.compile(r"CANJE ENVIADO DEL\s+(\d{2}-\d{2}-\d{4})")
CAMPOS_VALOR = ("valor_operaciones", "valor_propinas", "valor_iva", "valor_total", "valor_descuento",
                "valor_intercambio")
VERSION = "3"


def _header_invalido(detalle, valor=None):
    return RecordError(1, None, "HEADER_INVALIDO", f"Encabezado PMRD8000 no coincide: {detalle}", valor)


def _fecha_canje(texto: str, errores: list) -> str | None:
    fechas = sorted(set(_RE_CANJE.findall(texto)))
    if not fechas:
        errores.append(_header_invalido("falta la fecha 'CANJE ENVIADO DEL dd-mm-aaaa'"))
        return None
    if len(fechas) > 1:
        errores.append(_header_invalido("el archivo trae mas de una fecha de canje", ", ".join(fechas)))
        return None
    try:
        return datetime.strptime(fechas[0], "%d-%m-%Y").date().isoformat()
    except ValueError:
        errores.append(_header_invalido("fecha de canje invalida", fechas[0]))
        return None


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


def _validar_secciones(filas, errores, diagnosticos):
    """Un TOTAL por seccion y cuadre de conceptos contra el TOTAL."""
    secciones = {}
    for fila in filas:
        secciones.setdefault(fila["seccion"], []).append(fila)
    for seccion, grupo in secciones.items():
        totales = [f for f in grupo if f["detalle"] == "TOTAL"]
        conceptos = [f for f in grupo if f["detalle"] != "TOTAL"]
        if len(totales) > 1:
            errores.append(RecordError(totales[1]["numero_linea"], "SECCION", "TOTAL_REPETIDO",
                                       f"La seccion {seccion} trae mas de un TOTAL", seccion))
            continue
        if not totales:
            diagnosticos.append(RecordError(grupo[-1]["numero_linea"], "SECCION", "SECCION_SIN_TOTAL",
                                            f"La seccion {seccion} no trae linea TOTAL", seccion))
            continue
        total = totales[0]
        for campo in CAMPOS_VALOR:
            if total[campo] is None:
                continue
            suma = sum((f[campo] or Decimal(0)) for f in conceptos)
            if abs(suma) != abs(total[campo]):
                diagnosticos.append(RecordError(
                    total["numero_linea"], campo.upper(), "CUADRE_SECCION_DIFERENTE",
                    f"{seccion}: la suma de conceptos ({suma}) no coincide con el TOTAL ({total[campo]})",
                    str(total[campo])))


def _validar_filas(filas, diagnosticos):
    for fila in filas:
        if fila["valor_iva"] is None:
            diagnosticos.append(RecordError(fila["numero_linea"], "VALOR_IVA", "IVA_FALTANTE",
                                            "La fila no trae la linea de VLR.IVA", fila["detalle"]))
        requeridos = CAMPOS_VALOR if fila["detalle"] == "TOTAL" else ("numero_registros", *CAMPOS_VALOR)
        vacios = [c for c in requeridos if c != "valor_iva" and fila[c] is None]
        if vacios:
            diagnosticos.append(RecordError(fila["numero_linea"], None, "VALORES_INCOMPLETOS",
                                            "Columnas sin valor: " + ", ".join(c.upper() for c in vacios),
                                            fila["detalle"]))


class PMRD8000Parser(Parser):
    tipo_insumo = "PMRD8000"
    version = VERSION
    # El canje enviado del dd-mm se carga en la jornada de ese dia (como los HA).
    desfase_contenido = 0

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
            result.errors.append(_header_invalido("el archivo no es el listado GENERACION ARCHIVO OUTGOING - "
                                                  "ASCREDIBANCO", ", ".join(faltan)))
            return result
        fecha_canje = _fecha_canje(texto, result.errors)
        if result.errors:
            return result
        concepto_linea = None  # linea del concepto que aun espera su fila de importes

        def _concepto_sin_importes():
            if concepto is not None and concepto_linea is not None:
                result.diagnosticos.append(RecordError(concepto_linea, "DETALLE", "CONCEPTO_SIN_IMPORTES",
                                                       "Concepto sin linea de importes", concepto))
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
            # El formulario de produccion imprime renglones vacios con solo
            # VLR.IVA (0.00) despues de cada fila: son espacios del formulario,
            # no filas. Un IVA distinto de cero sin fila si es un error.
            if (ultima is None and not etiqueta and len(numeros) == 1
                    and abs(numeros[0].end() - fin_iva) <= 6):
                try:
                    vacio = _decimal(numeros[0].group()) == 0
                except InvalidOperation:
                    vacio = False
                if not vacio:
                    result.errors.append(RecordError(n, "VALOR_IVA", "IVA_SIN_FILA",
                                                     "VLR.IVA sin fila de valores a la que pertenezca",
                                                     numeros[0].group()))
                continue
            if not numeros:
                _concepto_sin_importes()
                if _es_espaciado(limpio):
                    seccion = _sin_espaciado(limpio)
                    concepto, concepto_linea = None, None
                else:
                    concepto, concepto_linea = limpio, n
                ultima = None
                continue
            # Fila de valores (con la etiqueta en la misma linea, ej. TOTAL, o
            # en la linea anterior, ej. ORIGINAL PAGOS).
            if not etiqueta:
                detalle = concepto
            elif _es_espaciado(etiqueta):
                detalle = _sin_espaciado(etiqueta)
            else:
                detalle = etiqueta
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
            if etiqueta:
                # Fila con su propia etiqueta (ej. TOTAL): un concepto que
                # quedo esperando importes no los tuvo.
                _concepto_sin_importes()
            concepto, concepto_linea = None, None
        _concepto_sin_importes()
        if not vio_encabezado:
            result.errors.append(_header_invalido("falta la linea DETALLE / N.REG. / VLR.OPERACIONES"))
        _validar_secciones(result.records, result.errors, result.diagnosticos)
        _validar_filas(result.records, result.diagnosticos)
        if result.errors:
            result.records.clear()
            return result
        result.controls.append({"codigo": "PROGRAMA", "obtenido": programa})
        result.controls.append({"codigo": "FECHA_CONTENIDO", "obtenido": fecha_canje})
        result.controls.append({"codigo": "TOTAL_FILAS", "obtenido": len(result.records)})
        return result
