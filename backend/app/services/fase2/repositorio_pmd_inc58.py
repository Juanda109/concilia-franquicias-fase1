"""Repositorio de lectura PMD INC58.

Consulta PostgreSQL sin modificar datos.
"""

import re


def connection():
    from app.repositories.database import connection as conectar
    return conectar()

CAMPOS = (
    "DEBITO_CANTIDAD",
    "DEBITO_VALOR",
    "DEBITO_COMISION_INTERCAMBIO",
    "DEBITO_COMISION_ADMINISTRATIVA",
    "DEBITO_NETO",
    "CREDITO_CANTIDAD",
    "CREDITO_VALOR",
    "CREDITO_COMISION_INTERCAMBIO",
    "CREDITO_COMISION_ADMINISTRATIVA",
    "CREDITO_NETO",
    "TOTAL",
)


def normalizar(fila):
    resultado = {
        "id_archivo": fila["id_archivo"],
        "numero_linea": fila["linea_origen"],
        "PRODUCTO_SERVICIO": fila["producto_servicio"],
        "NIVEL": fila["nivel"],
        "ES_CONTROL": fila["es_control"],
    }

    for campo in CAMPOS:
        resultado[campo] = fila[campo.lower()]

    return resultado


def leer_jornada(id_jornada):
    """Lee PMD por jornada y valida integridad antes de devolver datos."""
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError("Jornada invalida")

    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")

            cur.execute("""
                SELECT fecha_contable
                FROM public.con_jornada
                WHERE id_jornada = %s
            """, (id_jornada,))

            jornada = cur.fetchone()

            if jornada is None:
                raise ValueError("Jornada inexistente")

            fecha_jornada = jornada[0]

            cur.execute("""
                SELECT a.id_archivo, a.fecha_contable, i.estado, a.estado,
                       i.id_archivo, a.tipo_archivo, a.total_registros, a.checksum_sha256,
                       (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                        WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'),
                       (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                        WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'
                          AND v.id_archivo=a.id_archivo)
                FROM public.con_insumo_esperado i
                LEFT JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
                WHERE i.id_jornada=%s AND i.tipo_insumo='PMD'
                ORDER BY i.id_insumo_esperado
            """, (id_jornada,))
            campos = ('id_archivo','fecha_contable','estado_insumo','estado_archivo',
                      'id_referenciado','tipo_archivo','total_registros','checksum_sha256',
                      'vigentes','vigente_del_archivo')
            archivos = [dict(zip(campos, fila)) for fila in cur.fetchall()]
            archivo = seleccionar_pmd(fecha_jornada, archivos)
            if archivo is None:
                return []
            archivos = [archivo]

            cur.execute("""
                SELECT
                    d.id_archivo,
                    d.linea_origen,
                    d.fecha_contable,
                    d.producto_servicio,
                    d.nivel,
                    d.es_control,
                    d.debito_cantidad,
                    d.debito_valor,
                    d.debito_comision_intercambio,
                    d.debito_comision_administrativa,
                    d.debito_neto,
                    d.credito_cantidad,
                    d.credito_valor,
                    d.credito_comision_intercambio,
                    d.credito_comision_administrativa,
                    d.credito_neto,
                    d.total
                FROM public.con_pmd_detalle d
                WHERE d.id_archivo = %s
                ORDER BY d.linea_origen
            """, (archivo["id_archivo"],))

            nombres = [
                columna.name
                for columna in cur.description
            ]

            filas_crudas = [
                dict(zip(nombres, fila))
                for fila in cur.fetchall()
            ]

            validar_integridad(
                id_jornada,
                fecha_jornada,
                archivos,
                filas_crudas,
            )

            return [
                normalizar(fila)
                for fila in filas_crudas
            ]

def seleccionar_pmd(fecha_jornada, archivos):
    """Distingue ausencia de insumo de una referencia inconsistente."""
    if not archivos:
        return None
    if len(archivos) != 1:
        raise ValueError('Multiples expectativas PMD')
    a = archivos[0]
    if a['id_referenciado'] is None and a['estado_insumo'] != 'PROCESADO' and a['vigentes'] == 0:
        return None
    if (type(a['id_archivo']) is not int or a['id_archivo'] <= 0
            or a['id_referenciado'] != a['id_archivo'] or a['tipo_archivo'] != 'PMD'
            or a['estado_insumo'] != 'PROCESADO' or a['estado_archivo'] != 'PROCESADO'
            or a['fecha_contable'] != fecha_jornada or a['vigentes'] != 1 or a['vigente_del_archivo'] != 1
            or type(a['total_registros']) is not int or a['total_registros'] <= 0
            or not re.fullmatch(r'[0-9a-fA-F]{64}', str(a['checksum_sha256'] or '').strip())):
        raise ValueError('Referencia PMD no vigente o inconsistente')
    return a


def validar_integridad(id_jornada, fecha_jornada, archivos, filas):
    """Valida integridad PMD antes del diagnostico monetario."""
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError("Jornada invalida")

    if fecha_jornada is None:
        raise ValueError("Fecha de jornada ausente")

    if len(archivos) != 1:
        raise ValueError("Se requiere un unico archivo PMD procesado")

    archivo = archivos[0]

    if archivo["fecha_contable"] != fecha_jornada:
        raise ValueError("Fecha de archivo diferente a jornada")

    if not filas:
        raise ValueError("Archivo PMD sin detalle")

    if "total_registros" in archivo and len(filas) != archivo["total_registros"]:
        raise ValueError("Cobertura PMD incompleta")

    claves = set()

    for fila in filas:
        if fila["id_archivo"] != archivo["id_archivo"]:
            raise ValueError("Detalle asociado a otro archivo")

        if fila["fecha_contable"] != fecha_jornada:
            raise ValueError("Fecha de detalle diferente a jornada")

        if type(fila["linea_origen"]) is not int or fila["linea_origen"] <= 0:
            raise ValueError("Linea PMD invalida")

        clave = (fila["id_archivo"], fila["linea_origen"])

        if clave in claves:
            raise ValueError("Linea PMD duplicada")

        claves.add(clave)

    return True
