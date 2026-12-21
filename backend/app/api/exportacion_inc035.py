"""Router optativo; registrar en app.main solo tras revisar la integracion."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from psycopg import Error as DatabaseError
from app.services.fase2.exportacion_plantillas_inc035 import build
router=APIRouter(prefix='/api/v1/jornadas',tags=['Exportacion INC035'])
@router.get('/{id_jornada}/exportar-conciliacion.xlsx')
def exportar(id_jornada:int):
    try:
        contenido=build(id_jornada)
    except ValueError as exc:
        raise HTTPException(409,str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404,str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(503,'Datos no disponibles') from exc
    return Response(content=contenido,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="Conciliacion_jornada_{id_jornada}.xlsx"','Cache-Control':'no-store'})
