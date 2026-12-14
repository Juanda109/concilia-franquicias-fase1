"""International Settlement Service (PDF de VISA): detalle de transferencia
de fondos (FTSRE) de la liquidacion.

Estructura (texto del PDF en modo layout, muestra real
"International SS_Data_2026-12-10.pdf"):

  Processing Date      10 Dec 2026
  FTSRE   Funds Transfer Name   Currency Code   Net   Type   Value Date   Processing Date
  Settlement Service: INTERNATIONAL SETTLEMENT (1)
  10021053 (BANCO BILBAO VIZCAYA ARGENTARIA COLOMBIA S.A. "BBVA      <- entidad, puede
  COLOMBIA")                                                            ir en 2 lineas
  1000804671   Bbva Colombia   USD   296,096.53   CR   10 Dec 2026   10 Dec 2026
  Settlement Service: COLOMBIA VCSS NNSS (134) - Currency: COP
  10021053 (BANCO ... "BBVA
  COLOMBIA")
  9000817305   Banco Bilbao Vizcaya Argentaria                       <- fila partida en
     Colombia   COP   27,799,002.99   DB              10 Dec 2026       2 lineas, sin
  Total:                              27,799,002.99   DB                Value Date

Cada fila queda con su servicio de liquidacion (SERVICIO_LIQUIDACION /
SERVICIO_CODIGO). Cuando un servicio trae linea "Total:", la suma de sus filas
(CR suma, DB resta) debe dar ese total: si no, DESCUADRE_TOTAL_SERVICIO.

El MONTO_NETO de la FTSRE del servicio internacional coincide con el NET
SETTLEMENT AMOUNT del VSS del mismo proceso (ver conciliacion_visa en el back).
"""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from pypdf import PdfReader

from app.ingestion.result import IngestionResult, RecordError
from app.parsers.base import Parser

_MESES = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6,
          'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12}

_FECHA = r'\d{2}\s[A-Za-z]{3}\s\d{4}'
_SERVICIO_RE = re.compile(r'^Settlement Service:\s*(.+?)\s*\((\d+)\)(?:\s*-\s*Currency:\s*([A-Z]{3}))?\s*$')
_GRUPO_INICIO_RE = re.compile(r'^\d+\s*\(')
_GRUPO_RE = re.compile(r'^(\d+)\s*\((.+)\)$')
_FILA_INICIO_RE = re.compile(r'^\s*\d{6,}\s{2,}\S')
_FILA_RE = re.compile(
    r'^\s*(\d{6,})\s{2,}(.+?)\s{2,}([A-Z]{3})\s{2,}([\d,]+\.\d{2})\s{2,}(CR|DB)(?P<fechas>(?:\s+' + _FECHA + r'){1,2})\s*$'
)
_TOTAL_RE = re.compile(r'^Total:\s+([\d,]+\.\d{2})\s+(CR|DB)\s*$')
_OMITIR_PREFIJOS = ("Processing Date", "Value Date", "FTSRE", "Code", "Report generated on")
# Con una sola fecha, la distancia desde CR/DB dice en que columna esta: en las
# filas con las dos fechas la Value Date queda a ~18 espacios del tipo y la
# Processing Date a ~40; la fila COP del 10-12-2026 trae solo la segunda (~50).
_DISTANCIA_MIN_PROCESAMIENTO = 30
# Lineas que se juntan como maximo para completar una fila o una entidad.
_MAX_LINEAS_PARTIDAS = 3


def _fecha(v):
    """"03 Jul 2026" -> "2026-07-03"; None si no calza."""
    m = re.match(r"^(\d{2})\s+([A-Za-z]{3})\s+(\d{4})$", (v or "").strip())
    if not m:
        return None
    mes = _MESES.get(m.group(2).upper())
    if not mes:
        return None
    try:
        return date(int(m.group(3)), mes, int(m.group(1))).isoformat()
    except ValueError:
        return None


def _monto(v):
    return Decimal(v.replace(",", ""))


def _fechas_fila(cola):
    """(fecha_valor, fecha_procesamiento) a partir del texto despues de CR/DB."""
    fechas = list(re.finditer(_FECHA, cola))
    if len(fechas) == 2:
        return _fecha(fechas[0].group()), _fecha(fechas[1].group())
    if fechas[0].start() >= _DISTANCIA_MIN_PROCESAMIENTO:
        return None, _fecha(fechas[0].group())
    return _fecha(fechas[0].group()), None


def _neto(filas):
    return sum((f["MONTO_NETO"] if f["NATURALEZA"] == "CR" else -f["MONTO_NETO"] for f in filas), Decimal(0))


