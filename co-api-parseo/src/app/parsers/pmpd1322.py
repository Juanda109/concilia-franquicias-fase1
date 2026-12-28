"""Listados del job Host PMPD1322 (Medios de Pago - Centro Administrador).

Archivos COBD.MP.FISD1.MPD1322.MPLC543x.D1AAMMDD.TXT: spool de impresora de
133 columnas, ASCII, CRLF, con control de carro ASA en la columna 1 ('1' salto
de pagina, '0' doble espacio, ' ' simple). Cada pagina trae 6 lineas de
cabecera:

  1  BBVA ... MEDIOS DE PAGO - CENTRO ADMINISTRADOR ... FECHA:  DD-MM-AAAA
  2  MPLS543x  <titulo del listado>                      PAGINA:   n
  3  OFICINA:      0017
  4  ----------------------------------------------------------------
  5  <encabezado de columnas>
  6  ----------------------------------------------------------------

y despues las lineas de detalle. Una incidencia puede ocupar dos lineas: la
de datos (con NUMERO) y una de continuacion con el nombre del comercio, que
va a DESCRIPCION.

Programas conocidos:
  MPLS5434  LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS (Control-D:
            MEP-INCIDENCIAS)            -> insumo PMPD1322
  MPLS5431  CONSISTENCIA: RECIBIDAS NO ENCONTRADAS
  MPLS5432  CONSISTENCIA: ENCONTRADAS CON MONTO DIFERENTE
  MPLS5433  (errores en reversos, encabezado aun sin muestra real)
  MPLS5435  LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS, variante Redeban
            (mismo layout que el 5434, FECHA: 00-00-0000 y sin oficina;
            muestra real COBP...MPLC5435.D1261130.TXT)
                                        -> insumo PMPD1322_REDEBAN
                                           (INCID-REDEBAN-2)

En produccion los archivos llegan como COBP.MP.FISD1.MPD1322.MPLC543x.
D1AAMMDD.TXT (antes COBD...).

Las columnas de detalle no se leen por posiciones fijas sino a partir del
encabezado de columnas de cada pagina: cada texto de la linea se asigna a la
columna del encabezado con la que mas se solapa. Asi el parser no depende de
la alineacion exacta de cada valor (los importes vienen alineados a la
derecha y pueden empezar antes que su titulo).

El listado trae el numero de tarjeta completo: se enmascara (6 primeros + 4
ultimos) antes de persistir, igual que cualquier secuencia de 13-19 digitos
que pase Luhn en la linea original guardada (PCI DSS).

Validaciones tomadas del parser "Host batch" (rama feature/fase1-host-batch-
consolidacion), adaptadas a este parser:
  - Toda incidencia trae NUMERO REFERENCIA y C. INC.; en el 5434 tambien
    IMPORTE (INCIDENCIA_INCOMPLETA, bloquea el archivo).
  - FECHA: 00-00-0000 en la cabecera no es error: queda como diagnostico
    FECHA_LISTADO_NULA y la fecha en NULL.
  - En el 5434, una incidencia sin la linea del comercio queda como
    diagnostico INCIDENCIA_SIN_COMERCIO.
La FECHA: de la cabecera es la de impresion del listado (puede ser posterior a
la del nombre del archivo), por eso no se compara con la jornada.
"""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.ingestion.result import IngestionResult, RecordError
from app.parsers._listado_host import leer_texto
from app.parsers._tarjeta import enmascarar_linea, enmascarar_tarjeta  # noqa: F401 (reexport)
from app.parsers.base import Parser

ANCHO = 133
PROGRAMAS_INCIDENCIAS = ("MPLS5434",)
PROGRAMAS_REDEBAN = ("MPLS5431", "MPLS5432", "MPLS5433", "MPLS5435")

# Titulo de columna (sin guiones de relleno) -> campo del registro.
CAMPOS = {
    "NUMERO": "numero",
    "NUMERO REFERENCIA": "numero_referencia",
    "C. INC.": "codigo_incidencia",
    "RAZON": "razon",
    "NUMERO DE TARJETA": "numero_tarjeta",
    "FECHA OPERACION": "fecha_operacion",
    "IMPORTE": "importe",
    "COD M/O": "codigo_mo",
    "C. SOL.": "codigo_solicitud",
    "M. RAZON": "motivo_razon",
    "N. CHBK.": "numero_chargeback",
    "IMPORTE ACTUAL": "importe_actual",
    "IMPORTE INCOMING": "importe_incoming",
}
CAMPOS_IMPORTE = ("importe", "importe_actual", "importe_incoming")

