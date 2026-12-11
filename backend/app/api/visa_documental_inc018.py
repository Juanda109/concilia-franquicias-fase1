"""RECON_F2_018 - Evidencia documental Visa por jornada, solo lectura."""
import os

from fastapi import APIRouter, HTTPException
from psycopg import Error as PostgreSQLError
from psycopg.rows import dict_row, tuple_row

from app.repositories.database import connection
from app.repositories.trm_visa_inc017 import consultar_trm_cursor
from app.services.fase2.visa_host_inc020 import (
    _fecha_cursor, leer_vss_cursor, confirmar_trm, ConfiguracionVSS,
)
from app.services.fase2.integracion_vss_inc018 import integrar_vss
from app.services.fase2.trazabilidad_vss_fix08 import construir

router = APIRouter(prefix='/api/v1/jornadas', tags=['Visa documental integral'])


def recuperar_vss(id_jornada):
    """Igual control F1 que INC020, con TRM en la misma instantanea.
    No depende del catalogo Host ni del documento SS.
    """
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        fecha = _fecha_cursor(cur, id_jornada)
        control, texto = leer_vss_cursor(cur, id_jornada, fecha, os.environ.get('CONCILIA_ARCHIVOS_ROOT'))
        with conn.cursor(row_factory=tuple_row) as tcur:
            estado = consultar_trm_cursor(tcur, id_jornada)
        return control, fecha, texto, estado


@router.get('/{id_jornada}/visa/documental-integral')
def consultar_visa_documental(id_jornada: int):
    if type(id_jornada) is not int or id_jornada <= 0:
        raise HTTPException(422, 'Jornada invalida')
    try:
        control, fecha, texto, estado = recuperar_vss(id_jornada)
        trm = confirmar_trm(id_jornada, fecha, estado)
        resultado = integrar_vss(id_jornada=id_jornada, id_archivo=control['id_archivo'],
                                 fecha_contable=fecha, contenido=texto, trm_confirmada=trm)
        return {**resultado, 'control_persistencia': control,
                'cobertura_documental': construir(control, texto, resultado)}
    except ConfiguracionVSS as exc:
        raise HTTPException(503, 'Directorio autorizado no configurado') from exc
    except PermissionError as exc:
        raise HTTPException(403, 'Ruta fuera de almacenamiento') from exc
    except PostgreSQLError as exc:
        raise HTTPException(503, 'PostgreSQL no disponible') from exc
    except LookupError as exc:
        if isinstance(exc, KeyError):
            raise HTTPException(409, 'Estructura documental VSS inconsistente') from exc
        raise HTTPException(404, 'Jornada inexistente') from exc
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        raise HTTPException(409, 'Estructura documental VSS inconsistente') from exc


@router.get('/{id_jornada}/visa/conceptos')
def consultar_visa_conceptos(id_jornada: int):
    from psycopg import Error as PsycopgError
    from app.services.fase2.conceptos_visa import consultar_conceptos_visa
    if id_jornada <= 0:
        raise HTTPException(422, 'Jornada invalida')
    try:
        return consultar_conceptos_visa(id_jornada)
    except LookupError as exc:
        raise HTTPException(404, 'Jornada inexistente') from exc
    except PsycopgError as exc:
        raise HTTPException(503, 'Conceptos Visa no disponibles') from exc
