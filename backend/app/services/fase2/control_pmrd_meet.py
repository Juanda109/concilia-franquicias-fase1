"""Diagnostic only: no accounting allocation or HA changes."""
from decimal import Decimal
from app.services.fase2.batch_monetario_v8 import evaluar, money


def controlar(filas, reportes, fecha, detalles=()):
    salida=[]
    for tx, concepto in [('04','ORIGINAL PAGOS'),('02','ORIGINAL AVANCES')]:
        r=next((x for x in filas if x['tx']==tx),None)
        d=dict(tx=tx,concepto=concepto,estado='SIN_EVIDENCIA',diferencia=None,certificado=False)
        if len(reportes)!=1 or not r or not r['evidencias']:
            salida.append(d);continue
        e=reportes[0]; resultado=e.get('resultado') or {}
        if e['estado']!='PROCESADO' or resultado.get('fecha_canje')!=str(fecha):
            d['estado']='FECHA_O_ESTADO_NO_VALIDADO';salida.append(d);continue
        control=evaluar('MRLS7801',resultado,e['estado'])
        candidatos=[x for x in control['conceptos'] if ' '.join(x['concepto'].split())==concepto]
        d.update(id_evidencia=e['id_evidencia'],version_parser=e['version_parser'],
                 fecha_canje=resultado['fecha_canje'],candidatos=[{**x,**{k:str(x[k]) for k in ('total','descuento','intercambio')}} for x in candidatos],
                 estado='PENDIENTE_HOMOLOGACION' if candidatos else 'SIN_CONCEPTO_PMRD')
        if len(detalles)==1:
            det=detalles[0]; dr=det.get('resultado') or {}
            if det.get('estado')=='PROCESADO' and dr.get('fecha_canje')==str(fecha) and dr.get('reporte')=='MRLS7802':
                matches=[x for x in dr['detalles'] if x['tx']==tx and x['bin']=='454100']
                if len(matches)==1:
                    m=matches[0]; d['detalle_pmrd']=m; d['id_evidencia_detalle']=det['id_evidencia']
                    # Summary has no BIN: compare only the complete TX universe.
                    universe=[x for x in dr['detalles'] if x['tx']==tx]
                    if candidatos:
                        fields=('total','descuento','intercambio')
                        d['control_resumen_detalle']={k:str(sum((money(x[k]) for x in candidatos),Decimal(0))-sum((money(x[k]) for x in universe),Decimal(0))) for k in fields}
                        d['diferencia_cantidad']=sum(x['cantidad'] for x in candidatos)-sum(x['cantidad'] for x in universe)
                        d['estado_control_pmrd']='COINCIDE' if d['diferencia_cantidad']==0 and all(money(v)==0 for v in d['control_resumen_detalle'].values()) else 'DIFERENCIA'
        # Different groups and Carta cargo/favor/neto are not interchangeable.
        salida.append(d)
    return dict(controles=salida,subtotal_107_022=None,estado='CUADRE_NO_ACREDITADO',certificado=False)


def consultar(cur,id_jornada,fecha,filas):
    cur.execute("SELECT to_regclass('public.con_host_batch_evidencia') AS tabla")
    if not cur.fetchone()['tabla']:
        return controlar(filas,[],fecha)
    cur.execute("""SELECT e.reporte,e.id_evidencia,v.version_parser,v.estado,v.resultado
        FROM public.con_host_batch_evidencia e JOIN LATERAL
        (SELECT version_parser,estado,resultado FROM public.con_host_batch_parse_version
         WHERE id_evidencia=e.id_evidencia ORDER BY id_version DESC LIMIT 1) v ON true
        WHERE e.id_jornada=%s AND e.reporte IN ('MRLS7801','MRLS7802')""",(id_jornada,))
    rows=cur.fetchall()
    return controlar(filas,[x for x in rows if x['reporte']=='MRLS7801'],fecha,[x for x in rows if x['reporte']=='MRLS7802'])
