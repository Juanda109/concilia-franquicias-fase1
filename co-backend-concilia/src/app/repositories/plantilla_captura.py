"""Captura manual de la Plantilla Maestra (hoja VISA de Soportes Carga Masiva).

Para las filas sin fuente automatica (p. ej. la fila 4 "VR. COMPENSACION BBVA",
que Operaciones toma de la consulta 3270 HA26) la analista digita el debito
(lado D, columna F) y/o el credito (lado C, columna G). Cada cambio inserta una
version nueva en CON_PLANTILLA_CAPTURA_MANUAL; se usa la ultima por (fila, lado)
y VALOR NULL = celda borrada. Nunca se sobrescribe la anterior. El lado R guarda la
REFE (DDMMAA) de las filas 16-23 cuando el MPLC5434 no permite calcularla.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

# Se pueden digitar las filas sin logica de extraccion de "CUADRE CANJE ENVIADO"
# (filas 4-29 de la hoja) y de "CUADRE CANJE MANUAL" (filas 42-54); el resto de
# la plantilla es solo calculado.
FILA_MIN, FILA_MAX = 4, 29
FILAS_CANJE_MANUAL = range(42, 55)
FILAS_CAPTURABLES = frozenset(range(FILA_MIN, FILA_MAX + 1)) | frozenset(FILAS_CANJE_MANUAL)
FILAS_REFE = range(16, 24)  # devolucion de ventas: REFE = fecha original de la operacion
_RE_CLAVE = re.compile(r"^(\d{1,3})([DCR])$")


class CapturaPlantillaInvalida(ValueError):
    pass


def validar_captura_plantilla(valores: Mapping[str, Any]) -> dict[tuple[int, str], Decimal | None]:
    """Claves "<fila><D|C>" (p. ej. "4C"); valor texto numerico, None/"" borra."""
    if not isinstance(valores, Mapping) or not valores:
        raise CapturaPlantillaInvalida("CAPTURA_VACIA")
    salida: dict[tuple[int, str], Decimal | None] = {}
    for clave, valor in valores.items():
        m = _RE_CLAVE.match(str(clave).strip().upper())
        if not m or int(m.group(1)) not in FILAS_CAPTURABLES:
            raise CapturaPlantillaInvalida(f"CELDA_NO_CAPTURABLE:{clave}")
        llave = (int(m.group(1)), m.group(2))
        if llave[1] == "R" and llave[0] not in FILAS_REFE:
            raise CapturaPlantillaInvalida(f"CELDA_NO_CAPTURABLE:{clave}")
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            salida[llave] = None
            continue
        if llave[1] == "R":
            salida[llave] = _validar_refe(clave, valor)
            continue
        if isinstance(valor, (bool, float)):
            raise CapturaPlantillaInvalida(f"VALOR_INVALIDO:{clave}")  # float pierde precision
        try:
            numero = Decimal(str(valor).strip().replace(",", ""))
        except InvalidOperation:
            raise CapturaPlantillaInvalida(f"VALOR_INVALIDO:{clave}") from None
        if not numero.is_finite():
            raise CapturaPlantillaInvalida(f"VALOR_INVALIDO:{clave}")
        if numero.as_tuple().exponent < -4:
            raise CapturaPlantillaInvalida(f"DEMASIADOS_DECIMALES:{clave}")
        salida[llave] = numero
    return salida


def _validar_refe(clave: str, valor: Any) -> Decimal:
    texto = str(valor).strip()
    try:
        if not re.fullmatch(r"\d{5,6}", texto):
            raise ValueError
        datetime.strptime(texto.zfill(6), "%d%m%y")
    except ValueError:
        raise CapturaPlantillaInvalida(f"REFE_INVALIDA:{clave}") from None
    return Decimal(texto)


class PlantillaCapturaRepository:
    def __init__(self, conn):
        self.conn = conn

    def _jornada(self, id_jornada: int, *, bloquear: bool = False):
        sql = "SELECT ID_JORNADA FROM CON_JORNADA WHERE ID_JORNADA=%s"
        return self.conn.execute(sql + (" FOR UPDATE" if bloquear else ""), (id_jornada,)).fetchone()

    def listar(self, id_jornada: int) -> dict | None:
        """Ultima version por (fila, lado), solo las que tienen valor."""
        if self._jornada(id_jornada) is None:
            return None
        filas = self.conn.execute(
            """SELECT DISTINCT ON (FILA, LADO) FILA, LADO, VALOR, VERSION, USUARIO, OBSERVACION, FECHA_CREACION
               FROM CON_PLANTILLA_CAPTURA_MANUAL WHERE ID_JORNADA=%s
               ORDER BY FILA, LADO, VERSION DESC""",
            (id_jornada,),
        ).fetchall()
        capturas = [
            {"fila": f[0], "lado": f[1], "valor": str(f[2]), "version": f[3], "usuario": f[4],
             "observacion": f[5], "fecha": f[6].isoformat() if f[6] else None}
            for f in filas if f[2] is not None
        ]
        return {"id_jornada": id_jornada, "capturas": capturas}

    def guardar(self, id_jornada: int, valores: Mapping[str, Any], usuario: dict | None,
                observacion: str | None) -> bool:
        normalizados = validar_captura_plantilla(valores)
        # Bloquea la jornada: dos capturas simultaneas no calculan la misma version.
        if self._jornada(id_jornada, bloquear=True) is None:
            return False
        quien = (usuario or {}).get("email") or (usuario or {}).get("sub") or "desconocido"
        for (fila, lado), valor in normalizados.items():
            self.conn.execute(
                """INSERT INTO CON_PLANTILLA_CAPTURA_MANUAL (ID_JORNADA, FILA, LADO, VALOR, VERSION, USUARIO, OBSERVACION)
                   SELECT %s, %s, %s, %s, COALESCE(MAX(VERSION), 0) + 1, %s, %s
                   FROM CON_PLANTILLA_CAPTURA_MANUAL WHERE ID_JORNADA=%s AND FILA=%s AND LADO=%s""",
                (id_jornada, fila, lado, valor, quien, observacion, id_jornada, fila, lado),
            )
        return True
