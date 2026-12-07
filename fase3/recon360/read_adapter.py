from dataclasses import dataclass
from typing import Any

from psycopg import sql
from psycopg.rows import dict_row

from app.repositories.database import connection


TABLAS_PERMITIDAS = {
    "CAET": ("con_canje_detalle", "CAET"),
    "CANT": ("con_canje_detalle", "CANT"),
    "HA22": ("con_ha22_detalle", None),
    "HA26": ("con_ha26_detalle", None),
    "HA32": ("con_ha32_detalle", None),
    "DEPO": ("con_depo_detalle", None),
    "CARTA_COMPENSACION": ("con_carta_compensacion_detalle", None),
    "PMD": ("con_pmd_detalle", None),
    "VSS": ("con_vss_detalle", None),
    "VISA_SS_INTERNATIONAL": (
        "con_visa_ss_international_detalle", None
    ),
}

# MEP historico excluido del procesamiento operativo.
# CAIT no forma parte del catalogo autorizado.


class LecturaNoAutorizada(PermissionError):
    pass


@dataclass(frozen=True)
class SourceRecord:
    source_type: str
    file_id: int
    source_line: int
    fields: dict[str, Any]
    journey_id: int | None = None
    version: int | None = None


class ConciliaReadAdapter:

    def read_file(self, *args, **kwargs):
        raise LecturaNoAutorizada(
            "Utilizar read_authorized con jornada y version"
        )

    def read_authorized(
        self,
        journey_id: int,
        source_type: str,
        file_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[SourceRecord]:

        if source_type not in TABLAS_PERMITIDAS:
            raise ValueError("Fuente no permitida")

        for nombre, valor in (
            ("journey_id", journey_id),
            ("file_id", file_id),
        ):
            if type(valor) is not int or valor <= 0:
                raise ValueError(f"{nombre} invalido")

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Limite invalido")

        if type(offset) is not int or offset < 0:
            raise ValueError("Offset invalido")

        tabla, subtipo = TABLAS_PERMITIDAS[source_type]

        autorizacion = """
            SELECT
                v.numero_version,
                j.fecha_contable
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
              AND a.id_archivo = %s
              AND a.tipo_archivo = i.tipo_insumo
              AND a.fecha_contable = j.fecha_contable
              AND v.estado_version = 'VIGENTE'
              AND c.activo = TRUE
            LIMIT 1
        """

        consulta = sql.SQL(
            "SELECT * FROM public.{} "
            "WHERE id_archivo = %s"
        ).format(sql.Identifier(tabla))

        parametros = [file_id]

        if subtipo is not None:
            consulta += sql.SQL(" AND tipo_archivo = %s")
            parametros.append(subtipo)

        consulta += sql.SQL(
            " ORDER BY linea_origen LIMIT %s OFFSET %s"
        )
        parametros.extend([limit, offset])

        with connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:

                cur.execute(
                    "BEGIN TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ READ ONLY"
                )

                cur.execute(
                    autorizacion,
                    (
                        journey_id,
                        source_type,
                        file_id,
                        file_id,
                    ),
                )

                autorizado = cur.fetchone()

                if autorizado is None:
                    raise LecturaNoAutorizada(
                        "Archivo, jornada, catalogo o version "
                        "no autorizados"
                    )

                version = autorizado["numero_version"]

                cur.execute(consulta, parametros)
                filas = cur.fetchall()

        return [
            SourceRecord(
                source_type=source_type,
                file_id=file_id,
                source_line=fila["linea_origen"],
                fields=dict(fila),
                journey_id=journey_id,
                version=version,
            )
            for fila in filas
        ]
