from datetime import date
from psycopg.types.json import Jsonb
import os,re,secrets
from fastapi import APIRouter,Request,HTTPException
from app.api.parametria_ds12b import guard
router=APIRouter()
FIELDS=('cuenta','tx_host','centro','tipo_consulta','campo_monetario','dias_habiles_desde','dias_habiles_hasta','requiere_referencia')
TOKEN=secrets.token_urlsafe(32)
def validate(d):
    if not re.fullmatch(r'[0-9]{1,20}',str(d.get('cuenta',''))) or not re.fullmatch(r'[0-9]{4}',str(d.get('centro',''))): raise ValueError('Cuenta o centro invalido')
    if d.get('tx_host') not in ('HA22','HA26','HA32') or d.get('tipo_consulta') not in ('MOVIMIENTOS','REFERENCIA','SALDO'): raise ValueError('TX o consulta invalida')
    if d.get('campo_monetario') not in (None,'NETO','SALDO_INICIAL'): raise ValueError('Campo monetario invalido')
    a,b=(d.get(k) for k in FIELDS[5:7])
    if any(v is not None and (type(v) is not int or not 0<=v<=32767) for v in (a,b)) or (a is not None and b is not None and a<b): raise ValueError('Rango de dias invalido')
    if d.get('requiere_referencia') is not None and type(d['requiere_referencia']) is not bool: raise ValueError('Referencia invalida')
    return tuple(d.get(k) for k in FIELDS)
def select_group(group,today):
    current=[r for r in group if r['activo'] and r['fec_desde']<=today and (not r['fec_hasta'] or today<r['fec_hasta'])]
    if len(current)>1: raise ValueError('Vigencias superpuestas')
    future=[r for r in group if r['activo'] and r['fec_desde']>today]
    selected=(current or future or group)
    return (current[0] if current else None),future,max(selected,key=lambda r:r['version_parametro']) if selected else None

def db(cur):
    cur.execute('SELECT current_database()')
    if cur.fetchone()[0]!='concilia_test': raise HTTPException(403,'Base no autorizada')
@router.get('/api/v1/parametria-ds12c')
def read(request:Request):
    guard(request)
    from app.repositories.database import connection
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');db(cur)
        cur.execute('SELECT CURRENT_DATE'); today=cur.fetchone()[0]
        cur.execute('SELECT id_parametro,'+','.join(FIELDS)+',fec_desde,fec_hasta,activo,version_parametro FROM public.con_parametro_host_cuenta ORDER BY cuenta,tx_host,version_parametro')
        names=[c.name for c in cur.description];rows=[dict(zip(names,r)) for r in cur.fetchall()]
        cur.execute('SELECT id_regla,id_parametro,franquicia,tipo_archivo,concepto,moneda,signo,aprobada FROM public.con_regla_cruce_host ORDER BY id_regla');names=[c.name for c in cur.description];rules=[dict(zip(names,r)) for r in cur.fetchall()]
    return {'hoy':today,'cuentas':rows,'reglas':rules,'token':TOKEN,'escritura':os.getenv('CONCILIA_PARAMETRIA_QA_WRITE')=='1'}
