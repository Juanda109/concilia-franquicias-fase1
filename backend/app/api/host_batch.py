"""Manual technical upload; independent of functional expected inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from app.batch.technical_reports import inspect_file
from app.batch.technical_versions import PARSER_VERSION
from app.parsers.host_batch import identify
from app.repositories.database import connection
import json

router = APIRouter(prefix="/api/v1/jornadas", tags=["Host batch"])
MAX_BYTES = 20 * 1024 * 1024

def cantidad(reporte, resultado):
    if resultado is None:
        return None
    detalles = resultado.get('detalles', [])
    return sum(x['cantidad'] for x in detalles) if reporte in ('MRLS7801','MRLS7802') else len(detalles)

@router.get("/{jornada}/host-batch/{evidencia}")
def detalle(jornada: int, evidencia: int):
    with connection() as conn, conn.cursor() as cur:
        cur.execute("""SELECT e.reporte,e.nombre_archivo,v.version_parser,v.estado,v.resultado
            FROM public.con_host_batch_evidencia e JOIN LATERAL
            (SELECT version_parser,estado,resultado FROM public.con_host_batch_parse_version
             WHERE id_evidencia=e.id_evidencia ORDER BY id_version DESC LIMIT 1) v ON true
            WHERE e.id_jornada=%s AND e.id_evidencia=%s""", (jornada,evidencia))
        row=cur.fetchone()
        if not row: raise HTTPException(404,'Evidencia no disponible')
        reporte,nombre,version,estado,resultado=row
        # Only explicitly allowed fields; no original bytes or full PAN.
        campos={'bin','tx','lineas','grupo','concepto','cantidad','pagina','linea_origen','linea_iva','linea_concepto','operaciones','propinas','total','descuento','intercambio','iva','consecutivo','codigo_incidencia','razon','tarjeta_ultimos4','fecha_operacion','importe','codigo_operacion','linea_comercio'}
        d=resultado or {}
        return dict(reporte=reporte,nombre_archivo=nombre,version_parser=version,estado=estado,
                    registros=cantidad(reporte,resultado),totales=[{k:v for k,v in x.items() if k in campos} for x in d.get('totales',[])],
                    detalles=[{k:v for k,v in x.items() if k in campos} for x in d.get('detalles',[])])

@router.get("/{jornada}/host-batch")
def listar(jornada: int):
    with connection() as conn, conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT ON (e.reporte) e.id_evidencia,e.reporte,e.nombre_archivo,
            COALESCE(v.estado,e.estado), COALESCE(v.resultado,e.resultado)
            FROM public.con_host_batch_evidencia e
            LEFT JOIN LATERAL (SELECT estado,resultado FROM public.con_host_batch_parse_version
                WHERE id_evidencia=e.id_evidencia ORDER BY id_version DESC LIMIT 1) v ON true
            WHERE e.id_jornada=%s ORDER BY e.reporte,e.id_evidencia DESC""", (jornada,))
        return {"archivos":[dict(id_evidencia=i,reporte=r,nombre_archivo=n,estado=s,
            registros=cantidad(r,d))
            for i,r,n,s,d in cur.fetchall()]}

@router.post("/{jornada}/host-batch")
def cargar(jornada: int, reporte: str=Form(...), archivo: UploadFile=File(...)):
    nombre = archivo.filename or ''
    if '/' in nombre or '\\' in nombre or not nombre.upper().endswith('.TXT'):
        raise HTTPException(422,'Nombre TXT invalido')
    try:
        if identify(nombre) != reporte: raise ValueError()
    except ValueError:
        raise HTTPException(422,'Reporte no coincide con el seleccionado')
    raw=archivo.file.read(MAX_BYTES+1)
    if not raw or len(raw)>MAX_BYTES: raise HTTPException(422,'Archivo vacio o superior a 20 MiB')
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/nombre; p.write_bytes(raw); rec=inspect_file(p)
    d=rec['resultado']; payload=json.dumps(d) if d is not None else None
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT fecha_contable,estado FROM public.con_jornada WHERE id_jornada=%s FOR UPDATE',(jornada,))
        j=cur.fetchone()
        if not j: raise HTTPException(404,'Jornada inexistente')
        if str(j[1]).upper()=='COMPLETADA': raise HTTPException(409,'Jornada completada')
        cur.execute("""INSERT INTO public.con_host_batch_evidencia
            (reporte,proceso,nombre_archivo,sha256,contenido,estado,fecha_canje,resultado)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT (reporte,sha256) DO NOTHING""",
            (reporte,rec['proceso'],nombre,rec['sha256'],raw,rec['estado'],d.get('fecha_canje') if d else None,payload))
        nuevo=cur.rowcount==1
        cur.execute('SELECT id_evidencia,id_jornada FROM public.con_host_batch_evidencia WHERE reporte=%s AND sha256=%s FOR UPDATE',(reporte,rec['sha256']))
        ident, previa=cur.fetchone()
        if previa is not None and previa!=jornada: raise HTTPException(409,'Evidencia vinculada a otra jornada')
        if previa is None:
            cur.execute("""INSERT INTO public.con_host_batch_asociacion (id_evidencia,id_jornada,criterio,fecha_referencia)
                VALUES (%s,%s,'SELECCION_MANUAL',%s)""",(ident,jornada,j[0]))
            cur.execute('UPDATE public.con_host_batch_evidencia SET id_jornada=%s WHERE id_evidencia=%s',(jornada,ident))
        cur.execute("""INSERT INTO public.con_host_batch_parse_version (id_evidencia,version_parser,estado,resultado)
            VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT (id_evidencia,version_parser) DO NOTHING""",(ident,PARSER_VERSION,rec['estado'],payload))
    return dict(id_evidencia=ident,estado=rec['estado'],nuevo=nuevo, asociada=previa is None)
