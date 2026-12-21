"""Conceptos documentales persistidos; no implica homologacion monetaria."""
import re


def normalizar_conceptos(vss, ss):
    salida = []
    for fila in vss:
        if fila['es_control'] or not fila['concepto'].strip():
            continue
        concepto = fila['concepto']
        codigo = re.match(r'^\s*(\d{3})-', concepto)
        salida.append(dict(cuenta=None, concepto=concepto,
            codigo=codigo.group(1) if codigo else None, insumo='VSS',
            cantidad_operaciones=None, id_archivo=fila['id_archivo'],
            referencia=fila['linea_origen'], reporte=fila['reporte'],
            pagina=fila['pagina'], moneda_liquidacion=fila['moneda_liquidacion'],
            moneda_compensacion=fila['moneda_compensacion'],
            estado_concepto='SIN_ASIGNACION_CONTABLE', certificado=False))
    for fila in ss:
        salida.append(dict(cuenta=None, concepto=None, codigo=None,
            nombre_entidad=fila['nombre_entidad'], insumo='VISA_SS_INTERNATIONAL',
            cantidad_operaciones=None, id_archivo=fila['id_archivo'],
            referencia=fila['linea_origen'], pagina=fila['pagina'],
            moneda_original=fila['moneda'], valor_original=str(fila['importe_neto']),
            tipo_movimiento=fila['tipo_movimiento'],
            estado_concepto='SIN_ASIGNACION_CONTABLE', certificado=False))
    return salida


def consultar_conceptos_visa(id_jornada):
    from app.repositories.database import connection
    from psycopg.rows import dict_row
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s', (id_jornada,))
            jornada = cur.fetchone()
            if jornada is None:
                raise LookupError('Jornada inexistente')
            resultados = []
            for tipo, tabla, campos in (
                ('VSS', 'con_vss_detalle', 'concepto, es_control, reporte, moneda_liquidacion, moneda_compensacion'),
                ('VISA_SS_INTERNATIONAL', 'con_visa_ss_international_detalle', 'nombre_entidad, moneda, importe_neto, tipo_movimiento'),
            ):
                cur.execute(f'''SELECT d.id_archivo, d.linea_origen, d.pagina, {campos}
                    FROM public.{tabla} d JOIN public.con_archivo_carga a ON a.id_archivo=d.id_archivo
                    WHERE d.fecha_contable=%s AND a.fecha_contable=%s AND a.tipo_archivo=%s
                    AND a.estado='PROCESADO' AND EXISTS (
                        SELECT 1 FROM public.con_insumo_esperado i
                        WHERE i.id_jornada=%s AND i.id_archivo=d.id_archivo
                        AND i.tipo_insumo=%s AND i.estado='PROCESADO')
                    ORDER BY d.id_archivo,d.linea_origen''',
                    (jornada['fecha_contable'], jornada['fecha_contable'], tipo, id_jornada, tipo))
                resultados.append(cur.fetchall())
    return dict(id_jornada=id_jornada, fecha_contable=str(jornada['fecha_contable']),
        conceptos_detalle=[], conceptos_sin_asignacion=normalizar_conceptos(*resultados),
        certificado=False)
