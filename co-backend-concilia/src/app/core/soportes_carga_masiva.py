"""Soportes Carga Masiva (hojas VISA, PMD y ESTRUCTURA) de una jornada.

Sigue el formato del ejemplo de la rama feature/concilia-exportacion-unificada
(docs/SOPORTES_CARGA_MASIVA_20261130.xlsx): valores calculados, sin formulas.
La plantilla (catalogos/soportes_carga_masiva_plantilla.xlsx) es ese ejemplo
sin fechas ni importes; en REF CONTABLE guarda el prefijo de cada fila con la
marca [FECHA].

- VISA: fecha en E2 y DEBITO/CREDITO de la Plantilla Maestra Credibanco,
  cruzados por cuenta y concepto.
- PMD: rango de fechas del archivo PMD en B1 y las columnas D..N de cada nivel.
  Los niveles del dia que la plantilla no trae se insertan en el orden del
  archivo.
- ESTRUCTURA: fecha de cuadre (M2, N2), REF CONTABLE y DEBITO, CREDITO, VALOR
  NETO, CANT. TRX DB/CR tomados del PMD por codigo de operacion, igual que
  las busquedas del soporte manual (=VLOOKUP($F, PMD!$C:$N, ...)).

No contabiliza ni certifica: es el soporte para revision.
"""
from __future__ import annotations

import re
from copy import copy
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from openpyxl import load_workbook

PLANTILLA = Path(__file__).resolve().parent.parent / "catalogos" / "soportes_carga_masiva_plantilla.xlsx"
MARCA_FECHA = "[FECHA]"
FILA_INICIAL = 4
FILA_FINAL_ESTRUCTURA = 3258  # rango de COUNTIF del soporte ($F$4:$F$3258)
# Columnas del PMD (D..N), en el orden de la hoja.
CAMPOS_PMD = (
    "debito_cantidad", "debito_valor", "debito_comision_intercambio", "debito_comision_admin", "debito_neto",
    "credito_cantidad", "credito_valor", "credito_comision_intercambio", "credito_comision_admin", "credito_neto",
    "total",
)
_PATRON_PMD = re.compile(r"PMDGeneralEntidad(\d{8}|\d{6})", re.I)


def _clave(texto: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(texto or "").upper())


def _nivel(valor: Any) -> str:
    return str(valor or "").strip()


def _numero(valor: Any) -> int | float | None:
    if valor is None or valor == "":
        return None
    n = Decimal(str(valor))
    if not n.is_finite():
        raise ValueError("Importe invalido")
    return int(n) if n == n.to_integral_value() else float(n)


def fecha_pmd(nombre_archivo: str | None, respaldo: date) -> date:
    """Fecha del reporte PMD tomada del nombre (PMDGeneralEntidadAAAAMMDD)."""
    m = _PATRON_PMD.search(nombre_archivo or "")
    if not m:
        return respaldo
    token = m.group(1)
    try:
        return datetime.strptime(token, "%Y%m%d" if len(token) == 8 else "%y%m%d").date()
    except ValueError:
        return respaldo


def nombre_descarga(fecha: date) -> str:
    return f"SOPORTES_CARGA_MASIVA_{fecha:%Y%m%d}.xlsx"


def _llenar_visa(hoja, fecha: date, filas_plantilla: Sequence[Mapping[str, Any]]) -> dict:
    hoja["E2"].value = fecha.strftime("%d%m%y")
    libres = [(r, str(hoja.cell(r, 2).value), _clave(hoja.cell(r, 3).value))
              for r in range(FILA_INICIAL, hoja.max_row + 1) if hoja.cell(r, 2).value is not None]
    usadas: set[int] = set()
    ultima = FILA_INICIAL - 1
    ubicadas, sin_ubicar = 0, []
    for f in sorted(filas_plantilla, key=lambda x: x.get("fila") or 0):
        cuenta, concepto = str(f.get("cuenta") or ""), _clave(f.get("concepto"))
        candidatas = [x for x in libres if x[1] == cuenta and x[0] not in usadas]
        coinciden = [x for x in candidatas if x[2] == concepto] or [
            x for x in candidatas if concepto and (x[2].startswith(concepto[:20]) or concepto.startswith(x[2][:20]))]
        if not coinciden:
            sin_ubicar.append(f.get("fila"))
            continue
        # Entre filas repetidas, la siguiente en el orden de la hoja.
        fila = min(coinciden, key=lambda x: (x[0] < ultima, abs(x[0] - ultima)))[0]
        usadas.add(fila)
        ultima = fila
        hoja.cell(fila, 6).value = _numero(f.get("debito"))
        hoja.cell(fila, 7).value = _numero(f.get("credito"))
        ubicadas += 1
    return {"ubicadas": ubicadas, "sin_ubicar": sin_ubicar}


