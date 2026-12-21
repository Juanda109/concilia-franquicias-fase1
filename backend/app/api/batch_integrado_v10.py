"""QA read-only integration; no accounting approval implied."""
from fastapi import APIRouter, HTTPException, Request
from app.services.fase2.batch_monetario_v8 import evaluar
from app.services.fase2.g65_credibanco_inc021 import resolver_g65
import os, ipaddress
from decimal import Decimal

router = APIRouter(prefix='/api/v1/jornadas', tags=['Batch integrado QA'])
REPORTES = ('MRLS7801','MPLS5434','MPLS5435')

def construir(rows, host, fecha=None):
    controles = []
    for reporte in REPORTES:
        matches = [r for r in rows if r[1] == reporte]
        if len(matches) != 1:
            controles.append(dict(reporte=reporte, estado='AUSENTE' if not matches else 'AMBIGUO'))
            continue
        i,r,v,s,d = matches[0]
        controles.append(dict(id_evidencia=i,version=v,**evaluar(r,d,s)))
    from app.services.fase2.pmrd_meet_08 import contrastar
    controles.append(contrastar(rows, fecha))
    candidatos = []
    for i,r,v,s,d in rows:
        if r != 'MPLS5434' or s != 'PROCESADO' or not d or sum(x[1]==r for x in rows)!=1:
            continue
        for x in d['detalles']:
            if x['codigo_incidencia'] not in ('05','06','25'): continue
            importe = Decimal(x['importe']) * (1 if x['codigo_incidencia']=='05' else -1)
            fuentes = [f for f,m in host.get('196095001830',{}).items() if m.get('estado')=='CON_MOVIMIENTOS' and m.get('neto') is not None and Decimal(m['neto'])==importe]
            if fuentes:
                candidatos.append(dict(cuenta='196095001830',id_evidencia=i,version=v,linea_origen=x.get('linea_origen'),codigo=x['codigo_incidencia'],importe=str(importe),fuentes=fuentes,estado='COINCIDENCIA_MONETARIA_NO_HOMOLOGADA'))
    return dict(certificado=False,G65=resolver_g65(rows),controles=controles,cuentas=[dict(cuenta=c,host=m,diferencia_original=None,diferencia_explicada=None,diferencia_residual=None,candidatos=[x for x in candidatos if x['cuenta']==c]) for c,m in host.items()])

@router.get('/{id_jornada}/batch-integrado-v10')
def consultar(id_jornada:int, request:Request):
    from app.repositories.database import connection
    from app.services.fase2.monetario_cuentas_host import calcular_monetario_host
    from app.services.catalogo_cuentas_host import cargar_cuentas_host
    if os.getenv('DB_NAME')!='concilia_test' or not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
        raise HTTPException(403,'Solo QA local')
    if id_jornada<=0: raise HTTPException(422,'Jornada invalida')
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT current_database()')
            if cur.fetchone()[0]!='concilia_test': raise HTTPException(403,'Base no autorizada')
            cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s',(id_jornada,))
            j=cur.fetchone()
            if not j: raise HTTPException(404,'Jornada inexistente')
            cur.execute('''SELECT e.id_evidencia,e.reporte,v.version_parser,v.estado,v.resultado FROM public.con_host_batch_evidencia e JOIN public.con_host_batch_asociacion a ON a.id_evidencia=e.id_evidencia JOIN LATERAL (SELECT version_parser,estado,resultado FROM public.con_host_batch_parse_version WHERE id_evidencia=e.id_evidencia ORDER BY id_version DESC LIMIT 1) v ON true WHERE a.id_jornada=%s AND e.id_jornada=%s ORDER BY e.reporte''',(id_jornada,id_jornada))
            rows=cur.fetchall()
    try:
        result=construir(rows,calcular_monetario_host(id_jornada,cargar_cuentas_host()), fecha=j[0])
    except (ValueError,KeyError,ArithmeticError) as exc:
        raise HTTPException(409,'Evidencia inconsistente') from exc
    from app.services.fase2.diagnostico_parametrizado_host import consultar as consultar_host_046
    result["parametrizacion_host_046"] = consultar_host_046(id_jornada)
    return dict(id_jornada=id_jornada,fecha_contable=str(j[0]),**result)