_RE_PROGRAMA = re.compile(r"\b(MPLS\d{4})\b")
_RE_PAGINA = re.compile(r"PAGINA:\s*(\d+)")
_RE_FECHA = re.compile(r"FECHA:\s*(\d{2}-\d{2}-\d{4})")
_RE_OFICINA = re.compile(r"OFICINA:\s*(\S+)")
# Textos separados por al menos dos espacios (un nombre como
# "LATAM AIRLINES GROUP S A" queda como un solo texto).
_RE_TEXTO = re.compile(r"\S+(?: \S+)*")


def _es_guiones(cuerpo: str) -> bool:
    s = cuerpo.strip()
    return len(s) > 20 and set(s) == {"-"}


def _columnas(cuerpo: str):
    """Columnas del encabezado: [(inicio, fin, campo|None, titulo)]. 'fin' es
    el inicio de la siguiente columna (la ultima llega al final de linea)."""
    titulos = [(m.start(), m.group()) for m in _RE_TEXTO.finditer(cuerpo)]
    cols = []
    ini_guion = None
    for i, (ini, titulo) in enumerate(titulos):
        fin = titulos[i + 1][0] if i + 1 < len(titulos) else ANCHO
        limpio = titulo.lstrip("- ").strip()
        if not limpio:
            # Un titulo que es solo guiones (" -   NUMERO" del 5434/5435) no es
            # columna: su espacio es de la siguiente. En el 5435 el NUMERO
            # viene como "0000001" desde la columna 2, bajo ese guion.
            ini_guion = ini if ini_guion is None else ini_guion
            continue
        if ini_guion is not None:
            ini, ini_guion = ini_guion, None
        cols.append((ini, fin, CAMPOS.get(limpio), limpio))
    return cols


def _asignar(cuerpo: str, cols):
    """Reparte los textos de una linea de detalle entre las columnas."""
    valores = {}
    for m in _RE_TEXTO.finditer(cuerpo):
        ini, fin = m.start(), m.end()
        mejor, solape_max = None, 0
        for c_ini, c_fin, campo, _ in cols:
            solape = min(fin, c_fin) - max(ini, c_ini)
            if solape > solape_max:
                mejor, solape_max = campo, solape
        if mejor is None:
            # Columna sin campo conocido (ej. el "-" inicial del 5434) o texto
            # fuera de toda columna: queda solo en LINEA_ORIGINAL.
            continue
        valores[mejor] = f"{valores[mejor]} {m.group()}" if mejor in valores else m.group()
    return valores


def _importe(texto: str) -> Decimal:
    t = texto.replace(",", "").strip()
    negativo = t.endswith("-")
    if negativo:
        t = "-" + t[:-1]
    return Decimal(t)


def _fecha(texto: str) -> str:
    for formato in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(texto.strip(), formato).date().isoformat()
        except ValueError:
            continue
    raise ValueError(texto)


CABECERA = "MEDIOS DE PAGO - CENTRO ADMINISTRADOR"


def _header_invalido(n, tipo, detalle, valor=None):
    return RecordError(n, None, "HEADER_INVALIDO", f"Encabezado {tipo} no coincide: {detalle}", valor)


