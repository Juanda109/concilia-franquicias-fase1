"""INC020: evidencia Visa/Host, sin homologar ni escribir en PostgreSQL."""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
import re

from app.services.fase2.trm_visa_inc017 import validar_trm
from app.services.fase2.integracion_vss_inc018 import integrar_vss
from app.services.fase2.trazabilidad_host_f2 import dinero

FUENTES = ('HA22', 'HA26', 'HA32')
CUENTAS_INC020 = ('259095341', '299095888', '299095303')
MAX_BYTES = 20 * 1024 * 1024
CAMPOS_VSS = ('reporte', 'pagina', 'moneda_liquidacion', 'moneda_compensacion',
              'fecha_reporte', 'concepto', 'valores', 'signos', 'texto_original', 'es_control')


class ConfiguracionVSS(ValueError):
    pass


def validar_meta_vss(id_jornada, fecha, filas):
    if len(filas) != 1:
        raise ValueError('VSS vigente ausente o ambiguo')
    a = filas[0]
    if (type(id_jornada) is not int or id_jornada <= 0 or type(a.get('id_jornada')) is not int
            or a.get('id_jornada') != id_jornada or str(a.get('fecha_contable')) != str(fecha)
            or str(a.get('fecha_archivo')) != str(fecha) or a.get('tipo_archivo') != 'VSS'
            or type(a.get('id_archivo')) is not int or a['id_archivo'] <= 0
            or a.get('estado_insumo') != 'PROCESADO' or a.get('estado_archivo') != 'PROCESADO'
            or type(a.get('vigentes')) is not int or type(a.get('vigente_del_archivo')) is not int
            or a.get('vigentes') != 1 or a.get('vigente_del_archivo') != 1
            or type(a.get('total_registros')) is not int or a['total_registros'] <= 0
            or not a.get('correlation_id')):
        raise ValueError('VSS identidad, vigencia o cobertura invalida')
    huella = str(a.get('checksum_sha256') or '').strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', huella):
        raise ValueError('Checksum VSS invalido')
    return {**a, 'checksum_sha256': huella}


def leer_original_vss(a, raiz):
    if not raiz:
        raise ConfiguracionVSS('Directorio autorizado no configurado')
    try:
        root = Path(raiz).resolve(strict=True)
    except (OSError, TypeError, ValueError) as exc:
        raise ConfiguracionVSS('Directorio autorizado no disponible') from exc
    if not root.is_dir():
        raise ConfiguracionVSS('Directorio autorizado invalido')
    try:
        ruta = Path(a['ruta_archivo']).resolve(strict=True)
        if not ruta.is_relative_to(root):
            raise PermissionError('Ruta fuera de almacenamiento')
        if not ruta.is_file():
            raise ValueError('Original VSS no disponible')
        with ruta.open('rb') as f:
            datos = f.read(MAX_BYTES + 1)
    except PermissionError:
        raise
    except (OSError, TypeError, KeyError) as exc:
        raise ValueError('Original VSS no disponible') from exc
    if len(datos) > MAX_BYTES or hashlib.sha256(datos).hexdigest() != a['checksum_sha256']:
        raise ValueError('Tamano o checksum VSS incompatible')
    return datos


def _indexar(filas, clave):
    resultado = {}
    for r in filas:
        n = r.get(clave)
        if type(n) is not int or n <= 0 or n in resultado:
            raise ValueError('Linea VSS invalida o duplicada')
        resultado[n] = r
    return resultado


def validar_detalle_vss(a, registros, persistidos):
    """Contraste literal F1, no prueba de paridad monetaria F2."""
    orig, pg = _indexar(registros, 'numero_linea'), _indexar(persistidos, 'linea_origen')
    if not orig or type(a['total_registros']) is not int or len(orig) != a['total_registros'] or orig.keys() != pg.keys():
        raise ValueError('Cobertura VSS original/detalle incompleta')
    for n, r in orig.items():
        p = pg[n]
        if (type(p.get('id_archivo')) is not int or p.get('id_archivo') != a['id_archivo'] or str(p.get('fecha_contable')) != str(a['fecha_contable'])
                or p.get('correlation_id') != a['correlation_id']):
            raise ValueError(f'Identidad VSS distinta en linea {n}')
        for campo in CAMPOS_VSS:
            v = r[campo.upper()]
            if campo == 'valores':
                # F1 serializa cada Decimal como texto JSONB, sin floats.
                v = [str(x) if x is not None else None for x in v]
            if campo not in p or type(p[campo]) is not type(v) or p[campo] != v:
                raise ValueError(f'Detalle VSS distinto en linea {n}: {campo}')
    return dict(estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA', id_archivo=a['id_archivo'],
                checksum_sha256=a['checksum_sha256'], filas_coincidentes=len(orig),
                certificado=False)


