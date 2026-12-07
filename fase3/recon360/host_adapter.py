from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from psycopg.rows import dict_row

from app.repositories.database import connection
from .read_adapter import LecturaNoAutorizada


HOST_TYPES = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class HostNormalizedRecord:
    journey_id: int
    file_id: int
    file_version: int
    source_type: str
    source_line: int
    host_result_id: int
    accounting_date: date
    account: str
    center: str | None
    reference: str | None
    concept: str | None
    debit: Decimal | None
    credit: Decimal | None
    balance: Decimal | None
    normalized_value: Decimal
    correlation_id: str
    eligible_for_matching: bool = False


class ConciliaHostReadAdapter:

    def read_host_normalized(
        self,
        journey_id: int,
        source_type: str,
        file_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[HostNormalizedRecord]:

        if source_type not in HOST_TYPES:
            raise ValueError("Fuente Host no permitida")

        for name, value in (
            ("journey_id", journey_id),
            ("file_id", file_id),
        ):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} invalido")

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Limite invalido")

        if type(offset) is not int or offset < 0:
            raise ValueError("Offset invalido")

        query = """
            SELECT
                h.id_host_resultado,
                h.id_archivo,
                h.fecha_contable,
                h.tx_host,
                h.cuenta,
                h.centro,
                h.referencia,
                h.concepto,
                h.valor_debe,
                h.valor_haber,
                h.valor_saldo,
                h.valor_normalizado,
                h.linea_origen,
                h.correlation_id,
                v.numero_version
            FROM public.con_host_resultado h
            JOIN public.con_archivo_carga a
              ON a.id_archivo = h.id_archivo
            JOIN public.con_insumo_esperado i
              ON i.id_archivo = a.id_archivo
            JOIN public.con_jornada j
              ON j.id_jornada = i.id_jornada
            JOIN public.con_insumo_archivo_version v
              ON v.id_insumo_esperado = i.id_insumo_esperado
             AND v.id_archivo = h.id_archivo
            JOIN public.con_catalogo_insumo c
              ON c.tipo_insumo = i.tipo_insumo
             AND c.version_catalogo = j.version_catalogo
             AND c.fuente = i.fuente
            WHERE j.id_jornada = %s
              AND i.tipo_insumo = %s
              AND h.id_archivo = %s
              AND h.tx_host = %s
              AND a.tipo_archivo = i.tipo_insumo
              AND a.fecha_contable = j.fecha_contable
              AND h.fecha_contable = j.fecha_contable
              AND v.estado_version = 'VIGENTE'
              AND c.activo = TRUE
            ORDER BY h.linea_origen
            LIMIT %s OFFSET %s
        """

        params = (
            journey_id,
            source_type,
            file_id,
            source_type,
            limit,
            offset,
        )

        with connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "BEGIN TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ READ ONLY"
                )

                # Comprobar autorizacion aun si no existen
                # registros de detalle.
                cur.execute("""
                    SELECT v.numero_version
                    FROM public.con_jornada j
                    JOIN public.con_insumo_esperado i
                      ON i.id_jornada = j.id_jornada
                    JOIN public.con_archivo_carga a
                      ON a.id_archivo = i.id_archivo
                    JOIN public.con_insumo_archivo_version v
                      ON v.id_insumo_esperado = i.id_insumo_esperado
                     AND v.id_archivo = a.id_archivo
                    JOIN public.con_catalogo_insumo c
                      ON c.tipo_insumo = i.tipo_insumo
                     AND c.version_catalogo = j.version_catalogo
                     AND c.fuente = i.fuente
                    WHERE j.id_jornada = %s
                      AND i.tipo_insumo = %s
                      AND i.id_archivo = %s
                      AND a.tipo_archivo = i.tipo_insumo
                      AND a.fecha_contable = j.fecha_contable
                      AND v.estado_version = 'VIGENTE'
                      AND c.activo = TRUE
                """, (journey_id, source_type, file_id))

                autorizado = cur.fetchone()

                if autorizado is None:
                    raise LecturaNoAutorizada(
                        "Host no autorizado para jornada o version"
                    )

                cur.execute(query, params)
                rows = cur.fetchall()

        result = []

        for row in rows:
            if row["numero_version"] != autorizado["numero_version"]:
                raise ValueError("Version Host inconsistente")

            result.append(
                HostNormalizedRecord(
                    journey_id=journey_id,
                    file_id=file_id,
                    file_version=row["numero_version"],
                    source_type=source_type,
                    source_line=row["linea_origen"],
                    host_result_id=row["id_host_resultado"],
                    accounting_date=row["fecha_contable"],
                    account=row["cuenta"],
                    center=row["centro"],
                    reference=row["referencia"],
                    concept=row["concepto"],
                    debit=row["valor_debe"],
                    credit=row["valor_haber"],
                    balance=row["valor_saldo"],
                    normalized_value=row["valor_normalizado"],
                    correlation_id=row["correlation_id"],
                )
            )

        return result