class _LectorListado:
    """Maquina de estados del spool: fuera -> cabecera -> columnas -> detalle.

    Una cabecera de pagina (ASA '1' o el titulo del listado) reinicia la pagina
    y vuelve al estado 'cabecera'; las columnas se conservan entre paginas."""

    def __init__(self, tipo: str):
        self.tipo = tipo
        self.incidencias, self.errores, self.diagnosticos, self.cabeceras = [], [], [], []
        self.pagina = None
        self.estado = "fuera"
        self.cols = []
        self.actual = None

    def leer(self, lineas: list[str]) -> None:
        manejadores = {"cabecera": self._linea_cabecera, "columnas": self._linea_columnas}
        for n, linea in enumerate(lineas, start=1):
            if not linea.strip():
                continue
            asa, cuerpo = linea[:1], linea[1:].rstrip()
            if asa == "1" or CABECERA in cuerpo:
                self._nueva_pagina(n, cuerpo)
                continue
            manejadores.get(self.estado, self._linea_detalle)(n, cuerpo)

    def _fecha_cabecera(self, n: int, cuerpo: str):
        m = _RE_FECHA.search(cuerpo)
        if not m:
            return None
        if m.group(1) == "00-00-0000":
            self.diagnosticos.append(RecordError(n, "FECHA_LISTADO", "FECHA_LISTADO_NULA",
                                                 "La cabecera trae FECHA: 00-00-0000", m.group(1)))
            return None
        try:
            return _fecha(m.group(1))
        except ValueError:
            self.diagnosticos.append(RecordError(n, "FECHA_LISTADO", "FECHA_LISTADO_INVALIDA",
                                                 "Fecha de cabecera no reconocida", m.group(1)))
            return None

    def _nueva_pagina(self, n: int, cuerpo: str) -> None:
        self.pagina = {"numero_linea": n, "fecha_listado": None, "programa": None, "titulo": None,
                       "numero_pagina": None, "oficina": None}
        self.pagina["fecha_listado"] = self._fecha_cabecera(n, cuerpo)
        self.cabeceras.append(self.pagina)
        self.estado, self.actual = "cabecera", None

    def _linea_cabecera(self, _n: int, cuerpo: str) -> None:
        m = _RE_PROGRAMA.search(cuerpo)
        if m and self.pagina["programa"] is None:
            self.pagina["programa"] = m.group(1)
            pag = _RE_PAGINA.search(cuerpo)
            self.pagina["numero_pagina"] = int(pag.group(1)) if pag else None
            fin_titulo = pag.start() if pag else len(cuerpo)
            self.pagina["titulo"] = cuerpo[m.end():fin_titulo].strip()
            return
        m = _RE_OFICINA.search(cuerpo)
        if m:
            self.pagina["oficina"] = m.group(1)
            return
        if _es_guiones(cuerpo):
            self.estado = "columnas"

    def _linea_columnas(self, n: int, cuerpo: str) -> None:
        if _es_guiones(cuerpo):
            if not self.cols:
                self.errores.append(_header_invalido(n, self.tipo, "falta la linea de titulos de columna entre las lineas de guiones"))
            self.estado = "detalle"
            return
        self.cols = _columnas(" " + cuerpo)  # indices de columna = posicion en la linea completa
        for _, _, campo, titulo in self.cols:
            if campo is None and titulo:
                self.diagnosticos.append(RecordError(n, titulo, "COLUMNA_NO_RECONOCIDA",
                                                     f"Columna '{titulo}' del encabezado no tiene campo; su valor queda solo en LINEA_ORIGINAL",
                                                     titulo))
        if not any(c[2] == "numero" for c in self.cols):
            self.errores.append(_header_invalido(n, self.tipo, "los titulos de columna no traen la columna NUMERO",
                                                 cuerpo.strip()[:200]))

    def _linea_detalle(self, n: int, cuerpo: str) -> None:
        if _es_guiones(cuerpo):
            return
        valores = _asignar(" " + cuerpo, self.cols)
        if valores.get("numero"):
            self.actual = {"numero_linea": n, "numero_pagina": self.pagina["numero_pagina"],
                           "programa": self.pagina["programa"], "oficina": self.pagina["oficina"],
                           "fecha_listado": self.pagina["fecha_listado"],
                           "descripcion": None, "linea_original": enmascarar_linea(cuerpo)}
            self.actual.update(valores)
            self.incidencias.append(self.actual)
            return
        texto_linea = cuerpo.strip()
        if self.actual is not None and not texto_linea.upper().startswith(("TOTAL", "***")):
            previa = self.actual["descripcion"]
            self.actual["descripcion"] = f"{previa} {texto_linea}" if previa else texto_linea
            return
        self.diagnosticos.append(RecordError(n, None, "LINEA_NO_RECONOCIDA",
                                             "Linea de detalle sin NUMERO que no es continuacion de una incidencia",
                                             enmascarar_linea(texto_linea)[:200]))