def confirmar_trm(id_jornada, fecha, estado):
    if (type(id_jornada) is not int or id_jornada <= 0 or type(estado.get('id_jornada')) is not int
            or estado.get('id_jornada') != id_jornada or str(estado.get('fecha_contable')) != str(fecha)):
        raise ValueError('Jornada TRM inconsistente')
    if estado.get('estado') == 'SIN_TRM_CONFIRMADA' and estado.get('trm') is None:
        return None
    trm = estado.get('trm')
    if (estado.get('estado') != 'TRM_CONFIRMADA' or not isinstance(trm, dict)
            or type(trm.get('version')) is not int or trm['version'] <= 0
            or type(trm.get('id_trm')) is not int or trm['id_trm'] <= 0
            or str(trm.get('fecha_referencia')) != str(fecha)):
        raise ValueError('Confirmacion TRM inconsistente')
    tasa = validar_trm(trm.get('trm_aplicada'))
    # No transportar usuario, justificacion o referencia libre al diagnostico.
    return dict(estado='TRM_CONFIRMADA', confirmada=True, id_jornada=id_jornada,
                id_trm=trm['id_trm'], version=trm['version'], fecha_referencia=str(fecha),
                trm_aplicada=str(tasa))


def catalogo_visa(catalogo, homologaciones):
    if set(catalogo) != set(homologaciones) or not set(CUENTAS_INC020) <= set(catalogo):
        raise ValueError('Catalogos Host incompatibles')
    salida = {}
    for cuenta, h in sorted(homologaciones.items()):
        fs = {x.strip() for x in str(h.get('franquicia_relacionada') or '').upper().split('|') if x.strip()}
        if 'VISA' not in fs:
            continue
        c = catalogo[cuenta]
        salida[cuenta] = dict(cuenta=cuenta, centro=c['centro'], regla_consulta=c['regla_consulta'],
                             franquicias=sorted(fs), compartida=len(fs)>1,
                             estado_homologacion=h.get('estado_homologacion'),
                             estado='PENDIENTE_SEGREGACION_FRANQUICIA' if len(fs)>1 else 'PENDIENTE_HOMOLOGACION',
                             diferencia_contable=None, certificado=False)
    if not set(CUENTAS_INC020) <= set(salida):
        raise ValueError('Catalogo Visa incompatible con INC020')
    return salida


