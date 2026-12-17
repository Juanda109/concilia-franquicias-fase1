"""Tokens que gasta el Agente IA (CON_AGENTE_CONSUMO). Sin texto de las conversaciones."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.repositories.database import connection

logger = logging.getLogger(__name__)

_DESDE = "(date_trunc('day', now() AT TIME ZONE 'America/Bogota') - make_interval(days => %s)) AT TIME ZONE 'America/Bogota'"
_SUMAS = ("COUNT(*)::bigint, COALESCE(SUM(TOKENS_ENTRADA),0)::bigint, COALESCE(SUM(TOKENS_CACHE),0)::bigint, "
          "COALESCE(SUM(TOKENS_SALIDA),0)::bigint")


@dataclass
class Consumo:
    """Acumula una respuesta completa: cada consulta a la base es otra llamada al modelo."""
    entrada: int = 0  # incluye cache
    cache: int = 0
    salida: int = 0
    herramientas: list[str] = field(default_factory=list)

    def sumar(self, entrada: int, cache: int, salida: int) -> None:
        self.entrada += entrada
        self.cache += min(cache, entrada)
        self.salida += salida


def registrar(consumo: Consumo, usuario: str, proveedor: str, modelo: str) -> None:
    """Nunca falla: perder un registro no debe dañar la respuesta del chat."""
    logger.info("Agente IA: usuario=%s herramientas=%s tokens_entrada=%d tokens_salida=%d", usuario,
                ",".join(consumo.herramientas) or "-", consumo.entrada, consumo.salida)
    if not consumo.entrada + consumo.salida:
        return
    try:
        with connection() as c:
            c.execute(
                """INSERT INTO CON_AGENTE_CONSUMO
                   (USUARIO, PROVEEDOR, MODELO, TOKENS_ENTRADA, TOKENS_CACHE, TOKENS_SALIDA, CONSULTAS)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (usuario[:200], proveedor, modelo[:200], consumo.entrada, consumo.cache, consumo.salida,
                 len(consumo.herramientas)))
    except Exception as exc:
        logger.warning("Agente IA: no se guardo el consumo (%s)", type(exc).__name__)


def _totales(f) -> dict:
    return {"respuestas": f[0], "entrada": f[1], "cache": f[2], "salida": f[3], "total": f[1] + f[3]}


def resumen(c, dias: int) -> dict:
    """Ultimos `dias` dias calendario de Bogota, hoy incluido. Los dias sin uso van en cero."""
    p = (dias - 1,)
    total = c.execute(f"SELECT {_SUMAS} FROM CON_AGENTE_CONSUMO WHERE FECHA >= {_DESDE}", p).fetchone()
    por_dia = c.execute(
        f"""WITH u AS (SELECT (FECHA AT TIME ZONE 'America/Bogota')::date AS DIA, * FROM CON_AGENTE_CONSUMO
                       WHERE FECHA >= {_DESDE}),
                 h AS (SELECT (now() AT TIME ZONE 'America/Bogota')::date AS HOY)
            SELECT COUNT(u.ID_CONSUMO)::bigint, COALESCE(SUM(TOKENS_ENTRADA),0)::bigint,
                   COALESCE(SUM(TOKENS_CACHE),0)::bigint, COALESCE(SUM(TOKENS_SALIDA),0)::bigint, h.HOY - n AS D
            FROM h CROSS JOIN generate_series(0, %s) n LEFT JOIN u ON u.DIA = h.HOY - n
            GROUP BY D ORDER BY D""", p + p).fetchall()
    por_modelo = c.execute(
        f"""SELECT {_SUMAS}, MODELO FROM CON_AGENTE_CONSUMO WHERE FECHA >= {_DESDE}
            GROUP BY MODELO ORDER BY SUM(TOKENS_ENTRADA + TOKENS_SALIDA) DESC""", p).fetchall()
    return {"total": _totales(total),
            "porDia": [{"fecha": f[4].isoformat(), **_totales(f)} for f in por_dia],
            "porModelo": [{"modelo": f[4], **_totales(f)} for f in por_modelo]}