@router.post('/api/v1/parametria-ds12c')
def write(request:Request,d:dict):
    guard(request)
    if os.getenv('CONCILIA_PARAMETRIA_QA_WRITE')!='1' or request.headers.get('origin')!='http://127.0.0.1:8001' or not secrets.compare_digest(request.headers.get('x-parametria-token',''),TOKEN): raise HTTPException(403,'Escritura QA no autorizada')
    from app.repositories.database import connection
    from psycopg import Error
    try:
        op=d.get('op')
        if op not in ('add','edit','remove','reactivate'): raise ValueError('Operacion invalida')
        vals=validate(d) if op in ('add','edit') else None
        with connection() as conn, conn.cursor() as cur:
            db(cur);cur.execute('SELECT pg_advisory_xact_lock(460021)')
            cur.execute('SELECT CURRENT_DATE'); today=cur.fetchone()[0]
            old=None; ident=None
            if op!='add':
                cur.execute('SELECT to_jsonb(p) FROM public.con_parametro_host_cuenta p WHERE id_parametro=%s FOR UPDATE',(d['id_parametro'],)); result=cur.fetchone();old=result[0] if result else None
                if not old or old['version_parametro']!=d.get('version_parametro'): raise ValueError('Version obsoleta; actualice el listado')
                if vals is None: vals=tuple(old[k] for k in FIELDS)
                if vals[:3]!=tuple(old[k] for k in FIELDS[:3]): raise ValueError('La identidad no se modifica; cree otra relacion')
            cur.execute('SELECT to_jsonb(p) FROM public.con_parametro_host_cuenta p WHERE cuenta=%s AND tx_host=%s AND centro=%s ORDER BY version_parametro FOR UPDATE',vals[:3]); group=[r[0] for r in cur.fetchall()]
            current,future,selected=select_group(group,today.isoformat())
            version=max((r['version_parametro'] for r in group),default=0)+1
            if op=='add':
                if group: raise ValueError('Relacion existente; utilice modificar o reactivar')
            else:
                if not selected or selected['id_parametro']!=old['id_parametro'] or d.get('group_version')!=version-1: raise ValueError('Configuracion obsoleta; actualice el listado')
                if (op=='reactivate')==bool(selected['activo']): raise ValueError('Estado incompatible')
                if future and d.get('cancelar_programadas') is not True: raise ValueError('Confirme la cancelacion de cambios programados')
                for r in [*future,*([current] if current else []),old]:
                    cur.execute('SELECT count(*) FROM public.con_regla_cruce_host WHERE id_parametro=%s',(r['id_parametro'],))
                    if cur.fetchone()[0]: raise ValueError('Relacion con reglas: requiere revision funcional')
                for r in future:
                    cur.execute('UPDATE public.con_parametro_host_cuenta SET activo=false WHERE id_parametro=%s RETURNING to_jsonb(con_parametro_host_cuenta)',(r['id_parametro'],))
                    cancelled=cur.fetchone()[0]
                    cur.execute('INSERT INTO public.con_parametro_host_audit_ds12g (operacion,antes,despues) VALUES (%s,%s,%s)',('edit',Jsonb(r),Jsonb(cancelled)))
            if current and current['fec_desde']==today.isoformat():
                cur.execute('UPDATE public.con_parametro_host_cuenta SET '+','.join(k+'=%s' for k in FIELDS)+',activo=%s,fec_hasta=NULL,version_parametro=%s WHERE id_parametro=%s RETURNING id_parametro',(*vals,op!='remove',version,current['id_parametro']));ident=cur.fetchone()[0]
            else:
                if current:
                    cur.execute('UPDATE public.con_parametro_host_cuenta SET fec_hasta=%s WHERE id_parametro=%s',(today,current['id_parametro']))
                cur.execute('INSERT INTO public.con_parametro_host_cuenta ('+','.join(FIELDS)+',fec_desde,version_parametro,activo) VALUES ('+','.join(['%s']*11)+') RETURNING id_parametro',(*vals,today,version,op!='remove'));ident=cur.fetchone()[0]
            cur.execute('SELECT to_jsonb(p) FROM public.con_parametro_host_cuenta p WHERE id_parametro=%s',(ident,)); new=cur.fetchone()[0]
            cur.execute('INSERT INTO public.con_parametro_host_audit_ds12g (operacion,antes,despues) VALUES (%s,%s,%s)',(op,Jsonb(old),Jsonb(new)))
        return {'ok':True,'id_parametro':ident}
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(409,str(exc))
    except Error: raise HTTPException(409,'Cambio rechazado por integridad o auditoria; no se guardaron cambios')