def proyectar_host(e, cuentas):
    if e.get('certificado') is not False:
        raise ValueError('Trazabilidad Host incompatible')
    disponible = e['estado'] == 'HOST_DISPONIBLE'
    fuentes = {f: dict(archivos=[], cuentas={}, estado=e['estado']) for f in FUENTES}
    for f, r in e['fuentes'].items():
        if f not in fuentes:
            raise ValueError('Fuente Host incompatible')
        fuentes[f]['estado'] = r['estado']
        if r.get('id_archivo') is not None:
            fuentes[f]['archivos'] = [r['id_archivo']]
    if disponible:
        if set(e['fuentes']) != set(FUENTES):
            raise ValueError('Cobertura Host incompatible')
        for f, info in e['fuentes'].items():
            n = sum(r['fuente']==f for r in e['filas'])
            if (info['estado'] != 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA'
                    or n <= 0 or n != info.get('esperados') or n != info.get('filas_coincidentes')):
                raise ValueError('Cobertura Host incompleta')
    if not disponible and e['filas']:
        raise ValueError('Host incompleto con filas publicables')
    vistos = set()
    grupos = defaultdict(list)
    for r in e['filas']:
        f, c = r['fuente'], r['cuenta']
        clave = (f, r['id_archivo'], r['linea'])
        if (f not in fuentes or r['id_archivo'] not in fuentes[f]['archivos']
                or clave in vistos or str(r['fecha_contable']) != str(e['fecha_contable'])):
            raise ValueError('Linea Host incompatible o duplicada')
        vistos.add(clave)
        if c in cuentas:
            grupos[(f,c)].append(r)
    for (f,c), filas in grupos.items():
        # Se conservan lineas y dimensiones; nunca se suman clases, fechas,
        # centros, fuentes ni saldos sin regla de homologacion.
        sinteticos = any(r['sintetico'] for r in filas)
        evidencias = []
        for r in filas:
            evidencias.append(dict(linea=r['linea'], id_archivo=r['id_archivo'], centro=r['centro'],
                fecha_movimiento=r['fecha_movimiento'], clacon=r['clacon'],
                debe_host_no_atribuido_cop=None if sinteticos else str(dinero(r['debe'])),
                haber_host_no_atribuido_cop=None if sinteticos else str(dinero(r['haber'])),
                saldo_inicial_host_no_atribuido_cop=(str(dinero(r['saldo_inicial']))
                    if f=='HA32' and not sinteticos and r['saldo_inicial'] is not None else None),
                sintetico=r['sintetico']))
        fuentes[f]['cuentas'][c] = dict(movimientos=len(filas), debe_cop=None, haber_cop=None,
            neto_cop=None, estado='BLOQUEADO_SINTETICO' if sinteticos else cuentas[c]['estado'],
            uso='SALDO_SEPARADO_NO_AGREGAR' if f=='HA32' else 'HOST_NO_ATRIBUIDO_A_VISA',
            lineas=evidencias, certificado=False)
    cobertura = {f: dict(presentes=sorted(d['cuentas']),
                         ausentes=sorted(set(cuentas)-set(d['cuentas']))) for f,d in fuentes.items()}
    return dict(estado_host=e['estado'], host=fuentes, cobertura=cobertura,
                cobertura_host_completa=disponible, trazabilidad_host=e['fuentes'],
                cuentas_candidatas=list(cuentas.values()), certificado=False)


def leer_host_cursor(cur, id_jornada, fecha):
    from app.services.fase2.integracion_redeban_host_inc68 import _seleccionar_asociados, proyectar_trazabilidad
    from app.services.fase2.trazabilidad_host_f2 import leer_trazabilidad
    cur.execute('''SELECT i.tipo_insumo, i.estado AS estado_insumo, a.id_archivo,
                          a.estado AS estado_archivo, a.tipo_archivo
                   FROM public.con_insumo_esperado i
                   LEFT JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
                   WHERE i.id_jornada=%s AND i.tipo_insumo IN ('HA22','HA26','HA32')
                   ORDER BY i.tipo_insumo''', (id_jornada,))
    ids = _seleccionar_asociados(cur.fetchall())
    if ids is None:
        return dict(fecha_contable=fecha, filas=[], estado='HOST_PENDIENTE', fuentes={}, certificado=False)
    evidencia = leer_trazabilidad(cur, id_jornada, fecha, ids, incluir_filas=True,
                                  fecha_movimiento_independiente=True)
    return proyectar_trazabilidad(fecha, ids, evidencia)


def leer_vss_cursor(cur, id_jornada, fecha, raiz):
    from app.parsers.vss import VSSParser
    cur.execute('''SELECT j.id_jornada,j.fecha_contable,i.id_archivo,i.estado AS estado_insumo,
                          a.tipo_archivo,a.fecha_contable AS fecha_archivo,a.estado AS estado_archivo,
                          a.ruta_archivo,a.checksum_sha256,a.total_registros,a.correlation_id,
                          (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                           WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE') AS vigentes,
                          (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                           WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'
                             AND v.id_archivo=a.id_archivo) AS vigente_del_archivo
                   FROM public.con_jornada j JOIN public.con_insumo_esperado i
                     ON i.id_jornada=j.id_jornada AND i.tipo_insumo='VSS'
                   LEFT JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
                   WHERE j.id_jornada=%s''', (id_jornada,))
    a = validar_meta_vss(id_jornada, fecha, cur.fetchall())
    datos = leer_original_vss(a, raiz)
    # El parser F1 recibe exactamente los bytes ya verificados, no una
    # segunda lectura de la ruta mutable del almacenamiento.
    with TemporaryDirectory(prefix='concilia_vss_inc020_') as tmp:
        p = Path(tmp)/'vss.txt'
        p.write_bytes(datos)
        r = VSSParser().parse(p)
    if r.errors:
        raise ValueError('Parser VSS F1 reporta errores')
    cur.execute('''SELECT id_archivo,fecha_contable,linea_origen,correlation_id,
                          reporte,pagina,moneda_liquidacion,moneda_compensacion,fecha_reporte,
                          concepto,valores,signos,texto_original,es_control
                   FROM public.con_vss_detalle WHERE id_archivo=%s ORDER BY linea_origen''', (a['id_archivo'],))
    control = validar_detalle_vss(a, r.records, cur.fetchall())
    return control, datos.decode('utf-8-sig')


