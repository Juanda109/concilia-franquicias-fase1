"""Evidencia Host F1 -> F2, por archivo y linea. No homologa ni escribe."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from app.services.fase2.centro_host_lectura import normalizar_centro_host

FUENTES = {'HA22': 'con_ha22_detalle', 'HA26': 'con_ha26_detalle',
           'HA32': 'con_ha32_detalle'}
BASE = {'id_archivo', 'linea_origen', 'fecha_contable', 'correlation_id'}
NORMAL = BASE | {'tx_host', 'cuenta', 'centro', 'concepto', 'referencia',
                 'valor_debe', 'valor_haber', 'valor_saldo'}
DETALLE = BASE | {'tx_origen', 'nucta', 'cedestin', 'debe', 'haber', 'campos_origen'}
CLASE = {'fecon', 'numas', 'numap', 'clacon', 'descon', 'numdo'}
SALDO = {'fecont', 'saldo_inicial'}
META = {
    'con_archivo_carga': {'id_archivo', 'tipo_archivo', 'fecha_contable', 'estado',
                          'total_registros', 'correlation_id', 'checksum_sha256'},
    'con_insumo_esperado': {'id_insumo_esperado', 'id_jornada', 'id_archivo', 'tipo_insumo', 'estado'},
    'con_insumo_archivo_version': {'id_insumo_esperado', 'id_archivo', 'estado_version'},
    'con_host_resultado': NORMAL,
}


def texto(v):
    return None if v is None or not str(v).strip() else str(v).strip()


def dinero(v):
    if v is None or isinstance(v, (float, bool)):
        raise ValueError('Importe ausente o no exacto')
    try:
        n = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Importe invalido') from exc
    if not n.is_finite():
        raise ValueError('Importe no finito')
    return n


def bloqueado(fuente, archivo, estado, **detalle):
    return dict(fuente=fuente, id_archivo=archivo, estado=estado,
                certificado=False, grupos=[], **detalle)


def indexar(filas, archivo):
    indice = {}
    for f in filas:
        linea = f.get('linea_origen')
        if f.get('id_archivo') != archivo or type(linea) is not int or linea <= 0 or linea in indice:
            raise ValueError('Clave archivo/linea invalida o duplicada')
        indice[linea] = f
    return indice


def validar_fuente(fuente, meta, normalizados, detalles, *, incluir_filas=False,
                   fecha_movimiento_independiente=False):
    """Compara dos persistencias; no confunde consistencia interna con origen externo."""
    if fuente not in FUENTES:
        raise ValueError('Fuente Host desconocida')
    archivo, fecha = meta['id_archivo'], str(meta['fecha_contable'])
    total = meta.get('total_registros')
    if (type(archivo) is not int or archivo <= 0 or meta.get('tipo_archivo') != fuente
            or meta.get('estado_archivo') != 'PROCESADO' or meta.get('estado_insumo') != 'PROCESADO'
            or meta.get('vigentes') != 1 or meta.get('vigente_del_archivo') != 1
            or type(total) is not int or total <= 0 or not texto(meta.get('correlation_id'))):
        return bloqueado(fuente, archivo, 'FUENTE_NO_VALIDADA')
    huella = texto(meta.get('checksum_sha256'))
    if not huella or len(huella) != 64 or any(c not in '0123456789abcdefABCDEF' for c in huella):
        return bloqueado(fuente, archivo, 'HUELLA_NO_VALIDADA')
    try:
        n, d = indexar(normalizados, archivo), indexar(detalles, archivo)
    except ValueError:
        return bloqueado(fuente, archivo, 'CLAVE_ARCHIVO_LINEA_INVALIDA_O_DUPLICADA')
    if len(n) != total or len(d) != total or n.keys() != d.keys():
        return bloqueado(fuente, archivo, 'COBERTURA_DETALLE_INCOMPLETA',
                         esperados=total, normalizados=len(n), detalles=len(d),
                         lineas_sin_detalle=sorted(n.keys()-d.keys()),
                         lineas_sin_normalizado=sorted(d.keys()-n.keys()))
    filas, errores = [], []
    for linea in sorted(n):
        h, t = n[linea], d[linea]
        campos = []
        fecha_movimiento = str(t.get('fecont' if fuente == 'HA32' else 'fecon'))
        if fecha_movimiento_independiente:
            try:
                if date.fromisoformat(fecha_movimiento).isoformat() != fecha_movimiento:
                    raise ValueError('Fecha no ISO')
            except ValueError:
                campos.append('FECHA_MOVIMIENTO_INVALIDA')
            origen_fecha = t.get('campos_origen')
            campo_fecha = 'FECONT' if fuente == 'HA32' else 'FECON'
            if not isinstance(origen_fecha, dict) or texto(origen_fecha.get(campo_fecha)) != fecha_movimiento:
                campos.append('FECHA_MOVIMIENTO_ORIGEN_DISTINTA')
        if (h.get('tx_host') != fuente or t.get('tx_origen') != fuente
                or str(h.get('fecha_contable')) != fecha or str(t.get('fecha_contable')) != fecha
                or (not fecha_movimiento_independiente and fecha_movimiento != fecha)
                or h.get('correlation_id') != meta['correlation_id']
                or t.get('correlation_id') != meta['correlation_id']):
            campos.append('FUENTE_FECHA_CORRELACION')
        cuenta = texto(h.get('cuenta'))
        centro = normalizar_centro_host(h.get('centro'))
        if (not cuenta or cuenta != texto(t.get('nucta')) or not centro
                or centro != normalizar_centro_host(t.get('cedestin'))):
            campos.append('CUENTA_CENTRO')
        try:
            debe, haber = dinero(h.get('valor_debe')), dinero(h.get('valor_haber'))
            if debe != dinero(t.get('debe')) or haber != dinero(t.get('haber')):
                campos.append('DEBE_HABER')
            saldo = dinero(h.get('valor_saldo')) if fuente == 'HA32' else None
            if fuente == 'HA32' and saldo != dinero(t.get('saldo_inicial')):
                campos.append('SALDO_INICIAL')
            if fuente != 'HA32' and h.get('valor_saldo') is not None:
                campos.append('SALDO_NO_APLICA')
        except ValueError:
            campos.append('IMPORTES_INCOMPLETOS_O_INVALIDOS')
        clacon = numas = numap = None
        if fuente != 'HA32':
            clacon, numas, numap = (texto(t.get(c)) for c in ('clacon', 'numas', 'numap'))
            original = t.get('campos_origen')
            if (not all((clacon, numas, numap)) or not isinstance(original, dict)
                    or any(texto(original.get(c.upper())) != texto(t.get(c))
                           for c in ('clacon', 'numas', 'numap', 'descon', 'numdo'))):
                campos.append('ATRIBUTOS_CONTABLES_INCOMPLETOS_O_DISTINTOS')
            if (texto(h.get('concepto')) != texto(t.get('descon'))
                    or texto(h.get('referencia')) != texto(t.get('numdo'))):
                campos.append('DESCRIPCION_REFERENCIA')
        if campos:
            errores.append(dict(linea_origen=linea, campos=campos))
            continue
        concepto = (texto(h.get('concepto')) or '').upper()
        sintetico = (any(x in concepto for x in ('PRUEBA SINTETICA', 'CONTRAPARTIDA SINTETICA', 'NO CONCILIAR'))
                     or (texto(h.get('referencia')) or '').upper() == 'S'
                     or (fecha_movimiento_independiente and 'PRUEBA' in concepto))
        filas.append(dict(linea_origen=linea, cuenta=cuenta, centro=centro,
                          clacon=clacon, numas=numas, numap=numap,
                          debe=str(debe), haber=str(haber),
                          saldo_inicial=str(saldo) if saldo is not None else None,
                          sintetico=sintetico))
        if fecha_movimiento_independiente:
            filas[-1]['fecha_movimiento'] = fecha_movimiento
    if errores:
        return bloqueado(fuente, archivo, 'DETALLE_NO_COINCIDE', errores=errores,
                         esperados=total, filas_coincidentes=len(filas))
    grupos = defaultdict(list)
    for f in filas:
        grupos[(f['cuenta'], f['centro'], f['clacon'], f.get('fecha_movimiento'))].append(f)
    salida = []
    for (cuenta, centro, clacon, fecha_movimiento), ff in sorted(grupos.items()):
        sinteticos = sum(f['sintetico'] for f in ff)
        debe = sum((dinero(f['debe']) for f in ff), Decimal(0))
        haber = sum((dinero(f['haber']) for f in ff), Decimal(0))
        # No agregar saldos de varias filas sin regla funcional.
        saldo = ff[0]['saldo_inicial'] if fuente == 'HA32' and len(ff) == 1 else None
        g = dict(cuenta=cuenta, centro=centro, clacon=clacon, fuente=fuente,
                 id_archivo=archivo, cantidad=len(ff), lineas_origen=[f['linea_origen'] for f in ff],
                 debe=None if sinteticos else str(debe), haber=None if sinteticos else str(haber),
                 saldo_inicial=None if sinteticos else saldo, sinteticos=sinteticos,
                 estado='BLOQUEADO_SINTETICO' if sinteticos else 'EVIDENCIA_INTERNA_NO_HOMOLOGADA',
                 certificado=False)
        if fecha_movimiento_independiente:
            g['fecha_movimiento'] = fecha_movimiento
        if fuente != 'HA32':
            g['movimientos'] = [{**{k: f[k] for k in ('linea_origen', 'numas', 'numap')},
                                 'debe': None if sinteticos else f['debe'],
                                 'haber': None if sinteticos else f['haber']} for f in ff]
        elif len(ff) > 1:
            g['estado_saldo'] = 'MULTIPLES_SALDOS_NO_AGREGADOS'
        salida.append(g)
    resultado = dict(fuente=fuente, id_archivo=archivo, fecha_contable=fecha,
                     checksum_sha256=huella, esperados=total, filas_coincidentes=len(filas),
                     estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA', grupos=salida, certificado=False)
    if incluir_filas:
        resultado['filas'] = filas
    return resultado


def leer_trazabilidad(cur, id_jornada, fecha, ids, *, incluir_filas=False,
                       fecha_movimiento_independiente=False):
    """Usa el cursor de la misma transaccion de solo lectura del cierre V67."""
    seleccion = {f: ids[f] for f in FUENTES if f in ids}
    if not seleccion:
        return {f: bloqueado(f, None, 'SIN_FUENTE_HOST_VALIDADA') for f in FUENTES}
    requeridas = {**META, **{FUENTES[f]: DETALLE | (SALDO if f == 'HA32' else CLASE) for f in seleccion}}
    cur.execute('''SELECT table_name, column_name FROM information_schema.columns
                   WHERE table_schema='public' AND table_name=ANY(%s)''', (list(requeridas),))
    presentes = defaultdict(set)
    for r in cur.fetchall():
        presentes[r['table_name']].add(r['column_name'])
    faltantes = {t: sorted(c-presentes[t]) for t, c in requeridas.items() if c-presentes[t]}
    salida = {}
    for fuente, tabla in FUENTES.items():
        archivo = seleccion.get(fuente)
        if archivo is None:
            salida[fuente] = bloqueado(fuente, None, 'SIN_FUENTE_HOST_VALIDADA')
            continue
        faltan = {t: c for t, c in faltantes.items() if t in META or t == tabla}
        if faltan:
            salida[fuente] = bloqueado(fuente, archivo, 'ESQUEMA_DETALLE_NO_DISPONIBLE', faltantes=faltan)
            continue
        cur.execute('''SELECT a.id_archivo,a.tipo_archivo,a.fecha_contable,a.estado AS estado_archivo,
                       i.estado AS estado_insumo,a.total_registros,a.correlation_id,a.checksum_sha256,
                       (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                        WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE') AS vigentes,
                       (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                        WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'
                          AND v.id_archivo=a.id_archivo) AS vigente_del_archivo
                       FROM public.con_archivo_carga a JOIN public.con_insumo_esperado i ON i.id_archivo=a.id_archivo
                       WHERE i.id_jornada=%s AND i.tipo_insumo=%s AND a.id_archivo=%s''',
                    (id_jornada, fuente, archivo))
        metas = cur.fetchall()
        if len(metas) != 1 or str(metas[0]['fecha_contable']) != str(fecha):
            salida[fuente] = bloqueado(fuente, archivo, 'FUENTE_NO_VALIDADA')
            continue
        # Columnas y tablas proceden exclusivamente de constantes del modulo.
        cur.execute('SELECT '+','.join(sorted(NORMAL))+' FROM public.con_host_resultado WHERE id_archivo=%s', (archivo,))
        normales = cur.fetchall()
        columnas = sorted((DETALLE - {'campos_origen'}) | (SALDO if fuente == 'HA32' else CLASE))
        if fuente != 'HA32':
            fecha_json = ", 'FECON',campos_origen->>'FECON'" if fecha_movimiento_independiente else ''
            columnas.append("jsonb_build_object('CLACON',campos_origen->>'CLACON',"
                            "'NUMAS',campos_origen->>'NUMAS','NUMAP',campos_origen->>'NUMAP',"
                            "'DESCON',campos_origen->>'DESCON','NUMDO',campos_origen->>'NUMDO'"
                            + fecha_json + ') AS campos_origen')
        elif fecha_movimiento_independiente:
            columnas.append("jsonb_build_object('FECONT',campos_origen->>'FECONT') AS campos_origen")
        cur.execute('SELECT '+','.join(columnas)+' FROM public.'+tabla+' WHERE id_archivo=%s', (archivo,))
        detalles = cur.fetchall()
        salida[fuente] = validar_fuente(fuente, metas[0], normales, detalles, incluir_filas=incluir_filas,
                                         fecha_movimiento_independiente=fecha_movimiento_independiente)
    return salida
