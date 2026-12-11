"""Tabla "Resultados de conciliacion" para el agente: una fila por cuenta.

Mismas reglas que construirFilasReporte()/grupoEstado() de app.js, para que el
agente responda lo mismo que muestra la pantalla. No recalcula importes: solo
lleva a una forma comun lo que ya calcularon los tres motores.
"""
from __future__ import annotations

FUENTES_HOST = ("HA22", "HA26", "HA32")
_GRUPOS = {
    "Conciliado": ("COINCIDE", "CONCILIADO", "CUADRA"),
    "Con diferencia": ("CON_DIFERENCIA", "DESCUADRE"),
    "No aplica": ("SIN_CONSULTA_HOST",),
    "Sin información suficiente": (
        "SIN_INFORMACION", "FUENTES_NO_DISPONIBLES", "DATO_INCOMPLETO", "SIN_MOVIMIENTOS_FRANQUICIA",
        "IMPORTES_FRANQUICIA_INCOMPLETOS", "INSUMO_FALTANTE", "SIN_FILAS_ESTRUCTURA", "FECHA_HOST_NO_COINCIDE"),
}


def grupo_estado(estado: str | None) -> str:
    for grupo, estados in _GRUPOS.items():
        if estado in estados:
            return grupo
    return "Pendiente de conciliación"


def filas_credibanco(d: dict, conceptos: dict[str, str]) -> list[dict]:
    return [{"franquicia": "CREDIBANCO", "cuenta": c.get("cuenta_host"),
             "concepto": conceptos.get(c.get("id_regla"), c.get("id_regla")),
             "fuente_host": c.get("fuente_host"), "valor_franquicia": c.get("valor_franquicia"),
             "valor_host": c.get("valor_host"), "diferencia": c.get("diferencia"),
             "estado": grupo_estado(c.get("estado")), "estado_motor": c.get("estado")}
            for c in d.get("cruces_host_credibanco_diagnosticos") or []]


def filas_cuadre(franquicia: str, cuentas: list[dict]) -> list[dict]:
    filas = []
    for c in cuentas:
        host = c.get("host") or {}
        fuente = next((t for t in FUENTES_HOST if (host.get(t) or {}).get("obligatoria")), None)
        h = host.get(fuente) or {}
        filas.append({"franquicia": franquicia, "cuenta": c.get("cuenta"), "fuente_host": fuente,
                      "valor_franquicia": c.get("neto_pmd", c.get("esperado")), "valor_host": h.get("neto"),
                      "diferencia": h.get("diferencia"), "estado": grupo_estado(c.get("estado")),
                      "estado_motor": c.get("estado")})
    return filas


def _incompletos(d: dict):
    return (d.get("cobertura") or {}).get("insumos_incompletos")


def resumir(fecha: str, credibanco: dict, redeban: dict, visa: dict, conceptos: dict[str, str]) -> dict:
    filas = filas_credibanco(credibanco, conceptos)
    if redeban.get("estado") != "INSUMO_PMD_FALTANTE":
        filas += filas_cuadre("REDEBAN", redeban.get("cuentas") or [])
    filas += filas_cuadre("VISA", visa.get("cuentas") or [])
    conteo: dict[str, dict[str, int]] = {}
    for f in filas:
        g = conteo.setdefault(f["franquicia"], {})
        g[f["estado"]] = g.get(f["estado"], 0) + 1
    plantilla = credibanco.get("plantilla_maestra") or {}
    return {
        "fecha_contable": fecha,
        "conteo_por_estado": conteo,
        "cuentas": [f for f in filas if f["estado"] != "No aplica"],
        "nota_cuentas": "Se omiten las cuentas 'No aplica' (sin consulta Host definida); el conteo si las incluye.",
        "credibanco": {"estado": credibanco.get("estado"), "insumos": credibanco.get("insumos"),
                       "carta_posicion_neta": credibanco.get("carta_posicion_neta"),
                       "controles_plantilla": plantilla.get("controles"),
                       "advertencias": plantilla.get("advertencias"),
                       "insumos_incompletos": _incompletos(plantilla),
                       "pendientes": credibanco.get("pendientes")},
        "redeban": {"estado": redeban.get("estado"), "advertencias": redeban.get("advertencias"),
                    "validador": [{k: v.get(k) for k in ("nivel_1", "control", "estado")}
                                  for v in redeban.get("validador") or []],
                    "insumos_incompletos": _incompletos(redeban)},
        "visa": {"estado": visa.get("estado"), "insumos": visa.get("insumos"), "controles": visa.get("controles"),
                 "capturas_faltantes": (visa.get("liquidacion") or {}).get("capturas_requeridas_faltantes"),
                 "advertencias": visa.get("advertencias"), "pendientes": visa.get("pendientes"),
                 "insumos_incompletos": _incompletos(visa)},
    }
