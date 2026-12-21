import os,re,secrets
from fastapi import APIRouter,Request,HTTPException
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row
from app.api.parametria_ds12b import guard
from app.api.parametria_ds12c import db,TOKEN
from app.repositories.database import connection
from app.services.fase2.homologacion_ds13d import norm
router=APIRouter()
def reglas():
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY');db(cur)
        cur.execute("SELECT to_regclass('public.con_regla_observ_qa')")
        if cur.fetchone()[0] is None:return []
        cur.execute('SELECT to_jsonb(r) FROM public.con_regla_observ_qa r ORDER BY id')
        return [r[0] for r in cur.fetchall()]
@router.get('/api/v1/reglas-observ-qa')
def listar(request:Request):
    guard(request);return dict(reglas=reglas(),token=TOKEN,escritura=os.getenv('CONCILIA_PARAMETRIA_QA_WRITE')=='1')
@router.post('/api/v1/reglas-observ-qa')
def guardar(request:Request,d:dict):
    guard(request)
    if os.getenv('CONCILIA_PARAMETRIA_QA_WRITE')!='1' or request.headers.get('origin')!='http://127.0.0.1:8001' or not secrets.compare_digest(request.headers.get('x-parametria-token',''),TOKEN):raise HTTPException(403,'Escritura QA no autorizada')
    fields=('cuenta','observ','celda','medida','signo','activo','evidencia')
    try:
        vals=tuple(d[k] for k in fields)
        if not re.fullmatch('[0-9]{1,20}',vals[0]) or not norm(vals[1]) or not re.fullmatch('G[0-9]{1,3}',vals[2]) or vals[3] not in ('debe','haber','neto') or type(vals[4]) is not int or vals[4] not in (-1,1) or type(vals[5]) is not bool or not vals[6].strip():raise ValueError()
    except (KeyError,TypeError,ValueError,AttributeError):raise HTTPException(422,'Regla invalida')
    with connection() as conn,conn.cursor() as cur:
        db(cur);cur.execute('SELECT pg_advisory_xact_lock(460051)')
        cur.execute('SELECT to_jsonb(r) FROM public.con_regla_observ_qa r');rows=[x[0] for x in cur.fetchall()]
        old=next((x for x in rows if x['id']==d.get('id')),None)
        if d.get('id') is not None and (not old or old['version']!=d.get('version')):raise HTTPException(409,'Version obsoleta')
        if vals[5] and any(x['activo'] and x['id']!=d.get('id') and x['cuenta']==vals[0] and norm(x['observ'])==norm(vals[1]) for x in rows):raise HTTPException(409,'Regla ambigua')
        if old:cur.execute('UPDATE public.con_regla_observ_qa SET cuenta=%s,observ=%s,celda=%s,medida=%s,signo=%s,activo=%s,evidencia=%s,version=version+1 WHERE id=%s RETURNING to_jsonb(con_regla_observ_qa)',(*vals,old['id']))
        else:cur.execute('INSERT INTO public.con_regla_observ_qa(cuenta,observ,celda,medida,signo,activo,evidencia) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING to_jsonb(con_regla_observ_qa)',vals)
        new=cur.fetchone()[0];cur.execute('INSERT INTO public.con_regla_observ_audit_qa(antes,despues) VALUES (%s,%s)',(Jsonb(old),Jsonb(new)))
    return new
