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
        import os
        red_resultado=(red(id_jornada, local_integrado=True)
                       if os.getenv("APP_ENV") == "local" else red(id_jornada))
        cruce=obtener_cruce(red_resultado,id_jornada,base['fecha_contable'])
        visa=obtener_visa(id_jornada,base['fecha_contable'])
        resultado=integrar(base,cred_resultado,red_resultado,cruce_redeban=cruce,diagnostico_visa=visa)
        resultado["plantilla_fix05"]=proyectar(resultado)
        from app.services.fase2.cierre_meet_09_11 import calcular as calcular_cierre
        resultado["cierre_monetario_qa"]=calcular_cierre(resultado["plantilla_fix05"]["dependencias_inc021"])
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds07_qa") == "1":
            from app.services.fase2.homologacion_ds07 import consultar_qa
            consultar_qa(resultado)
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds09_qa") == "1":
            from app.services.fase2.resolucion_ds09 import resolver
            grafo, nuevos = resolver(resultado["plantilla_fix05"]["dependencias_inc021"])
            cierre = calcular_cierre(grafo)
            resultado["resolucion_ds09_qa"] = {"nuevos": nuevos, "cierre": cierre, "certificado": False}
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds10_qa") == "1":
            from app.services.fase2.integracion_ds10 import integrar as integrar_ds10
            if "homologacion_ds07_qa" not in resultado:
                raise ValueError("DS10 requiere ds07_qa=1")
            resultado["integracion_ds10_qa"] = integrar_ds10(resultado, calcular_cierre)
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds13c_qa") == "1":
            from app.services.fase2.homologacion_ds13c import consultar as consultar_ds13c
            resultado["homologacion_ds13c_qa"] = consultar_ds13c(resultado)
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds13d_qa") == "1":
            from app.services.fase2.homologacion_ds13d import consultar as consultar_ds13d
            resultado["homologacion_ds13d_qa"] = consultar_ds13d(resultado)
        if os.getenv("APP_ENV") == "local" and request.query_params.get("ds14_qa") == "1":
            from app.services.fase2.contraste_ds14 import construir as contraste_ds14
            resultado["contraste_ds14_qa"] = contraste_ds14(resultado)
        if os.getenv("APP_ENV") == "local" and request.query_params.get("cierre_integral_qa") == "1":
            from app.api.reglas_observ_qa import guard, reglas
            from app.services.fase2.cierre_integral_qa import construir as integral
            guard(request)
            if "homologacion_ds13c_qa" not in resultado:
                from app.services.fase2.homologacion_ds13c import consultar as origen
                resultado["homologacion_ds13c_qa"]=origen(resultado)
            resultado["cierre_integral_qa"]=integral(resultado,reglas())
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
        from app.repositories.manuales_meet_07 import historial
        import os
        if os.getenv("CONCILIA_MANUALES_LOCAL")=="1":
            from app.api.reporte_maestro_diagnostico import _meet07_actor
            _meet07_actor(request)
            data["manuales_meet_07"]=historial(id_jornada)
        contenido=generar(data)
    except (ValueError,KeyError,ArithmeticError) as exc:
        raise HTTPException(409, "Plantilla Maestra: evidencia incompatible") from exc
    fecha=str(data["fecha_contable"]).replace("-", "")
    return Response(contenido,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="PLANTILLA_MAESTRA_CONCILIACION_{fecha}.xlsx"','Cache-Control':'no-store'})

# AUT070_R2
@router.get('/{id_jornada}/soportes-carga-masiva.xlsx')
def descargar_soportes_aut070(id_jornada:int,request:Request):
    from fastapi.responses import Response
    from app.services.fase2.soportes_aut070 import generar
    data=consultar(id_jornada,request)
    contenido,nombre=generar(data)
    return Response(content=contenido,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition': 'attachment; filename="'+nombre+'"','Cache-Control':'no-store'})
