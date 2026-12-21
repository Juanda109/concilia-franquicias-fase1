"""Diagnostico Carta desde fuentes vigentes; no certifica ni escribe."""
from decimal import Decimal
from app.services.fase2.carta_reglas_v5 import evaluar

def construir(conceptos, host, estado):
    filas=evaluar(conceptos,host)
    return dict(estado=estado,certificado=False,filas=[dict(r,valor=str(r['valor']) if r['valor'] is not None else None,evidencia_cantidad=len(r['evidencia']),evidencia=[{k:str(v) if isinstance(v,Decimal) else v for k,v in x.items()} for x in r['evidencia']]) for r in filas])

def consultar(id_jornada):
    from app.repositories.database import connection
    from app.parsers.carta_monetaria import VERSION
    from psycopg.rows import dict_row
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s',(id_jornada,))
        j=cur.fetchone()
        if not j: raise LookupError('Jornada inexistente')
        cur.execute('''SELECT a.id_archivo,a.tipo_archivo FROM public.con_insumo_esperado i JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo JOIN public.con_insumo_archivo_version v ON v.id_insumo_esperado=i.id_insumo_esperado AND v.id_archivo=a.id_archivo WHERE i.id_jornada=%s AND i.estado='PROCESADO' AND a.estado='PROCESADO' AND a.fecha_contable=%s AND v.estado_version='VIGENTE' AND a.tipo_archivo IN ('CARTA_COMPENSACION','HA26')''',(id_jornada,j['fecha_contable']))
        ids={}
        for r in cur.fetchall():
            if r['tipo_archivo'] in ids: raise ValueError('Fuente ambigua')
            ids[r['tipo_archivo']]=r['id_archivo']
        host=[]; conceptos=[]; estado='CARTA_PENDIENTE'
        if 'HA26' in ids:
            cur.execute('SELECT id_archivo,linea_origen,nucta,descon,empresa,cedestin,debe,haber FROM public.con_ha26_detalle WHERE id_archivo=%s AND fecha_contable=%s',(ids['HA26'],j['fecha_contable']))
            host=cur.fetchall()
        if 'CARTA_COMPENSACION' in ids:
            estado='SNAPSHOT_PENDIENTE'
            cur.execute("SELECT to_regclass('public.con_carta_monetaria_snapshot') AS tabla")
            if cur.fetchone()['tabla']:
                cur.execute('''SELECT s.contenido FROM public.con_carta_monetaria_snapshot s JOIN public.con_archivo_carga a ON a.id_archivo=s.id_archivo WHERE s.id_archivo=%s AND s.id_jornada=%s AND s.fecha_contable=%s AND s.version_parser=%s AND s.checksum_archivo=a.checksum_sha256 AND NOT s.certificado''',(ids['CARTA_COMPENSACION'],id_jornada,j['fecha_contable'],VERSION))
                r=cur.fetchone()
                if r:
                    conceptos=r['contenido']['registros']; estado='EVIDENCIA_QA_NO_HOMOLOGADA'
                    for x in conceptos: x['importe']=Decimal(x['importe'])
        resultado=construir(conceptos,host,estado)
        # Evidencia literal adicional; no mezclar con filas diagnosticas V6.
        from app.services.fase2.carta_inc021 import leer
        resultado['inc021'] = leer(cur, id_jornada, ids.get('CARTA_COMPENSACION'))
        from app.services.fase2.plantilla_meet_1512 import proyectar
        resultado["canje_enviado_meet"] = proyectar(conceptos, ids.get("CARTA_COMPENSACION"))
        from app.services.fase2.control_pmrd_meet import consultar as consultar_pmrd
        resultado["control_pmrd_meet"] = consultar_pmrd(cur,id_jornada,j["fecha_contable"],resultado["canje_enviado_meet"])
        from app.services.fase2.canje_meet_04 import construir as construir_meet04
        resultado["canje_meet_04"] = construir_meet04(resultado["canje_enviado_meet"], resultado["control_pmrd_meet"], conceptos, resultado["inc021"])
        from app.services.fase2.canje_meet_06 import construir as construir_meet06
        resultado["canje_meet_06"] = construir_meet06(conceptos, ids.get("CARTA_COMPENSACION"))
        resultado.update(id_jornada=id_jornada,fecha_contable=str(j['fecha_contable']))
        return resultado
