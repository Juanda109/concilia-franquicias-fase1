"""Rechazos y controles de los listados Host batch en la conciliacion Credibanco.

Tres piezas puras (sin BD), llevadas de la rama integration/concilia-v11-consolidada
(batch_monetario_v8 / g65_credibanco_inc021 / criterios_v27) al esquema de local-dev:

* G65 (Plantilla Maestra, fila 65, cuenta 196095001830): neto de las incidencias
  del listado MPLS5434 (PMPD1322): codigo 05 suma, codigos 06 y 25 restan, sobre
  el valor absoluto del importe. Se compara contra el neto Host (debe - haber) de
  la cuenta en cada fuente HA22/HA26/HA32 por separado. Es un CANDIDATO: la regla
  no esta homologada por Operaciones, asi que no entra en F57 ni en los subtotales.
* Estado de conciliacion con rechazos: Host = franquicia -> CONCILIADO;
  Host - franquicia = rechazos -> CONCILIO_CON_DIFERENCIA; si no -> NO_CONCILIA.
* Control MRLS7801 (PMRD8000): por seccion, TOTAL - descuento - intercambio debe
  dar 0 y la suma de los conceptos debe igualar el TOTAL (en valor absoluto, el
  listado imprime el TOTAL con signo contrario).
* Cobertura de carga: filas persistidas = TOTAL_REGISTROS declarado por el parseo.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

CERO = Decimal(0)
CUENTA_G65 = "196095001830"
CODIGOS_SUMAN = frozenset({"05"})
CODIGOS_RESTAN = frozenset({"06", "25"})
FUENTES_HOST = ("HA22", "HA26", "HA32")
CAMPOS_PMRD8000 = ("valor_operaciones", "valor_propinas", "valor_iva", "valor_total",
                   "valor_descuento", "valor_intercambio")


def _dec(valor: Any) -> Decimal | None:
    if valor is None or valor == "" or isinstance(valor, (bool, float)):
        return None
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None
    return numero if numero.is_finite() else None


def _txt(valor: Decimal | None) -> str | None:
    return None if valor is None else str(valor)


def codigo_incidencia(valor: Any) -> str:
    """'5', '05' y ' 05 ' son el mismo codigo."""
    texto = str(valor or "").strip()
    return texto.zfill(2) if texto.isdigit() else texto


def estado_con_rechazos(franquicia: Decimal | None, host: Decimal | None,
                        rechazos: Decimal | None) -> str:
    """Regla de criterios_v27 (tabla de 10 cuentas dada por el usuario)."""
    if franquicia is None or host is None:
        return "SIN_INFORMACION"
    diferencia = host - franquicia
    if diferencia == 0:
        return "CONCILIADO"
    if rechazos is not None and rechazos != 0 and diferencia == rechazos:
        return "CONCILIO_CON_DIFERENCIA"
    return "NO_CONCILIA"


def _host_por_fuente(movimientos_host: Sequence[Mapping] | None, cuenta: str) -> dict:
    """Neto por fuente de una cuenta (sumando centros, nunca fuentes entre si)."""
    salida = {}
    if movimientos_host is None:
        return salida
    for fuente in FUENTES_HOST:
        grupos = [g for g in movimientos_host if g.get("cuenta") == cuenta and g.get("fuente") == fuente]
        if not grupos:
            continue
        if any(g.get("neto_debe_menos_haber") is None for g in grupos):
            salida[fuente] = {"neto": None, "movimientos": sum(g.get("cantidad") or 0 for g in grupos),
                              "estado": "DATO_INCOMPLETO"}
            continue
        salida[fuente] = {"neto": sum((Decimal(g["neto_debe_menos_haber"]) for g in grupos), CERO),
                          "movimientos": sum(g.get("cantidad") or 0 for g in grupos), "estado": "CALCULADO"}
    return salida


def calcular_g65(incidencias: Sequence[Mapping] | None, *, id_archivo: int | None,
                 movimientos_host: Sequence[Mapping] | None,
                 fuentes_host_procesadas: Sequence[str] = ()) -> dict:
    """Candidato G65 desde MPLS5434. `incidencias` None = PMPD1322 no procesado."""
    base = {"celda": "G65", "fila": 65, "cuenta": CUENTA_G65, "insumo": "PMPD1322", "reporte": "MPLS5434",
            "id_archivo": id_archivo, "regla": "05 suma; 06 y 25 restan (valor absoluto del importe)",
            "valor": None, "por_codigo": [], "lineas_origen": [], "host": [],
            "homologado": False, "suma_en_plantilla": False}
    if incidencias is None:
        return {**base, "estado": "INSUMO_PMPD1322_FALTANTE"}
    grupos: dict[str, dict] = defaultdict(lambda: {"cantidad": 0, "importe": CERO})
    sin_importe = []
    for inc in incidencias:
        codigo = codigo_incidencia(inc.get("codigo_incidencia"))
        importe = _dec(inc.get("importe"))
        if importe is None:
            sin_importe.append(inc.get("numero_linea"))
            continue
        grupos[codigo]["cantidad"] += 1
        grupos[codigo]["importe"] += abs(importe)
        base["lineas_origen"].append(inc.get("numero_linea"))
    base["por_codigo"] = [
        {"codigo": c, "cantidad": g["cantidad"], "importe": str(g["importe"]),
         "efecto": "SUMA" if c in CODIGOS_SUMAN else "RESTA" if c in CODIGOS_RESTAN else "SIN_REGLA"}
        for c, g in sorted(grupos.items())]
    if sin_importe:
        return {**base, "estado": "INCIDENCIA_SIN_IMPORTE", "detalle": sin_importe}
    if not grupos:
        return {**base, "valor": "0", "estado": "SIN_INCIDENCIAS"}
    fuera = sorted(set(grupos) - CODIGOS_SUMAN - CODIGOS_RESTAN)
    if fuera:
        # Igual que en v11: un codigo sin regla no se adivina ni se descarta.
        return {**base, "estado": "CODIGOS_SIN_REGLA", "detalle": fuera}
    neto = sum((g["importe"] if c in CODIGOS_SUMAN else -g["importe"] for c, g in grupos.items()), CERO)
    host = _host_por_fuente(movimientos_host, CUENTA_G65)
    procesadas = set(fuentes_host_procesadas)
    comparacion = []
    for fuente in FUENTES_HOST:
        if fuente not in procesadas:
            comparacion.append({"fuente": fuente, "neto_host": None, "movimientos": None,
                                "diferencia": None, "estado": "INSUMO_FALTANTE"})
            continue
        h = host.get(fuente, {"neto": CERO, "movimientos": 0, "estado": "SIN_MOVIMIENTO_HOST"})
        if h["neto"] is None:
            comparacion.append({"fuente": fuente, "neto_host": None, "movimientos": h["movimientos"],
                                "diferencia": None, "estado": "DATO_INCOMPLETO"})
            continue
        # La cuenta 196095001830 no tiene otra fuente de franquicia en la plantilla: 0.
        comparacion.append({"fuente": fuente, "neto_host": str(h["neto"]), "movimientos": h["movimientos"],
                            "diferencia": str(h["neto"] - neto),
                            "estado": estado_con_rechazos(CERO, h["neto"], neto)})
    return {**base, "valor": str(neto), "host": comparacion, "estado": "CANDIDATO_PENDIENTE_HOMOLOGACION"}


def control_pmrd8000(filas: Sequence[Mapping] | None, *, id_archivo: int | None) -> dict:
    """Control del listado MRLS7801 por seccion. `filas` None = PMRD8000 no procesado."""
    if filas is None:
        return {"insumo": "PMRD8000", "reporte": "MRLS7801", "id_archivo": id_archivo,
                "estado": "INSUMO_PMRD8000_FALTANTE", "secciones": []}
    por_seccion: dict[str, list] = defaultdict(list)
    for f in filas:
        por_seccion[str(f.get("seccion") or "").strip()].append(f)
    secciones = []
    for seccion, grupo in por_seccion.items():
        totales = [f for f in grupo if str(f.get("detalle") or "").strip().upper() == "TOTAL"]
        conceptos = [f for f in grupo if f not in totales]
        salida = {"seccion": seccion, "conceptos": len(conceptos),
                  "registros": sum(int(f.get("numero_registros") or 0) for f in conceptos)}
        if len(totales) != 1:
            secciones.append({**salida, "estado": "SIN_TOTAL" if not totales else "TOTAL_REPETIDO"})
            continue
        t = totales[0]
        valores = {c: _dec(t.get(c)) for c in CAMPOS_PMRD8000}
        if any(valores[c] is None for c in ("valor_total", "valor_descuento", "valor_intercambio")):
            secciones.append({**salida, "estado": "DATO_INCOMPLETO"})
            continue
        neto = valores["valor_total"] - valores["valor_descuento"] - valores["valor_intercambio"]
        descuadres = []
        for campo in CAMPOS_PMRD8000:
            if valores[campo] is None:
                continue
            suma = sum((_dec(f.get(campo)) or CERO for f in conceptos), CERO)
            if abs(suma) != abs(valores[campo]):
                descuadres.append({"campo": campo, "conceptos": str(suma), "total": str(valores[campo])})
        estado = "CUADRA" if neto == 0 and not descuadres else "DESCUADRE"
        secciones.append({**salida, **{c: _txt(v) for c, v in valores.items()},
                          "total_menos_descuento_menos_intercambio": str(neto),
                          "descuadres_conceptos": descuadres, "estado": estado})
    estado = ("SIN_SECCIONES" if not secciones else
              "CUADRA" if all(s["estado"] == "CUADRA" for s in secciones) else "DESCUADRE")
    return {"insumo": "PMRD8000", "reporte": "MRLS7801", "id_archivo": id_archivo,
            "estado": estado, "secciones": secciones,
            "formula": "Por seccion: TOTAL - descuento - intercambio = 0 y suma de conceptos = TOTAL"}


def controlar_cobertura(cargas: Sequence[Mapping]) -> dict:
    """cargas: [{insumo, id_archivo, declarados (TOTAL_REGISTROS), persistidos (COUNT(*))}]."""
    archivos = []
    for c in cargas:
        declarados, persistidos = c.get("declarados"), c.get("persistidos")
        completa = type(declarados) is int and type(persistidos) is int and declarados == persistidos
        archivos.append({"insumo": c.get("insumo"), "id_archivo": c.get("id_archivo"),
                         "declarados": declarados, "persistidos": persistidos, "completa": completa})
    incompletos = sorted({a["insumo"] for a in archivos if not a["completa"]})
    return {"completa": not incompletos, "insumos_incompletos": incompletos, "archivos": archivos,
            "regla": "Filas guardadas = TOTAL_REGISTROS que declaro el parseo al leer el archivo"}