def leer_listado(lineas: list[str], tipo: str = "PMPD1322"):
    """Recorre el spool y devuelve (incidencias, errores, diagnosticos, cabeceras).

    Cada incidencia es un dict con los campos del encabezado de su pagina mas
    numero_linea, numero_pagina, programa, oficina, fecha_listado, descripcion
    y linea_original (ya enmascarada). Si el archivo no empieza con la cabecera
    del listado devuelve un unico HEADER_INVALIDO, igual que los demas parsers
    cuando el encabezado no coincide."""
    primera = next((l for l in lineas if l.strip()), "")
    if CABECERA not in primera:
        return [], [_header_invalido(1, tipo, f"el archivo no es un listado PMPD1322 ({CABECERA})")], [], []
    lector = _LectorListado(tipo)
    lector.leer(lineas)
    return lector.incidencias, lector.errores, lector.diagnosticos, lector.cabeceras


def _validar_programa(cabeceras, permitidos, errores, tipo):
    """El programa de la cabecera (MPLS543x) debe ser el del insumo: un solo
    error por programa distinto, no uno por pagina."""
    vistos = set()
    for cab in cabeceras:
        prog = cab["programa"]
        if prog in permitidos or prog in vistos:
            continue
        vistos.add(prog)
        errores.append(_header_invalido(cab["numero_linea"], tipo,
                                        f"se esperaba el listado {' / '.join(permitidos)} y el archivo trae "
                                        f"{prog or 'una cabecera sin programa'}", prog))


def _validar_completa(inc, requeridos, errores):
    faltan = [c for c in requeridos if not inc.get(c)]
    if faltan:
        errores.append(RecordError(inc["numero_linea"], None, "INCIDENCIA_INCOMPLETA",
                                   "Incidencia sin " + ", ".join(c.upper() for c in faltan),
                                   inc.get("numero")))


def _controles_fecha(cabeceras, controles):
    fechas = sorted({c["fecha_listado"] for c in cabeceras if c["fecha_listado"]})
    controles.append({"codigo": "FECHA_LISTADO", "obtenido": fechas[0] if len(fechas) == 1 else fechas or None})


VERSION = "4"  # 4: listado de incidencias vacio = dia sin incidencias


def _convertir(inc, errores):
    """Convierte importes y fecha in place; acumula errores por campo."""
    for campo in CAMPOS_IMPORTE:
        if inc.get(campo):
            try:
                inc[campo] = _importe(inc[campo])
            except InvalidOperation:
                errores.append(RecordError(inc["numero_linea"], campo.upper(), "IMPORTE_INVALIDO",
                                           "Importe no numerico", inc[campo]))
    if inc.get("fecha_operacion"):
        try:
            inc["fecha_operacion"] = _fecha(inc["fecha_operacion"])
        except ValueError:
            errores.append(RecordError(inc["numero_linea"], "FECHA_OPERACION", "FECHA_INVALIDA",
                                       "Fecha de operacion no reconocida", inc["fecha_operacion"]))


def _sin_incidencias(source: Path, result: IngestionResult) -> bool:
    """Un listado de incidencias sin contenido es un dia sin incidencias, no un
    error: en produccion el job no imprime nada si no hay incidencias (ej.
    COBP...MPLC5435.D1261210.TXT llega en 0 bytes y el del dia siguiente trae
    cabecera + 1 incidencia). Queda Procesado con 0 filas y un diagnostico
    LISTADO_SIN_INCIDENCIAS para que se vea en la traza. Mismo criterio de
    "vacio" que ARCHIVO_VACIO en _listado_host (solo espacios/NUL)."""
    if source.read_bytes().replace(b"\x00", b" ").strip():
        return False
    result.diagnosticos.append(RecordError(None, None, "LISTADO_SIN_INCIDENCIAS",
                                           "El listado no trae contenido: se toma como dia sin incidencias"))
    result.controls.append({"codigo": "TOTAL_INCIDENCIAS", "obtenido": 0})
    return True


