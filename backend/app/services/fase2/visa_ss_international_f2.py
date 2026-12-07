"""International SS: evidencia documental, sin homologacion ni escrituras.
Reutiliza el parser F1 y la TRM confirmada. No compara el neto global SS con VSS.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import re

from app.services.fase2.trm_visa_inc017 import decimal_seguro, validar_trm
from app.services.fase2.integracion_vss_inc018 import convertir_cop
from app.services.fase2.parser_vss_integral_inc018 import (
    validar_identidad_documental, MESES,
)

TIPO = 'VISA_SS_INTERNATIONAL'
CAMPOS = ('pagina', 'ftsre', 'nombre_entidad', 'moneda', 'importe_neto',
          'tipo_movimiento', 'fecha_valor', 'fecha_procesamiento')
SQL_META = '''SELECT j.id_jornada,j.fecha_contable,i.id_archivo,i.estado AS estado_insumo,
                      a.tipo_archivo,a.fecha_contable AS fecha_archivo,a.estado AS estado_archivo,
                      a.ruta_archivo,a.checksum_sha256,a.total_registros,a.correlation_id,
                      (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                       WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE') AS vigentes,
                      (SELECT COUNT(*) FROM public.con_insumo_archivo_version v
                       WHERE v.id_insumo_esperado=i.id_insumo_esperado AND v.estado_version='VIGENTE'
                         AND v.id_archivo=a.id_archivo) AS vigente_del_archivo
               FROM public.con_jornada j JOIN public.con_insumo_esperado i
                 ON i.id_jornada=j.id_jornada AND i.tipo_insumo='VISA_SS_INTERNATIONAL'
               LEFT JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo
               WHERE j.id_jornada=%s'''
SQL_DETALLE = '''SELECT id_archivo,fecha_contable,linea_origen,correlation_id,
                         pagina,ftsre,nombre_entidad,moneda,importe_neto,tipo_movimiento,
                         fecha_valor,fecha_procesamiento
                  FROM public.con_visa_ss_international_detalle
                  WHERE id_archivo=%s ORDER BY linea_origen'''


def _fecha(v):
    if type(v) is date:
        return v.isoformat()
    if not isinstance(v, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
        raise ValueError('Fecha SS invalida')
    return date.fromisoformat(v).isoformat()


def _importe(v):
    d = decimal_seguro(v, decimales=2)
    if d <= 0 or d >= Decimal('1e18'):
        raise ValueError('Importe SS fuera de rango')
    return d


def _indexar(filas, clave):
    out = {}
    for f in filas:
        n = f.get(clave)
        if type(n) is not int or n <= 0 or n in out:
            raise ValueError('Linea SS invalida o duplicada')
        out[n] = f
    return out


def validar_meta_ss(id_jornada, fecha, filas):
    # El mismo contrato de vigencia que VSS; la identidad del tipo es SS.
    from app.services.fase2.visa_host_inc020 import validar_meta_vss
    if len(filas) != 1 or filas[0].get('tipo_archivo') != TIPO:
        raise ValueError('SS vigente ausente o ambiguo')
    a = validar_meta_vss(id_jornada, fecha, [{**filas[0], 'tipo_archivo': 'VSS'}])
    return {**a, 'tipo_archivo': TIPO}


def validar_detalle_ss(a, registros, persistidos):
    orig, pg = _indexar(registros, 'numero_linea'), _indexar(persistidos, 'linea_origen')
    if not orig or type(a['total_registros']) is not int or len(orig) != a['total_registros'] or orig.keys() != pg.keys():
        raise ValueError('Cobertura SS original/detalle incompleta')
    for n, r in orig.items():
        p = pg[n]
        if (type(p.get('id_archivo')) is not int or p.get('id_archivo') != a['id_archivo'] or _fecha(p.get('fecha_contable')) != _fecha(a['fecha_contable'])
                or p.get('correlation_id') != a['correlation_id']):
            raise ValueError('Identidad SS distinta')
        for k in CAMPOS:
            v, w = r[k.upper()], p[k]
            if k == 'importe_neto':
                v, w = _importe(v), _importe(w)
            elif k in ('fecha_valor','fecha_procesamiento'):
                v, w = _fecha(v), _fecha(w)
            if v != w:
                raise ValueError('Detalle SS distinto: '+k)
    return dict(estado='PARIDAD_INTERNA_F1_NO_HOMOLOGADA', id_archivo=a['id_archivo'],
                checksum_sha256=a['checksum_sha256'], filas_coincidentes=len(orig), certificado=False)


def _medidas(filas):
    cr = sum((_importe(r['importe_usd']) for r in filas if r['naturaleza']=='CR'), Decimal('0.00'))
    db = sum((_importe(r['importe_usd']) for r in filas if r['naturaleza']=='DB'), Decimal('0.00'))
    return dict(registros=len(filas), credito_usd=str(cr), debito_usd=str(db),
                bruto_usd=str(cr+db), neto_usd=str(cr-db))


def resumir_ss(registros, *, id_jornada, fecha_contable, trm_confirmada=None):
    """Preserva las dimensiones originales y usa Decimal, nunca floats."""
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError('Jornada SS invalida')
    fecha = _fecha(fecha_contable)
    filas = []
    grupos = defaultdict(list)
    for n, r in sorted(_indexar(registros, 'numero_linea').items()):
        ftsre = r['FTSRE']
        if not isinstance(ftsre,str) or not re.fullmatch(r'\d{10}',ftsre):
            raise ValueError('FTSRE invalido')
        if r['MONEDA']!='USD' or r['TIPO_MOVIMIENTO'] not in ('CR','DB'):
            raise ValueError('Moneda o naturaleza SS invalida')
        pagina = r['PAGINA']
        if type(pagina) is not int or pagina <= 0 or (n-1)//100000+1 != pagina:
            raise ValueError('Pagina SS incompatible con linea')
        valor, proceso = _fecha(r['FECHA_VALOR']), _fecha(r['FECHA_PROCESAMIENTO'])
        fila = dict(linea_origen=n,pagina=pagina,ftsre=ftsre,moneda='USD',
                    naturaleza=r['TIPO_MOVIMIENTO'],importe_usd=str(_importe(r['IMPORTE_NETO'])),
                    fecha_valor=valor,fecha_procesamiento=proceso)
        filas.append(fila)
        grupos[(ftsre,'USD',valor,proceso)].append(fila)
    if not filas:
        raise ValueError('SS sin registros')
    tasa = None
    if trm_confirmada is not None:
        t = trm_confirmada
        if (t.get('estado')!='TRM_CONFIRMADA' or t.get('confirmada') is not True
                or type(t.get('id_jornada')) is not int or t.get('id_jornada')!=id_jornada or _fecha(t.get('fecha_referencia'))!=fecha
                or type(t.get('version')) is not int or t['version']<=0):
            raise ValueError('TRM SS no confirmada para la jornada')
        tasa = validar_trm(t['trm_aplicada'])
    def convertir(m):
        # Conversion de cada medida documental, no una imputacion contable.
        return {**m, **{k.replace('_usd','_cop'): convertir_cop(v,tasa) if tasa is not None else None
                        for k,v in m.items() if k.endswith('_usd')}}
    return dict(id_jornada=id_jornada,fecha_contable=fecha,moneda='USD',
                filas=filas, grupos=[dict(ftsre=k[0],moneda=k[1],fecha_valor=k[2],fecha_procesamiento=k[3],
                                         **convertir(_medidas(v))) for k,v in sorted(grupos.items())],
                total_documental=convertir(_medidas(filas)),
                fechas_procesamiento=sorted({r['fecha_procesamiento'] for r in filas}),
                fechas_valor=sorted({r['fecha_valor'] for r in filas}),
                estado_conversion='CONVERSION_DOCUMENTAL_TRM_JORNADA' if tasa is not None else 'PENDIENTE_TRM_CONFIRMADA',
                trm_aplicada=str(tasa) if tasa is not None else None,
                trm_version=trm_confirmada['version'] if tasa is not None else None,
                certificado=False, homologado_contablemente=False)


def comparar_ss_vss(ss, visa, contenido):
    """Solo una fila inequívoca del mismo FTSRE, fecha y moneda.
    Exige VSS integral validado; no usa el neto global SS.
    """
    base = dict(estado='PENDIENTE_SS',ftsre=None,fecha_reporte=None,
                importe_ss_usd=None,importe_vss_usd=None,diferencia_documental_usd=None,
                linea_ss=None,certificado=False,homologado_contablemente=False)
    if ss.get('estado')!='PARIDAD_INTERNA_F1_NO_HOMOLOGADA':
        return {**base,'estado':'SS_BLOQUEADO' if ss.get('estado')=='SS_BLOQUEADO' else 'PENDIENTE_SS'}
    if (ss.get('certificado') is not False or visa.get('certificado') is not False
            or ss.get('id_jornada')!=visa.get('id_jornada')
            or ss.get('fecha_contable')!=visa.get('fecha_contable')
            or visa.get('paridad_110_115') is not True):
        raise ValueError('Evidencias SS/VSS incompatibles')
    fecha = validar_identidad_documental(contenido)
    if fecha!=visa.get('fecha_reporte'):
        raise ValueError('Fecha VSS incompatible')
    f = date(2000+int(fecha[5:]),MESES[fecha[2:5]],int(fecha[:2])).isoformat()
    ids = set(re.findall(r'^\s*FUNDS XFER ENTITY:\s*(\d{10})(?=\s|$)',contenido,re.M))
    if len(ids)!=1:
        return {**base,'estado':'FTSRE_VSS_NO_IDENTIFICADO','fecha_reporte':f}
    ftsre = ids.pop()
    base.update(ftsre=ftsre,fecha_reporte=f)
    candidatos = [r for r in ss['filas'] if r['ftsre']==ftsre and r['moneda']=='USD'
                  and r['fecha_procesamiento']==f and r['fecha_valor']==f]
    if len(candidatos)!=1:
        return {**base,'estado':'SS_SIN_CORRESPONDENCIA_DOCUMENTAL' if not candidatos else 'SS_CORRESPONDENCIA_AMBIGUA'}
    r = candidatos[0]
    importe = _importe(r['importe_usd']) * (1 if r['naturaleza']=='CR' else -1)
    vss = decimal_seguro(visa['resumen_monetario']['liquidacion_neta_usd'],decimales=2)
    dif = importe-vss
    return {**base,'estado':'COINCIDE_DOCUMENTAL_NO_HOMOLOGADO' if dif==0 else 'DIFERENCIA_DOCUMENTAL',
            'importe_ss_usd':str(importe),'importe_vss_usd':str(vss),
            'diferencia_documental_usd':str(dif),'linea_ss':r['linea_origen']}


def leer_ss_cursor(cur,id_jornada,fecha,raiz,trm_confirmada=None):
    from app.parsers.visa_ss_international import VisaSSInternationalParser
    from app.services.fase2.visa_host_inc020 import leer_original_vss
    cur.execute(SQL_META,(id_jornada,))
    filas = cur.fetchall()
    base = dict(id_jornada=id_jornada,fecha_contable=_fecha(fecha),id_archivo=None,
                estado='SS_PENDIENTE',certificado=False,homologado_contablemente=False,
                total_documental=None,grupos=[],filas=[])
    if not filas or (len(filas)==1 and filas[0].get('id_archivo') is None):
        return base
    etapa = 'METADATOS'
    try:
        a = validar_meta_ss(id_jornada,fecha,filas)
        base['id_archivo'] = a['id_archivo']
        etapa = 'ORIGINAL'
        datos = leer_original_vss(a,raiz)
        etapa = 'PARSER'
        with TemporaryDirectory(prefix='concilia_ss_') as tmp:
            p = Path(tmp)/'original.pdf'
            p.write_bytes(datos)
            resultado = VisaSSInternationalParser().parse(p)
        if resultado.errors:
            raise ValueError('Parser SS F1 reporta errores')
        etapa = 'DETALLE'
        cur.execute(SQL_DETALLE,(a['id_archivo'],))
        control = validar_detalle_ss(a,resultado.records,cur.fetchall())
        etapa = 'RESUMEN'
        resumen = resumir_ss(resultado.records,id_jornada=id_jornada,fecha_contable=fecha,
                             trm_confirmada=trm_confirmada)
        return {**resumen,**control}
    except PermissionError:
        # No degradar una violacion de raiz a ausencia de datos.
        raise
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
        return {**base,'estado':'SS_BLOQUEADO','motivo_etapa':etapa,'motivo_tipo':type(exc).__name__}


def consultar_ss(id_jornada):
    """Evidencia independiente, incluso cuando VSS es rechazado."""
    from app.repositories.database import connection
    from app.repositories.trm_visa_inc017 import consultar_trm_cursor
    from app.services.fase2.visa_host_inc020 import _fecha_cursor, confirmar_trm
    from psycopg.rows import dict_row,tuple_row
    with connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        fecha = _fecha_cursor(cur,id_jornada)
        with conn.cursor(row_factory=tuple_row) as tcur:
            trm = confirmar_trm(id_jornada,fecha,consultar_trm_cursor(tcur,id_jornada))
        return leer_ss_cursor(cur,id_jornada,fecha,os.environ.get('CONCILIA_ARCHIVOS_ROOT'),trm)
