"""Lectura de PostgreSQL para los Soportes Carga Masiva (ver app.core.soportes_carga_masiva). Solo lee."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from psycopg.rows import dict_row

from app.core.soportes_carga_masiva import CAMPOS_PMD, generar_soportes
from app.repositories.cierre_credibanco import CierreCredibancoRepository
from app.repositories.conciliacion_visa import ConciliacionVisaRepository
from app.repositories.plantilla_captura import PlantillaCapturaRepository

# Filas 4-29 (CUADRE CANJE ENVIADO) y 42-54 (CUADRE CANJE MANUAL) de la hoja VISA,
# donde se digitan los valores sin fuente automatica (ver plantilla_captura). Mismo orden que co-frontend-concilia/public/
# plantilla_maestra_layout.js; la fila 5 es la compensacion VISA (F5).
FILAS_DIGITABLES = {
    4: ("196095001035", "017- VR. COMPENSACION BBVA"),
    5: ("196095001063", "017- VR. COMPENSACION VISA"),
    6: ("299095107", "017- PAGOS EFECTUADOS CENTRO 0"),
    7: ("196095001850", "017- CJE ENV AVANCE TC AJENA TF Y MP47 NAL -MP2"),
    8: ("196095001851", "017- CJE ENV DEV AVANC MP47 TC BBVA EN LA RED -MP2"),
    9: ("299095843", "017- VR. COMPENSACION BBVA"),
    10: ("196095001853", "017- CJE ENV REPRESENT MP47 AVANCE TC AJENA OF BBVA -MP2"),
    11: ("196095001854", "017- CJE ENV DEV A ENT ADQUIRENT PGO TC BBVA EN MP47 -MP2"),
    12: ("196095001855", "017- CANJE ENV REV PGOS TC AJENA POR MP47-MP2 COD24"),
    13: ("196095001856", "017- CANJE ENV REPRESENTACIONPGOS POR MP47 -MP2"),
    14: ("196095001847", "017- CANJE ENVIADO AMEX NACIONAL HA32"),
    15: ("196095001857", "017- CANJE ENV VENTAS NAL EN TF Y MP47 HA26"),
    16: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    17: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    18: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    19: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    20: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    21: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    22: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    23: ("196095001859", "017- CANJE ENV DEVOLUCION VENTAS 16-MP2 HA26"),
    24: ("196095001860", "017- CJE ENVIADO VISA REV VENTAS 26-MP2"),
    25: ("411514005", "017-TII RECIBIDA EMISOR VISA OP REVER VENTAS"),
    26: ("196095001861", "017- CANJE ENV REPRESENTACION VENTAS 36 -MP2"),
    27: ("196095001864", "017- CJE ENV  TX 26 AMEX -MP2"),
    28: ("299095833", "017- CJE ENV REVERSION AVANCE HA26 22"),
    29: ("196095001221", "017- ORIGINAL REEMBOLSO"),
    42: ("196095001221", "017- EXTRACOMPENSACION VISA"),
    43: ("196095001848", "017- VOU AMEX"),
    44: ("299095038", "017- MOV. INCOMING NACIONAL"),
    45: ("196095001815", "INTEROPERABILIDAD ADQ"),
    46: ("419595025", "017- VR. FINANCIACION POR CANJE ENVIADO"),
    47: ("519095145", "017- DIF TASA DE CAMBIO RED (EXTRACOM)"),
    48: ("196095001839", "017-depos inter master credibanco"),
    49: ("196095001839", "017-Dif depos inter master credibanco"),
    50: ("411514023", "017-CARGO STANDARD RATE  AJUSTE AMEX"),
    51: ("196095001839", "017- DEPOSITOS ELECTRONICOS AMERICAN EXPRESS"),
    52: ("519030011", "017- VR RED, PROCESO CANJE INTERNACIONAL"),
    53: ("196095001839", "DCC ORIGINAL SALE"),
    54: ("519095067", "017- VR. COBRO (DOC DEP )FOTOCO DEP. ELECTR."),
}


def lineas_visa(filas_plantilla: Sequence[Mapping[str, Any]], capturas: Sequence[Mapping[str, Any]],
                compensacion_visa: Any) -> list[dict]:
    """Lineas de la hoja VISA como las arma la pantalla de Plantilla Maestra:
    filas calculadas; si no, F5 de la liquidacion VISA (fila 5) y lo digitado
    en las filas 4-29 y 42-54."""
    lineas = {int(f["fila"]): dict(f) for f in filas_plantilla if f.get("fila") is not None}
    digitado: dict[int, dict[str, Any]] = {}
    for c in capturas:
        if c.get("lado") in ("D", "C"):
            digitado.setdefault(int(c["fila"]), {})[c["lado"]] = c.get("valor")
    for fila, (cuenta, concepto) in FILAS_DIGITABLES.items():
        if lineas.get(fila, {}).get("fuente"):
            continue
        if fila == 5 and compensacion_visa is not None:
            lineas[fila] = {"fila": fila, "cuenta": cuenta, "concepto": concepto, "debito": compensacion_visa,
                            "credito": None, "fuente": "VISA"}
        elif fila in digitado:
            lineas[fila] = {"fila": fila, "cuenta": cuenta, "concepto": concepto, "debito": digitado[fila].get("D"),
                            "credito": digitado[fila].get("C"), "fuente": "MANUAL"}
    return [lineas[k] for k in sorted(lineas)]


class SoportesRepository:
    def __init__(self, conn):
        self.conn = conn

    def datos(self, id_jornada: int) -> dict[str, Any] | None:
        with self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id_jornada, fecha_contable FROM con_jornada WHERE id_jornada=%s", (id_jornada,))
            jornada = cur.fetchone()
            if jornada is None:
                return None
            cur.execute(
                """SELECT a.id_archivo, a.nombre_archivo
                   FROM con_archivo_carga a JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
                   WHERE a.id_jornada = %s AND a.estado_procesamiento = 'Procesado' AND i.tipo_insumo = 'PMD'
                   ORDER BY a.id_archivo""", (id_jornada,))
            archivos_pmd = cur.fetchall()
        if len(archivos_pmd) > 1:
            raise ValueError("Fuente ambigua: PMD")
        pmd = archivos_pmd[0] if archivos_pmd else None
        filas_pmd: list[dict] = []
        if pmd:
            with self.conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT producto_servicio, nivel, " + ", ".join(CAMPOS_PMD)
                    + " FROM con_pmd_resultado WHERE id_archivo = %s ORDER BY numero_linea",
                    (pmd["id_archivo"],))
                filas_pmd = cur.fetchall()
        cierre = CierreCredibancoRepository(self.conn).ejecutar(id_jornada) or {}
        plantilla = cierre.get("plantilla_maestra") or {}
        visa = ConciliacionVisaRepository(self.conn).ejecutar(id_jornada) or {}
        f5 = ((visa.get("liquidacion") or {}).get("celdas") or {}).get("F5") or {}
        capturas = (PlantillaCapturaRepository(self.conn).listar(id_jornada) or {}).get("capturas", [])
        filas_plantilla = [f for b in plantilla.get("bloques", []) for f in b.get("filas", [])]
        return {
            "fecha_contable": jornada["fecha_contable"],
            "lineas_visa": lineas_visa(filas_plantilla, capturas, f5.get("valor")),
            "estado_plantilla": plantilla.get("estado"),
            "filas_pmd": filas_pmd,
            "nombre_pmd": pmd["nombre_archivo"] if pmd else None,
        }

    @staticmethod
    def generar(datos: dict[str, Any]) -> tuple[bytes, dict]:
        return generar_soportes(fecha_contable=datos["fecha_contable"], filas_plantilla=datos["lineas_visa"],
                                filas_pmd=datos["filas_pmd"], nombre_pmd=datos["nombre_pmd"])