class PMPD1322Parser(Parser):
    """MPLS5434 MEP-INCIDENCIAS -> CON_PMPD1322_INCIDENCIA (padre) +
    CON_PMPD1322_OPERACION (detalle, una por incidencia)."""
    tipo_insumo = "PMPD1322"
    version = VERSION

    def parse(self, source: Path):
        result = IngestionResult(self.tipo_insumo)
        if _sin_incidencias(source, result):
            return result
        lineas = leer_texto(source, result, self.tipo_insumo)
        if lineas is None:
            return result
        incidencias, errores, diagnosticos, cabeceras = leer_listado(lineas, self.tipo_insumo)
        result.errors.extend(errores)
        result.diagnosticos.extend(diagnosticos)
        _validar_programa(cabeceras, PROGRAMAS_INCIDENCIAS, result.errors, self.tipo_insumo)
        for inc in incidencias:
            _validar_completa(inc, ("numero_referencia", "codigo_incidencia", "importe"), result.errors)
            _convertir(inc, result.errors)
            if not inc.get("descripcion"):
                result.diagnosticos.append(RecordError(inc["numero_linea"], "DESCRIPCION", "INCIDENCIA_SIN_COMERCIO",
                                                       "La incidencia no trae la linea del comercio", inc.get("numero")))
        if result.errors:
            return result
        for i, inc in enumerate(incidencias):
            key = f"inc{i}"
            result.reportes.append({
                "_key": key, "numero_linea": inc["numero_linea"], "oficina": inc.get("oficina"),
                "numero": inc.get("numero"), "numero_referencia": inc.get("numero_referencia"),
                "codigo_incidencia": inc.get("codigo_incidencia"), "razon": inc.get("razon"),
                "numero_tarjeta": enmascarar_tarjeta(inc.get("numero_tarjeta")) or None,
                "descripcion": inc.get("descripcion"),
            })
            result.records.append({
                "_report_key": key, "numero_linea": inc["numero_linea"],
                "fecha_operacion": inc.get("fecha_operacion"), "importe": inc.get("importe"),
                "codigo_mo": inc.get("codigo_mo"), "numero_pagina": inc.get("numero_pagina"),
            })
        result.controls.append({"codigo": "TOTAL_INCIDENCIAS", "obtenido": len(incidencias)})
        _controles_fecha(cabeceras, result.controls)
        result.controls.append({"codigo": "TOTAL_IMPORTE",
                                "obtenido": str(sum((r["importe"] or Decimal(0)) for r in result.records))})
        return result


class PMPD1322RedebanParser(Parser):
    """INCID-REDEBAN-2: listados MPLS5431/5432/5433 (consistencia) y MPLS5435
    (incidencias Redeban, con tarjeta, fecha, importe y COD M/O) ->
    CON_PMPD1322_CONSISTENCIA (una fila por incidencia)."""
    tipo_insumo = "PMPD1322_REDEBAN"
    version = VERSION

    def parse(self, source: Path):
        result = IngestionResult(self.tipo_insumo)
        if _sin_incidencias(source, result):
            return result
        lineas = leer_texto(source, result, self.tipo_insumo)
        if lineas is None:
            return result
        incidencias, errores, diagnosticos, cabeceras = leer_listado(lineas, self.tipo_insumo)
        result.errors.extend(errores)
        result.diagnosticos.extend(diagnosticos)
        _validar_programa(cabeceras, PROGRAMAS_REDEBAN, result.errors, self.tipo_insumo)
        for inc in incidencias:
            _validar_completa(inc, ("numero_referencia", "codigo_incidencia"), result.errors)
            _convertir(inc, result.errors)
        if result.errors:
            return result
        titulo = {c["programa"]: c["titulo"] for c in cabeceras}
        for inc in incidencias:
            result.records.append({
                "numero_linea": inc["numero_linea"], "programa": inc["programa"],
                "titulo_listado": titulo.get(inc["programa"]),
                "fecha_listado": inc.get("fecha_listado"),
                "numero_pagina": inc["numero_pagina"], "oficina": inc.get("oficina"),
                "numero": inc.get("numero"), "numero_referencia": inc.get("numero_referencia"),
                "codigo_incidencia": inc.get("codigo_incidencia"), "razon": inc.get("razon"),
                "codigo_solicitud": inc.get("codigo_solicitud"), "motivo_razon": inc.get("motivo_razon"),
                "numero_chargeback": inc.get("numero_chargeback"),
                "importe_actual": inc.get("importe_actual"), "importe_incoming": inc.get("importe_incoming"),
                "numero_tarjeta": enmascarar_tarjeta(inc.get("numero_tarjeta")) or None,
                "fecha_operacion": inc.get("fecha_operacion"), "importe": inc.get("importe"),
                "codigo_mo": inc.get("codigo_mo"),
                "descripcion": inc.get("descripcion"), "linea_original": inc["linea_original"],
            })
        result.controls.append({"codigo": "TOTAL_INCIDENCIAS", "obtenido": len(result.records)})
        _controles_fecha(cabeceras, result.controls)
        result.controls.append({"codigo": "PROGRAMAS", "obtenido": sorted({c["programa"] for c in cabeceras})})
        return result
