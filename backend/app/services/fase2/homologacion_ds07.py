"""Read-only QA evidence bridge; never changes accounting operands."""
from decimal import Decimal, InvalidOperation

def exact(v):
    if v is None or isinstance(v,(bool,float)): return None
    try:
        d=Decimal(v)
        return d if d.is_finite() else None
    except (InvalidOperation,TypeError,ValueError): return None

def integrar(resultado, parametros):
    g=resultado['plantilla_fix05']['dependencias_inc021']
    if str(g['id_jornada'])!=str(resultado['id_jornada']) or str(g['fecha_contable'])!=str(resultado['fecha_contable']):
        raise ValueError('Grafo de otra jornada')
    cuentas={str(c['cuenta']):c for c in resultado['cuentas']}
    filas=[]
    for n in g['nodos']:
        if n['celda'] not in ('F57','G58'): continue
        for e in n.get('candidatos',[]):
            if e.get('celda')!=n['celda'] or str(e.get('cuenta'))!='299095302' or not e.get('archivos') or e.get('cobertura_archivos') is not True: continue
            v=exact(e.get('valor_base'))
            if v is None: continue
            filas.append(dict(celda=n['celda'],importe_origen=str(v),archivos=e['archivos'],dependencias=n.get('dependencias',[]),importe_evidencia=n.get('valor_evidencia'),estado='EVIDENCIA_ORIGEN_NO_HOMOLOGADA',certificado=False))
    cobertura=[]
    for p in parametros:
        cuenta=str(p['cuenta']); tx=p['tx_host']; h=cuentas.get(cuenta,{}).get('host',{}).get(tx)
        cobertura.append(dict(cuenta=cuenta,tx_host=tx,tipo_consulta=p['tipo_consulta'],vigencia='HISTORICA_QA_NO_OFICIAL',host=h,certificado=False))
    resultado['homologacion_ds07_qa']=dict(certificado=False,reglas_aprobadas=0,operandos=filas,cobertura=cobertura,modo='HISTORICO_QA',imputado=False)
    return resultado

def consultar_qa(resultado):
    from app.repositories.database import connection
    from psycopg.rows import dict_row
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SELECT cuenta,tx_host,tipo_consulta,fec_desde,fec_hasta,centro FROM public.con_parametro_host_cuenta WHERE activo ORDER BY cuenta,tx_host,centro')
            parametros=cur.fetchall()
    return integrar(resultado,parametros)
