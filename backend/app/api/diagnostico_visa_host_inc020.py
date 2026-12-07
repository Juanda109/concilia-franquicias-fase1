"""INC020: diagnostico VISA-Host de solo lectura."""
from fastapi import APIRouter, HTTPException
from psycopg import Error as PostgreSQLError

from app.services.fase2.visa_host_inc020 import (
    FUENTES, CUENTAS_INC020 as CUENTAS_VISA, ConfiguracionVSS,
    consultar_contexto, consultar_host_detalle, construir_diagnostico,
)

router = APIRouter(prefix='/api/v1/jornadas', tags=['VISA Host INC020'])


def consultar_host(id_jornada):
    """Adaptador del contrato anterior; completa significa cobertura fisica."""
    h = consultar_host_detalle(id_jornada)
    return h['host'], h['cobertura'], h['cobertura_host_completa']


@router.get('/{id_jornada}/visa/diagnostico-host')
def diagnostico_visa_host(id_jornada: int):
    if id_jornada <= 0:
        raise HTTPException(422, 'Jornada invalida')
    try:
        return construir_diagnostico(consultar_contexto(id_jornada))
    except ConfiguracionVSS as exc:
        raise HTTPException(503, 'Almacenamiento VSS no configurado') from exc
    except PermissionError as exc:
        raise HTTPException(403, 'Ruta fuera de almacenamiento') from exc
    except PostgreSQLError as exc:
        raise HTTPException(503, 'PostgreSQL no disponible') from exc
    except LookupError as exc:
        # KeyError es LookupError; no confundir contrato invalido con ausencia.
        if isinstance(exc, KeyError):
            raise HTTPException(409, 'Diagnostico VISA no disponible') from exc
        raise HTTPException(404, 'Jornada inexistente') from exc
    except (ValueError, TypeError, ArithmeticError, OSError) as exc:
        raise HTTPException(409, 'Diagnostico VISA no disponible') from exc