def _fecha_cursor(cur, id_jornada):
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError('Jornada invalida')
    cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s', (id_jornada,))
    j = cur.fetchone()
    if j is None:
        raise LookupError('Jornada inexistente')
    return j['fecha_contable']


def _catalogo():
    from app.services.catalogo_cuentas_host import cargar_cuentas_host
    from app.services.fase2.homologacion_franquicias import cargar_homologaciones
    return catalogo_visa(cargar_cuentas_host(), cargar_homologaciones())


def consultar_host_detalle(id_jornada):
    from app.repositories.database import connection
    from psycopg.rows import dict_row
    cuentas = _catalogo()
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        fecha = _fecha_cursor(cur, id_jornada)
        return proyectar_host(leer_host_cursor(cur,id_jornada,fecha),cuentas)


def consultar_contexto(id_jornada):
    """VSS, TRM y Host se leen en la misma instantanea PostgreSQL."""
    from app.repositories.database import connection
    from app.repositories.trm_visa_inc017 import consultar_trm_cursor
    from psycopg.rows import dict_row, tuple_row
    cuentas = _catalogo()
    with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        fecha = _fecha_cursor(cur,id_jornada)
        control, texto = leer_vss_cursor(cur,id_jornada,fecha,os.environ.get('CONCILIA_ARCHIVOS_ROOT'))
        with conn.cursor(row_factory=tuple_row) as tcur:
            trm = confirmar_trm(id_jornada,fecha,consultar_trm_cursor(tcur,id_jornada))
        host = proyectar_host(leer_host_cursor(cur,id_jornada,fecha),cuentas)
        from app.services.fase2.visa_ss_international_f2 import leer_ss_cursor
        ss = leer_ss_cursor(cur,id_jornada,fecha,os.environ.get('CONCILIA_ARCHIVOS_ROOT'),trm)
    return dict(id_jornada=id_jornada,fecha_contable=str(fecha),control_vss=control,
                contenido=texto,trm_confirmada=trm,host=host,international_ss=ss)


def construir_diagnostico(ctx):
    j, fecha, c, h = (ctx[k] for k in ('id_jornada','fecha_contable','control_vss','host'))
    if c.get('certificado') is not False or c.get('estado') != 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA' or h.get('certificado') is not False:
        raise ValueError('Evidencia no compatible')
    visa = integrar_vss(id_jornada=j,id_archivo=c['id_archivo'],fecha_contable=fecha,
                        contenido=ctx['contenido'],trm_confirmada=ctx['trm_confirmada'])
    if (visa['id_jornada'] != j or visa['id_archivo'] != c['id_archivo']
            or visa['fecha_contable'] != fecha or visa['certificado'] is not False):
        raise ValueError('Resultado VSS incompatible')
    hay_cuentas = any(d['cuentas'] for d in h['host'].values())
    resultado = {**h,'incremento':'INC020','id_jornada':j,'fecha_contable':fecha,
            'modo':'DIAGNOSTICO_SOLO_LECTURA',
            'estado':'PENDIENTE_HOMOLOGACION' if h['cobertura_host_completa'] and hay_cuentas else 'COBERTURA_HOST_VISA_INSUFICIENTE',
            'visa':dict(id_archivo=c['id_archivo'],fecha_reporte=visa['fecha_reporte'],
                        resumen_monetario=visa['resumen_monetario'],control_persistencia=c),
            'trm_estado':'TRM_CONFIRMADA' if ctx['trm_confirmada'] is not None else 'SIN_TRM_CONFIRMADA',
            'trm':ctx['trm_confirmada'],
            'diferencia_contable':None,'certificado':False,'conciliado_host':False,
            'homologado_contablemente':False}

    # Contrato aditivo: los importes y estados Host/VSS no se modifican.
    if 'international_ss' in ctx:
        from app.services.fase2.visa_ss_international_f2 import comparar_ss_vss
        ss = ctx['international_ss']
        resultado['international_ss'] = {**ss, 'control_vss': comparar_ss_vss(ss,visa,ctx['contenido'])}
    return resultado
