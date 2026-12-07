from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response
from psycopg import Error as PostgreSQLError
from app.api.batch_integrado_v10 import consultar as batch
from app.api.reporte_maestro_diagnostico import reporte_maestro_diagnostico
from app.services.fase2.conciliacion_v11 import construir
import io, json
from openpyxl import Workbook
from openpyxl.styles import Font

router=APIRouter(prefix='/api/v1/jornadas',tags=['Conciliacion diagnostica V11'])
@router.get('/{id_jornada}/conciliacion-v11')
def consultar(id_jornada:int,request:Request):
    b=batch(id_jornada,request)
    try:
        from app.services.fase2.evidencia_v12 import integrar
        from app.services.fase2.reporte_credibanco_productivo import consultar as cred
        from app.services.fase2.reporte_pmd_inc59 import consultar as red
        from app.services.fase2.partidas_maestra_fix05 import construir as proyectar
        from app.services.fase2.redeban_maestra_inc68 import obtener as obtener_cruce
        from app.services.fase2.visa_maestra_inc020 import obtener as obtener_visa
        base=construir(b,reporte_maestro_diagnostico(id_jornada))
        cred_resultado=cred(id_jornada)
        red_resultado=red(id_jornada)
        cruce=obtener_cruce(red_resultado,id_jornada,base['fecha_contable'])
        visa=obtener_visa(id_jornada,base['fecha_contable'])
        resultado=integrar(base,cred_resultado,red_resultado,cruce_redeban=cruce,diagnostico_visa=visa)
        resultado["plantilla_fix05"]=proyectar(resultado)
        return resultado
    except PermissionError as exc: raise HTTPException(403,'Ruta fuera de almacenamiento autorizado') from exc
    except PostgreSQLError as exc: raise HTTPException(503,'PostgreSQL no disponible') from exc
    except (ValueError,KeyError,ArithmeticError) as exc: raise HTTPException(409,'Contratos monetarios inconsistentes') from exc

@router.get('/{id_jornada}/conciliacion-v11.xlsx')
def exportar(id_jornada:int,request:Request):
    data=consultar(id_jornada,request)
    w=Workbook(); s=w.active; s.title='Cuentas'
    campos=['cuenta','franquicia','descripcion','valor_franquicia','fuente_host','diferencia_original','diferencia_explicada','diferencia_residual','estado']
    s.append(['Jornada',id_jornada,'Fecha',data['fecha_contable'],'NO CERTIFICADO'])
    s.append(campos)
    for c in data['cuentas']:
        s.append([c.get(k) for k in campos])
    s.freeze_panes='D3'; s.auto_filter.ref=f'A2:I{s.max_row}'
    for cell in s[2]: cell.font=Font(bold=True)
    for title,rows in [('Batch',data['controles']),('Candidatos',[x for c in data['cuentas'] for x in c['candidatos']]),('Reglas',[x for c in data['cuentas'] for x in c['reglas']])]:
        t=w.create_sheet(title); t.append(['Evidencia JSON no certificada'])
        for r in rows: t.append([json.dumps(r,default=str,ensure_ascii=False)])
    t=w.create_sheet('Origen V12'); t.append(['Cuenta','Fuente','Evidencia no homologada'])
    for c in data['cuentas']:
        for e in c['evidencia_origen_v12']:
            # One field per row avoids Excel cell length truncation for large evidence lists.
            for k,v in e['detalle'].items():
                texto=json.dumps({k:v},default=str,ensure_ascii=False)
                for pos in range(0,len(texto),30000): t.append([c['cuenta'],e['fuente'],texto[pos:pos+30000]])
    t=w.create_sheet('PMD y pendientes'); t.append(['Evidencia JSON no homologada'])
    texto=json.dumps(data['evidencia_v12'],default=str,ensure_ascii=False)
    for pos in range(0,len(texto),30000): t.append([texto[pos:pos+30000]])
    out=io.BytesIO(); w.save(out)
    return Response(out.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="Conciliacion_V11_{id_jornada}.xlsx"','Cache-Control':'no-store'})

@router.get('/{id_jornada}/plantilla-maestra.xlsx')
def exportar_plantilla_maestra(id_jornada:int,request:Request):
    from app.services.fase2.exportacion_maestra_v13 import generar
    data=consultar(id_jornada,request)
    try:
        contenido=generar(data)
    except (ValueError,KeyError,ArithmeticError) as exc:
        raise HTTPException(409, "Plantilla Maestra: evidencia incompatible") from exc
    fecha=str(data["fecha_contable"]).replace("-", "")
    return Response(contenido,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="PLANTILLA_MAESTRA_CONCILIACION_{fecha}.xlsx"','Cache-Control':'no-store'})
