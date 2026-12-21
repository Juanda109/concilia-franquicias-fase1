from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse
from pathlib import Path
import os, ipaddress
router=APIRouter()
def guard(request):
    if os.getenv('APP_ENV')!='local' or not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
        raise HTTPException(403,'Solo QA local')
@router.get('/api/v1/parametria-ds12b')
def consultar(request:Request):
    guard(request)
    from app.repositories.database import connection
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY');cur.execute('SELECT current_database()')
            if cur.fetchone()[0]!='concilia_test':raise HTTPException(403,'Base no autorizada')
            result={}
            for key,sql in [('cuentas','SELECT id_parametro,cuenta,tx_host,centro,tipo_consulta,campo_monetario,fec_desde,fec_hasta,activo,version_parametro FROM public.con_parametro_host_cuenta ORDER BY cuenta,tx_host,id_parametro'),('reglas','SELECT id_regla,id_parametro,franquicia,tipo_archivo,reporte_origen,concepto,cuenta_origen,moneda,signo,aprobada FROM public.con_regla_cruce_host ORDER BY id_parametro,id_regla')]:
                cur.execute(sql); names=[c.name for c in cur.description];result[key]=[dict(zip(names,row)) for row in cur.fetchall()]
    return result
@router.get('/concilia/parametria',response_class=HTMLResponse)
def pantalla(request:Request):
    guard(request);return HTMLResponse(Path(__file__).with_name('parametria_ds12b.html').read_text(encoding='utf-8'))