def _ordenar_pmd(plantilla: list[tuple[Any, str]], filas: Sequence[Mapping[str, Any]]) -> list[tuple[Any, str, Mapping | None]]:
    """Une los niveles de la plantilla con los del archivo sin perder el orden de ninguno."""
    posiciones: dict[str, list[int]] = {}
    for i, (_, nivel) in enumerate(plantilla):
        posiciones.setdefault(nivel, []).append(i)
    asignado: dict[int, Mapping] = {}
    nuevas_despues: dict[int, list[Mapping]] = {}
    cursor = -1
    for f in filas:
        nivel = _nivel(f.get("nivel"))
        libres = [i for i in posiciones.get(nivel, []) if i not in asignado]
        adelante = [i for i in libres if i > cursor]
        if adelante:
            cursor = adelante[0]
            asignado[cursor] = f
        elif libres:
            asignado[libres[0]] = f
        else:
            nuevas_despues.setdefault(cursor, []).append(f)
    salida: list[tuple[Any, str, Mapping | None]] = []
    for f in nuevas_despues.get(-1, []):
        salida.append((f.get("producto_servicio"), _nivel(f.get("nivel")), f))
    for i, (producto, nivel) in enumerate(plantilla):
        salida.append((producto, nivel, asignado.get(i)))
        for f in nuevas_despues.get(i, []):
            salida.append((f.get("producto_servicio"), _nivel(f.get("nivel")), f))
    return salida


def _llenar_pmd(hoja, fecha: date, filas: Sequence[Mapping[str, Any]]) -> dict:
    hoja["B1"].value = f"{fecha:%d/%m/%Y} - {fecha:%d/%m/%Y}"
    ultima = hoja.max_row
    plantilla = [(hoja.cell(r, 2).value, _nivel(hoja.cell(r, 3).value)) for r in range(FILA_INICIAL, ultima + 1)]
    orden = _ordenar_pmd(plantilla, filas)
    estilos = [copy(hoja.cell(ultima, c)._style) for c in range(1, 16)]
    for i, (producto, nivel, dato) in enumerate(orden):
        r = FILA_INICIAL + i
        if r > ultima:
            for c in range(1, 16):
                hoja.cell(r, c)._style = copy(estilos[c - 1])
        hoja.cell(r, 2).value = producto
        hoja.cell(r, 3).value = nivel or None
        for c, campo in enumerate(CAMPOS_PMD, start=4):
            hoja.cell(r, c).value = _numero(dato.get(campo)) if dato else None
    return {"filas": len(filas), "insertadas": len(orden) - len(plantilla)}


def _llenar_estructura(hoja, fecha: date, filas_pmd: Sequence[Mapping[str, Any]]) -> dict:
    texto = fecha.strftime("%d%m%y")
    hoja["M2"].value = texto
    hoja["N2"].value = datetime(fecha.year, fecha.month, fecha.day)
    por_nivel: dict[str, Mapping] = {}
    for f in filas_pmd:  # como VLOOKUP: la primera fila del nivel
        por_nivel.setdefault(_nivel(f.get("nivel")), f)
    con_valor = 0
    for r in range(FILA_INICIAL, FILA_FINAL_ESTRUCTURA + 1):
        for c in (13, 28):  # REF CONTABLE (M) y su copia (AB)
            v = hoja.cell(r, c).value
            if isinstance(v, str) and v.endswith(MARCA_FECHA):
                hoja.cell(r, c).value = v[: -len(MARCA_FECHA)] + texto
        dato = por_nivel.get(_nivel(hoja.cell(r, 6).value))
        if dato is None:
            continue
        debito = _numero(dato.get("debito_valor")) or 0
        credito = -(_numero(dato.get("credito_valor")) or 0)
        neto = debito + credito
        hoja.cell(r, 14).value = debito
        hoja.cell(r, 15).value = credito
        hoja.cell(r, 16).value = neto
        hoja.cell(r, 17).value = _numero(dato.get("debito_cantidad")) or 0
        hoja.cell(r, 18).value = _numero(dato.get("credito_cantidad")) or 0
        hoja.cell(r, 29).value = neto
        con_valor += 1
    return {"filas_con_pmd": con_valor}


def generar_soportes(*, fecha_contable: date, filas_plantilla: Iterable[Mapping[str, Any]] | None,
                     filas_pmd: Sequence[Mapping[str, Any]] | None, nombre_pmd: str | None,
                     plantilla: Path = PLANTILLA) -> tuple[bytes, dict]:
    libro = load_workbook(plantilla)
    try:
        filas_pmd = list(filas_pmd or [])
        resumen = {
            "visa": _llenar_visa(libro["VISA"], fecha_contable, list(filas_plantilla or [])),
            "pmd": _llenar_pmd(libro["PMD"], fecha_pmd(nombre_pmd, fecha_contable), filas_pmd),
            "estructura": _llenar_estructura(libro["ESTRUCTURA"], fecha_contable, filas_pmd),
        }
        salida = BytesIO()
        libro.save(salida)
    finally:
        libro.close()
    return salida.getvalue(), resumen
