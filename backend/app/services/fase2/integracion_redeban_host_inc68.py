"""INC68: adaptador de lectura para diagnostico Redeban/Host; nunca certifica."""
from collections import Counter
from app.services.catalogo_cuentas_host import cargar_cuentas_host
from app.services.fase2.homologacion_franquicias import cargar_homologaciones
from app.services.fase2.comparador_redeban_host_inc67 import comparar
from app.services.fase2.trazabilidad_host_f2 import leer_trazabilidad

HOST_TIPOS = ('HA22', 'HA26', 'HA32')


def _seleccionar_asociados(asociados):
    """No acepta archivos ausentes, duplicados o de otro tipo."""
    if len(asociados) != 3 or {r['tipo_insumo'] for r in asociados} != set(HOST_TIPOS):
        return None
    if any(r['estado_insumo'] != 'PROCESADO' or type(r['id_archivo']) is not int or r['id_archivo'] <= 0
           or r['estado_archivo'] != 'PROCESADO' or r['tipo_archivo'] != r['tipo_insumo']
           for r in asociados):
        return None
    ids = {r['tipo_insumo']: r['id_archivo'] for r in asociados}
    if len(set(ids.values())) != 3:
        return None
    return ids


def proyectar_trazabilidad(fecha, ids, evidencia):
    """Contrato INC68: ninguna suma si una de las fuentes es incompleta."""
    resumen = {}
    filas = []
    if set(ids) != set(HOST_TIPOS) or set(evidencia) != set(HOST_TIPOS):
        raise ValueError('Cobertura Host incompatible')
    for fuente in HOST_TIPOS:
        e = evidencia[fuente]
        if e.get('id_archivo') != ids[fuente] or e.get('fuente') != fuente or e.get('certificado') is not False:
            raise ValueError('Trazabilidad Host incompatible')
        resumen[fuente] = {k: e[k] for k in ('id_archivo','estado','esperados','normalizados',
                                            'detalles','filas_coincidentes','checksum_sha256') if k in e}
        if e['estado'] != 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA':
            continue
        if str(e.get('fecha_contable')) != str(fecha):
            raise ValueError('Fecha de trazabilidad incompatible')
        registros = e.get('filas', [])
        if len(registros) != e.get('esperados') or len(registros) != e.get('filas_coincidentes'):
            raise ValueError('Filas Host incompletas')
        for r in registros:
            filas.append(dict(fuente=fuente, id_archivo=ids[fuente], linea=r['linea_origen'],
                              cuenta=r['cuenta'], centro=r['centro'], fecha_contable=str(fecha),
                              fecha_movimiento=r['fecha_movimiento'], clacon=r['clacon'],
                              numas=r['numas'], numap=r['numap'], debe=r['debe'], haber=r['haber'],
                              saldo_inicial=r['saldo_inicial'], sintetico=r['sintetico']))
    if all(e['estado'] == 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA' for e in resumen.values()):
        estado = 'HOST_DISPONIBLE' if filas else 'HOST_SIN_DETALLE'
    elif all(e['estado'] == 'COBERTURA_DETALLE_INCOMPLETA' and e.get('detalles') == 0
             and e.get('esperados', 0) > 0 and e.get('normalizados') == e.get('esperados')
             for e in resumen.values()):
        estado = 'HOST_SIN_DETALLE_HISTORICO'
    else:
        estado = 'HOST_TRAZABILIDAD_INCOMPLETA'
    return dict(fecha_contable=fecha, filas=filas if estado == 'HOST_DISPONIBLE' else [],
                estado=estado, fuentes=resumen, certificado=False)


def leer_host_evidencia(id_jornada, conexion=None):
    """Lee versiones vigentes y contrasta detalle/normalizado en una transaccion.

    FECon/FECONT se conservan separados de la fecha de jornada; no se
    autorizan fechas, clases ni fuentes por coincidencia de importes.
    """
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError('Jornada invalida')
    if conexion is None:
        from app.repositories.database import connection
        conexion = connection
    from psycopg.rows import dict_row
    with conexion() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s', (id_jornada,))
            jornada = cur.fetchone()
            if jornada is None:
                raise ValueError('Jornada inexistente')
            fecha = jornada['fecha_contable']
            cur.execute("""
                SELECT i.tipo_insumo, i.estado AS estado_insumo, a.id_archivo,
                       a.estado AS estado_archivo, a.tipo_archivo
                FROM public.con_insumo_esperado i
                LEFT JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
                WHERE i.id_jornada=%s AND i.tipo_insumo IN ('HA22','HA26','HA32')
                ORDER BY i.tipo_insumo
            """, (id_jornada,))
            ids = _seleccionar_asociados(cur.fetchall())
            if ids is None:
                return dict(fecha_contable=fecha, filas=[], estado='HOST_PENDIENTE', fuentes={}, certificado=False)
            evidencia = leer_trazabilidad(cur, id_jornada, fecha, ids, incluir_filas=True,
                                          fecha_movimiento_independiente=True)
            return proyectar_trazabilidad(fecha, ids, evidencia)


def leer_host_jornada(id_jornada, conexion=None):
    """Adaptador compatible con el contrato de tres elementos de INC68."""
    e = leer_host_evidencia(id_jornada, conexion)
    return e['fecha_contable'], e['filas'], e['estado']


def diagnosticar_jornada(id_jornada, *, consultar_reporte=None, leer_host=None,
                         catalogo=None, homologaciones=None,
                         reglas_fecha_validadas=None, signo_host=None, clases_host=None):
    """Orquesta INC66 e INC67; bloquea diferencias cuando falta Host."""
    if consultar_reporte is None:
        from app.services.fase2.reporte_pmd_inc59 import consultar as consultar_reporte
    catalogo = cargar_cuentas_host() if catalogo is None else catalogo
    homologaciones = cargar_homologaciones() if homologaciones is None else homologaciones
    reporte = consultar_reporte(id_jornada)
    if reporte.get('certificado') is not False:
        raise ValueError('Reporte certificado no permitido')
    diag = reporte.get('diagnostico_redeban_inc64')
    if not isinstance(diag, dict) or diag.get('certificado') is not False:
        raise ValueError('Diagnostico Redeban INC64 ausente o certificado')
    filas = diag['detalle']
    if len(filas) != diag['cantidad_filas']:
        raise ValueError('Detalle Redeban inconsistente')
    if reporte.get('id_jornada', id_jornada) != id_jornada or diag.get('id_jornada', id_jornada) != id_jornada:
        raise ValueError('Jornada Redeban incompatible')
    fuentes = {}
    if leer_host is None:
        e = leer_host_evidencia(id_jornada)
        fecha, host, estado_host = e['fecha_contable'], e['filas'], e['estado']
        fuentes = e['fuentes']
    else:
        fecha, host, estado_host = leer_host(id_jornada)
    if str(reporte.get('fecha_contable', fecha)) != str(fecha):
        raise ValueError('Fecha Redeban incompatible')
    if estado_host != 'HOST_DISPONIBLE':
        return {'id_jornada':id_jornada, 'fecha_contable':str(fecha),
                'estado':estado_host, 'certificado':False,
                'total_filas_redeban':len(filas),
                'estados_redeban':dict(Counter(f['estado'] for f in filas)),
                'cuentas':[], 'diferencias_calculadas':0, 'trazabilidad_host':fuentes,
                'advertencia':'Sin Host completo asociado; no se calcula diferencia monetaria.'}
    # HA32 es una fuente de saldo; sin una regla aprobada no se combina con HA22/HA26.
    host_movimientos = [f for f in host if f['fuente'] in ('HA22','HA26')]
    resultado = comparar(catalogo, homologaciones, filas, host_movimientos, fecha,
                        reglas_fecha_validadas=reglas_fecha_validadas,
                        signo_host=signo_host, clases_host=clases_host, exigir_trazabilidad=True)
    resultado.update(id_jornada=id_jornada, fecha_contable=str(fecha),
                     host_ha32_excluido_de_suma=sum(f['fuente']=='HA32' for f in host),
                     trazabilidad_host=fuentes,
                     diferencias_calculadas=sum(x['diferencia'] is not None for x in resultado['cuentas']),
                     certificado=False)
    return resultado