class ISSParser(Parser):
    tipo_insumo = "ISS"
    version = "2"  # 2: servicios de liquidacion, filas/entidades partidas, cuadre contra "Total:"

    def parse(self, source: Path):
        r = IngestionResult(self.tipo_insumo)
        try:
            reader = PdfReader(source)
            lineas = [linea for pagina in reader.pages
                      for linea in (pagina.extract_text(extraction_mode="layout") or "").split("\n")]
        except Exception as exc:
            r.errors.append(RecordError(None, None, "PDF_INVALIDO", str(exc)))
            return r
        if not any(linea.strip().startswith("FTSRE") for linea in lineas):
            r.errors.append(RecordError(1, None, "HEADER_INVALIDO",
                                        "Encabezado ISS no coincide: el PDF no trae la tabla FTSRE del International SS"))
            return r

        servicio = {"SERVICIO_LIQUIDACION": None, "SERVICIO_CODIGO": None}
        entidad_codigo = entidad_nombre = None
        filas_servicio = []
        registro_actual = None
        pendiente = None   # (tipo, numero_linea, [textos]) de una fila o entidad partida
        totales = []

        def cerrar_pendiente():
            nonlocal pendiente
            if pendiente:
                tipo, n, partes = pendiente
                codigo = "FILA_INCOMPLETA" if tipo == "fila" else "ENTIDAD_INCOMPLETA"
                r.errors.append(RecordError(n, None, codigo, "No se pudo leer completa en el PDF",
                                            " ".join(p.strip() for p in partes)[:200]))
            pendiente = None

        def leer_fila(n, texto):
            nonlocal registro_actual
            m = _FILA_RE.match(texto.rstrip())
            if not m:
                return False
            fecha_valor, fecha_proc = _fechas_fila(m.group("fechas"))
            registro_actual = {
                "numero_linea": n,
                **servicio,
                "ENTIDAD_CODIGO": entidad_codigo,
                "ENTIDAD_NOMBRE": entidad_nombre,
                "FTSRE": m.group(1),
                "NOMBRE": re.sub(r"\s+", " ", m.group(2)).strip(),
                "MONEDA": m.group(3),
                "MONTO_NETO": _monto(m.group(4)),
                "NATURALEZA": m.group(5),
                "FECHA_VALOR": fecha_valor,
                "FECHA_PROCESAMIENTO": fecha_proc,
            }
            r.records.append(registro_actual)
            filas_servicio.append(registro_actual)
            return True

        def leer_entidad(texto):
            nonlocal entidad_codigo, entidad_nombre, registro_actual
            m = _GRUPO_RE.match(re.sub(r"\s+", " ", texto).strip())
            if not m:
                return False
            entidad_codigo, entidad_nombre = m.group(1), m.group(2).strip()
            registro_actual = None
            return True

        for n, linea in enumerate(lineas, start=1):
            limpia = linea.strip()
            if not limpia or limpia.startswith(_OMITIR_PREFIJOS):
                continue

            if pendiente:
                tipo, n0, partes = pendiente
                partes.append(linea)
                junto = "  ".join(p.strip() for p in partes) if tipo == "fila" else " ".join(p.strip() for p in partes)
                if (leer_fila(n0, junto) if tipo == "fila" else leer_entidad(junto)):
                    pendiente = None
                elif len(partes) >= _MAX_LINEAS_PARTIDAS:
                    cerrar_pendiente()
                continue

            m = _SERVICIO_RE.match(limpia)
            if m:
                servicio = {"SERVICIO_LIQUIDACION": m.group(1).strip(), "SERVICIO_CODIGO": m.group(2)}
                filas_servicio = []
                entidad_codigo = entidad_nombre = None
                registro_actual = None
                continue

            m = _TOTAL_RE.match(limpia)
            if m:
                total = _monto(m.group(1)) * (1 if m.group(2) == "CR" else -1)
                totales.append((n, servicio["SERVICIO_LIQUIDACION"], total, _neto(filas_servicio)))
                registro_actual = None
                continue

            if _GRUPO_INICIO_RE.match(limpia):
                if not leer_entidad(limpia):
                    pendiente = ("entidad", n, [linea])
                continue

            if _FILA_INICIO_RE.match(linea):
                if not leer_fila(n, linea):
                    pendiente = ("fila", n, [linea])
                continue

            # El nombre de la entidad se parte en 2 lineas cuando es largo
            # (ej. "Banco Bilbao Vizcaya Argentaria" + "Colombia").
            if registro_actual is not None:
                registro_actual["NOMBRE"] = f'{registro_actual["NOMBRE"]} {limpia}'.strip()
        cerrar_pendiente()

        for n, nombre, total, suma in totales:
            if total != suma:
                r.errors.append(RecordError(n, "MONTO_NETO", "DESCUADRE_TOTAL_SERVICIO",
                                            f"Servicio {nombre}: la suma de las filas da {suma}, el Total: del PDF {total}",
                                            str(total)))
            else:
                r.controls.append({"codigo": "CUADRE_TOTAL_SERVICIO", "servicio": nombre,
                                   "obtenido": str(total), "estado": "OK"})
        r.controls.append({"codigo": "TOTAL_REGISTROS", "obtenido": len(r.records)})
        return r
