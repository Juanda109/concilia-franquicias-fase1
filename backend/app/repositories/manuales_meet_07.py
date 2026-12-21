from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.repositories.database import connection
from app.services.fase2.manuales_meet_07 import validar

def historial(id_jornada):
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute('SELECT revision,fecha_contable,datos,actor,fecha_registro FROM public.con_manual_meet_07 WHERE id_jornada=%s ORDER BY revision',(id_jornada,))
        return cur.fetchall()

def guardar(id_jornada, revision, datos, actor):
    with connection() as conn, conn.cursor() as cur:
        cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s FOR UPDATE',(id_jornada,))
        j=cur.fetchone()
        if not j: raise LookupError('Jornada inexistente')
        cur.execute('SELECT COALESCE(MAX(revision),0) FROM public.con_manual_meet_07 WHERE id_jornada=%s',(id_jornada,))
        actual=cur.fetchone()[0]
        if revision!=actual: raise RuntimeError('Revision desactualizada')
        resultado=validar(j[0],datos)
        cur.execute('INSERT INTO public.con_manual_meet_07(id_jornada,revision,fecha_contable,datos,actor) VALUES (%s,%s,%s,%s,%s)',(id_jornada,actual+1,j[0],Jsonb(datos),actor))
        return {**resultado,'persistido':True,'revision':actual+1}
