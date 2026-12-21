"""Puente Visa -> Maestra. Evidencias independientes; nunca asigna F/G.
No cambia INC020 HTTP ni los motores documentales. Una instantanea Visa de solo lectura.
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path
import os
import re

from app.services.fase2 import visa_host_inc020 as inc
from app.services.fase2 import trazabilidad_vss_fix08 as traza_vss
from app.services.fase2.integracion_vss_inc018 import integrar_vss, convertir_cop
from app.services.fase2.parser_vss_integral_inc018 import ErrorVSSIntegral
from app.services.fase2.visa_ss_international_f2 import leer_ss_cursor, comparar_ss_vss, resumir_ss
from app.services.fase2.trm_visa_inc017 import decimal_seguro, validar_trm

VALIDO = 'VSS_VALIDADO_DOCUMENTAL_NO_HOMOLOGADO'
PARIDAD = 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA'
ESTADOS_VSS = {VALIDO, 'VSS_PENDIENTE', 'VSS_BLOQUEADO_PERSISTENCIA', 'VSS_BLOQUEADO_DOCUMENTAL'}
ESTADOS_SS = {PARIDAD, 'SS_PENDIENTE', 'SS_BLOQUEADO'}
ESTADOS_HOST = {'HOST_DISPONIBLE', 'HOST_PENDIENTE', 'HOST_SIN_DETALLE', 'HOST_SIN_DETALLE_HISTORICO', 'HOST_TRAZABILIDAD_INCOMPLETA'}
MEDIDAS = ('credito','debito','bruto','neto')
VSS_MEDIDAS = ('liquidacion_neta_usd','interchange_neto_usd','clearing_ventas_cop','clearing_neto_cop','interchange_credito_usd','interchange_debito_usd')


def _exigir(cond, mensaje):
    if not cond: raise ValueError(mensaje)


def _id(v):
    return type(v) is int and v > 0


def _huella(v):
    return isinstance(v,str) and re.fullmatch(r'[0-9a-f]{64}',v) is not None


def _fecha(v):
    return date.fromisoformat(str(v)).isoformat()


def _decimal(v):
    return decimal_seguro(v,decimales=2)


def _sin_aprobacion(x):
    # Reject authorizations at any depth, including an injected accounting value.
    if isinstance(x,dict):
        for k,v in x.items():
            if k in ('certificado','certificable','homologado','homologado_contablemente','conciliado_host'):
                _exigir(v is False,'Visa: autorizacion inesperada')
            if k in ('diferencia_contable','valor_contable','valor_homologado','diferencia_original','diferencia_residual','diferencia_explicada'):
                _exigir(v is None,'Visa: importe contable no autorizado')
            _sin_aprobacion(v)
    elif isinstance(x,list):
        for v in x:_sin_aprobacion(v)


def _vacio(jornada,fecha,estado):
    return dict(id_jornada=jornada,fecha_contable=str(fecha),estado=estado,certificado=False,
                homologado_contablemente=False,conciliado_host=False,diferencia_contable=None,
                vss=None,international_ss=None,trm=None,trm_estado=None,host=None)


def _control_vss(estado,control=None,visa=None):
    return dict(estado=estado,control_persistencia=control,
                id_archivo=control['id_archivo'] if control else None,
                fecha_reporte=visa['fecha_reporte'] if visa else None,
                resumen_monetario=visa['resumen_monetario'] if visa else None,
                paridad_110_115=True if visa else None,certificado=False)


def construir(jornada,fecha,*,control_vss,contenido,estado_vss,trm,trm_estado,host,ss):
    """Reutiliza el motor VSS; si rechaza, SS/Host/TRM siguen visibles.
    El error de seguridad o de BD no se transforma en ausencia documental.
    """
    fecha=str(fecha)
    visa=None
    motivo=None
    if estado_vss==PARIDAD:
        try:
            visa=integrar_vss(id_jornada=jornada,id_archivo=control_vss['id_archivo'],
                              fecha_contable=fecha,contenido=contenido,trm_confirmada=trm)
        except ErrorVSSIntegral as exc:
            estado_vss='VSS_BLOQUEADO_DOCUMENTAL';motivo=str(exc)
        except (ValueError,ArithmeticError,TypeError) as exc:
            estado_vss='VSS_BLOQUEADO_DOCUMENTAL';motivo=type(exc).__name__
        else:
            estado_vss=VALIDO
    vss=_control_vss(estado_vss,control_vss,visa)
    vss['motivo']=motivo
    vss['cobertura_documental']=traza_vss.construir(control_vss,contenido,visa) if control_vss is not None else None
    ss=deepcopy(ss)
    ss['control_vss']=(comparar_ss_vss(ss,visa,contenido) if visa is not None else
        dict(estado='VSS_NO_VALIDADO',ftsre=None,fecha_reporte=None,importe_ss_usd=None,
             importe_vss_usd=None,diferencia_documental_usd=None,linea_ss=None,
             certificado=False,homologado_contablemente=False))
    m=_vacio(jornada,fecha,'DIAGNOSTICO_NO_CERTIFICADO')
    m.update(vss=vss,international_ss=ss,trm=trm,trm_estado=trm_estado,host=host)
    return preparar(m,jornada,fecha)


def _validar_trm(m,j,f):
    t=m['trm']; estado=m['trm_estado']
    if t is None:
        _exigir(estado in ('SIN_TRM_CONFIRMADA','TRM_BLOQUEADA'),'Estado TRM incompatible')
        return
    _exigir(estado=='TRM_CONFIRMADA' and t.get('estado')==estado and t.get('confirmada') is True
            and t.get('id_jornada')==j and t.get('fecha_referencia')==f
            and _id(t.get('id_trm')) and _id(t.get('version')),'Identidad TRM incompatible')
    validar_trm(t['trm_aplicada'])


def _validar_vss(v,t):
    _exigir(v['estado'] in ESTADOS_VSS and v.get('certificado') is False,'Estado VSS incompatible')
    c=v['control_persistencia']; r=v['resumen_monetario']
    traza_vss.validar(v)
    if v['estado'] in (VALIDO,'VSS_BLOQUEADO_DOCUMENTAL'):
        _exigir(c and c.get('estado')==PARIDAD and c.get('certificado') is False
                and _id(c.get('id_archivo')) and c['id_archivo']==v['id_archivo']
                and _id(c.get('filas_coincidentes')) and _huella(c.get('checksum_sha256')),'Control VSS incompatible')
    else:
        _exigir(c is None and v['id_archivo'] is None,'VSS sin persistencia validada')
    if v['estado']!=VALIDO:
        _exigir(r is None and v['fecha_reporte'] is None and v['paridad_110_115'] is None,'VSS bloqueado con importes')
        return
    _exigir(v['paridad_110_115'] is True and isinstance(v['fecha_reporte'],str) and bool(v['fecha_reporte']),'Identidad documental VSS incompatible')
    for k in VSS_MEDIDAS:_decimal(r[k])
    _exigir(_decimal(r['interchange_credito_usd'])-_decimal(r['interchange_debito_usd'])==_decimal(r['interchange_neto_usd']),'Interchange VSS incompatible')
    if t is None:
        _exigir(r['liquidacion_neta_cop'] is None and r['trm_aplicada'] is None and r['trm_version'] is None and r['estado_conversion']=='PENDIENTE_TRM_CONFIRMADA','VSS convertido sin TRM')
    else:
        _exigir(r['trm_aplicada']==t['trm_aplicada'] and r['trm_version']==t['version'] and r['estado_conversion']=='CONVERSION_DOCUMENTAL' and r['liquidacion_neta_cop']==convertir_cop(r['liquidacion_neta_usd'],t['trm_aplicada']),'Conversion VSS incompatible')


def _validar_ss(s,v,t,j,f):
    _exigir(s.get('id_jornada')==j and s.get('fecha_contable')==f and s.get('certificado') is False and s.get('homologado_contablemente') is False and s['estado'] in ESTADOS_SS,'Identidad SS incompatible')
    if s['estado']==PARIDAD:
        _exigir(_id(s.get('id_archivo')) and _huella(s.get('checksum_sha256')) and s.get('filas_coincidentes')==len(s['filas']),'Cobertura SS incompatible')
        # Revalidar mediante el mismo motor, sin una segunda lectura ni nuevas reglas.
        registros=[dict(numero_linea=r['linea_origen'],PAGINA=r['pagina'],FTSRE=r['ftsre'],MONEDA=r['moneda'],TIPO_MOVIMIENTO=r['naturaleza'],IMPORTE_NETO=r['importe_usd'],FECHA_VALOR=r['fecha_valor'],FECHA_PROCESAMIENTO=r['fecha_procesamiento']) for r in s['filas']]
        recalculado=resumir_ss(registros,id_jornada=j,fecha_contable=f,trm_confirmada=t)
        _exigir(all(s.get(k)==valor for k,valor in recalculado.items()),'Medidas SS incompatibles')
    else:
        _exigir(s['total_documental'] is None and s['grupos']==[] and s['filas']==[],'SS bloqueado con importes')
    c=s['control_vss']; _exigir(c.get('certificado') is False and c.get('homologado_contablemente') is False,'Control SS/VSS incompatible')
    campos=('importe_ss_usd','importe_vss_usd','diferencia_documental_usd','linea_ss')
    if v['estado']!=VALIDO:
        _exigir(c['estado']=='VSS_NO_VALIDADO' and all(c[k] is None for k in campos),'Comparacion sin VSS validado')
    elif c['estado'] in ('COINCIDE_DOCUMENTAL_NO_HOMOLOGADO','DIFERENCIA_DOCUMENTAL'):
        _exigir(s['estado']==PARIDAD,'Comparacion sin SS validado')
        candidatos=[r for r in s['filas'] if r['ftsre']==c['ftsre'] and r['moneda']=='USD' and r['fecha_valor']==r['fecha_procesamiento']==c['fecha_reporte']]
        _exigir(len(candidatos)==1 and candidatos[0]['linea_origen']==c['linea_ss'],'Correspondencia SS ambigua')
        r=candidatos[0]; a=_decimal(r['importe_usd'])*(1 if r['naturaleza']=='CR' else -1); b=_decimal(v['resumen_monetario']['liquidacion_neta_usd'])
        _exigir(_decimal(c['importe_ss_usd'])==a and _decimal(c['importe_vss_usd'])==b and _decimal(c['diferencia_documental_usd'])==a-b and (c['estado']=='COINCIDE_DOCUMENTAL_NO_HOMOLOGADO')==(a==b),'Diferencia documental incompatible')
    else:
        _exigir(c['estado'] in ('PENDIENTE_SS','SS_BLOQUEADO','FTSRE_VSS_NO_IDENTIFICADO','SS_SIN_CORRESPONDENCIA_DOCUMENTAL','SS_CORRESPONDENCIA_AMBIGUA') and all(c[k] is None for k in campos),'Control documental sin correspondencia incompatible')


def _validar_host(h):
    _exigir(h.get('certificado') is False and h['estado_host'] in ESTADOS_HOST,'Estado Host Visa incompatible')
    disponible=h['estado_host']=='HOST_DISPONIBLE'
    _exigir(h['cobertura_host_completa'] is disponible and set(h['host'])==set(inc.FUENTES),'Cobertura Host Visa incompatible')
    cs=h['cuentas_candidatas']; ids={c['cuenta'] for c in cs}
    _exigir(len(ids)==len(cs) and all(c.get('certificado') is False and 'VISA' in c['franquicias'] and c['compartida']==(len(c['franquicias'])>1) and c['estado']==('PENDIENTE_SEGREGACION_FRANQUICIA' if c['compartida'] else 'PENDIENTE_HOMOLOGACION') and c['diferencia_contable'] is None for c in cs),'Catalogo Visa incompatible')
    vistos=set()
    for f,fuente in h['host'].items():
        cuentas=fuente['cuentas']; archivos=fuente['archivos']
        _exigir(set(cuentas)<=ids and (disponible or not cuentas),'Host bloqueado con movimientos')
        _exigir(h['cobertura'][f]['presentes']==sorted(cuentas) and h['cobertura'][f]['ausentes']==sorted(ids-set(cuentas)),'Cobertura por cuenta incompatible')
        if disponible:
            tr=h['trazabilidad_host'][f]
            _exigir(tr['estado']==PARIDAD and archivos==[tr['id_archivo']] and _id(tr['filas_coincidentes']) and tr['filas_coincidentes']==tr['esperados'],'Traza Host incompatible')
        for cuenta,c in cuentas.items():
            _exigir(c.get('certificado') is False and all(c[k] is None for k in ('debe_cop','haber_cop','neto_cop')) and c['movimientos']==len(c['lineas']) and c['uso']==('SALDO_SEPARADO_NO_AGREGAR' if f=='HA32' else 'HOST_NO_ATRIBUIDO_A_VISA'),'Agregado Host no autorizado')
            for r in c['lineas']:
                clave=(f,r['id_archivo'],r['linea']); _exigir(r['id_archivo'] in archivos and _id(r['linea']) and clave not in vistos,'Linea Host duplicada o ajena');vistos.add(clave)
                _exigir(type(r['sintetico']) is bool,'Origen Host incompatible')
                for k in ('debe_host_no_atribuido_cop','haber_host_no_atribuido_cop','saldo_inicial_host_no_atribuido_cop'):
                    val=r[k]
                    if r['sintetico'] or (f!='HA32' and k.startswith('saldo')):_exigir(val is None,'Importe Host no autorizado')
                    elif val is not None:_exigir(isinstance(val,str) and Decimal(val).is_finite(),'Importe Host invalido')


def preparar(modelo,jornada,fecha):
    _exigir(_id(jornada),'Jornada Visa invalida'); fecha=_fecha(fecha)
    if modelo is None:return _vacio(jornada,fecha,'SIN_DIAGNOSTICO_INC020')
    m=deepcopy(modelo)
    _exigir(m.get('id_jornada')==jornada and m.get('fecha_contable')==fecha and m.get('certificado') is False and m.get('homologado_contablemente') is False and m.get('conciliado_host') is False and m['diferencia_contable'] is None,'Identidad Visa Maestra incompatible')
    _sin_aprobacion(m)
    if m['estado'] in ('SIN_DIAGNOSTICO_INC020','ALMACENAMIENTO_NO_CONFIGURADO'):
        _exigir(all(m[k] is None for k in ('vss','international_ss','trm','trm_estado','host')),'Visa no disponible con resultados')
        return m
    _exigir(m['estado']=='DIAGNOSTICO_NO_CERTIFICADO','Estado Visa Maestra incompatible')
    _validar_trm(m,jornada,fecha);_validar_vss(m['vss'],m['trm']);_validar_ss(m['international_ss'],m['vss'],m['trm'],jornada,fecha);_validar_host(m['host'])
    return m


def obtener(jornada,fecha):
    """No infiere una raiz desde PostgreSQL. Conserva el contrato HTTP INC020."""
    from app.services.fase2.almacenamiento_monetario_fix03 import raiz_autorizada
    raiz=raiz_autorizada()
    if not raiz or not Path(raiz).is_dir():return _vacio(jornada,fecha,'ALMACENAMIENTO_NO_CONFIGURADO')
    from app.repositories.database import connection
    from app.repositories.trm_visa_inc017 import consultar_trm_cursor
    from psycopg.rows import dict_row,tuple_row
    cuentas=inc._catalogo()
    with connection() as conn,conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        f=inc._fecha_cursor(cur,jornada)
        _exigir(str(f)==str(fecha),'Fecha Visa Maestra incompatible')
        with conn.cursor(row_factory=tuple_row) as tcur:
            estado=consultar_trm_cursor(tcur,jornada)
        try:trm=inc.confirmar_trm(jornada,f,estado)
        except (ValueError,TypeError,ArithmeticError):trm=None;trm_estado='TRM_BLOQUEADA'
        else:trm_estado='TRM_CONFIRMADA' if trm is not None else 'SIN_TRM_CONFIRMADA'
        host=inc.proyectar_host(inc.leer_host_cursor(cur,jornada,f),cuentas)
        ss=leer_ss_cursor(cur,jornada,f,raiz,trm)
        cur.execute("SELECT id_archivo FROM public.con_insumo_esperado WHERE id_jornada=%s AND tipo_insumo='VSS'",(jornada,))
        asociados=cur.fetchall();control=contenido=None
        if not asociados or (len(asociados)==1 and asociados[0]['id_archivo'] is None):estado_vss='VSS_PENDIENTE'
        else:
            try:control,contenido=inc.leer_vss_cursor(cur,jornada,f,raiz)
            except PermissionError:raise
            except inc.ConfiguracionVSS:raise
            except (ValueError,TypeError,ArithmeticError,OSError):estado_vss='VSS_BLOQUEADO_PERSISTENCIA'
            else:estado_vss=PARIDAD
        return construir(jornada,f,control_vss=control,contenido=contenido,estado_vss=estado_vss,trm=trm,trm_estado=trm_estado,host=host,ss=ss)


def agregar_hojas(libro,modelo):
    m=preparar(modelo,modelo['id_jornada'],modelo['fecha_contable'])
    v=m['vss'] or {};s=m['international_ss'] or {};t=m['trm'] or {};h=m['host'] or {};c=s.get('control_vss',{})
    a=libro.create_sheet('VISA INC020');a.append(['Componente','Estado','Medida','Valor exacto','Unidad','Archivo','Jornada','Fecha contable','Certificado'])
    def fila(f,e,k,val,u=None,archivo=None):a.append([f,e,k,val,u,archivo,m['id_jornada'],m['fecha_contable'],'NO'])
    fila('VISA',m['estado'],'Diferencia contable',None,'COP')
    fila('VSS',v.get('estado'),'Fecha reporte',v.get('fecha_reporte'),None,v.get('id_archivo'))
    fila('VSS',v.get('estado'),'Motivo',v.get('motivo'),None,v.get('id_archivo'))
    for k,val in (v.get('resumen_monetario') or {}).items():fila('VSS',v['estado'],k,val,'USD' if k.endswith('_usd') else 'COP' if k.endswith('_cop') else None,v['id_archivo'])
    for k,val in (v.get('control_persistencia') or {}).items():fila('VSS',v['estado'],k,val,None,v['id_archivo'])
    fila('TRM',m['trm_estado'],'Tasa aplicada',t.get('trm_aplicada'),'COP/USD')
    fila('TRM',m['trm_estado'],'Version',t.get('version'))
    fila('SS',s.get('estado'),'SHA256',s.get('checksum_sha256'),None,s.get('id_archivo'))
    for k,val in (s.get('total_documental') or {}).items():fila('SS',s['estado'],k,val,'USD' if k.endswith('_usd') else 'COP' if k.endswith('_cop') else None,s['id_archivo'])
    for k,val in c.items():fila('SS/VSS',c['estado'],k,val,'USD' if k.endswith('_usd') else None,s.get('id_archivo'))
    b=libro.create_sheet('VISA SS DETALLE');b.append(['Tipo','Archivo','FTSRE','Moneda','Fecha valor','Fecha proceso','Linea','Pagina','Naturaleza','Importe USD','Credito USD','Debito USD','Bruto USD','Neto USD','Credito COP','Debito COP','Bruto COP','Neto COP'])
    for r in s.get('filas',[]):b.append(['LINEA',s['id_archivo'],r['ftsre'],r['moneda'],r['fecha_valor'],r['fecha_procesamiento'],r['linea_origen'],r['pagina'],r['naturaleza'],r['importe_usd']])
    for r in s.get('grupos',[]):b.append(['GRUPO',s['id_archivo'],r['ftsre'],r['moneda'],r['fecha_valor'],r['fecha_procesamiento'],None,None,None,None,*[r[k+'_'+u] for u in ('usd','cop') for k in MEDIDAS]])
    d=libro.create_sheet('VISA HOST TRAZA');d.append(['Tipo','Fuente','Cuenta','Estado','Archivo','Linea','Fecha movimiento','Centro','CLACON','Debe no atribuido COP','Haber no atribuido COP','Saldo inicial separado COP','Sintetico','Esperados','Coincidentes','SHA256','Franquicias','Regla fecha'])
    d.append(['RESUMEN',None,None,h.get('estado_host')])
    for r in h.get('cuentas_candidatas',[]):d.append(['CUENTA',None,r['cuenta'],r['estado'],None,None,None,r['centro'],None,None,None,None,None,None,None,None,' | '.join(r['franquicias']),r['regla_consulta']])
    for f,z in h.get('trazabilidad_host',{}).items():d.append(['FUENTE',f,None,z['estado'],z.get('id_archivo'),None,None,None,None,None,None,None,None,z.get('esperados'),z.get('filas_coincidentes'),z.get('checksum_sha256')])
    for f,z in h.get('host',{}).items():
        for cuenta,x in z['cuentas'].items():
            for r in x['lineas']:d.append(['LINEA',f,cuenta,x['estado'],r['id_archivo'],r['linea'],r['fecha_movimiento'],r['centro'],r['clacon'],r['debe_host_no_atribuido_cop'],r['haber_host_no_atribuido_cop'],r['saldo_inicial_host_no_atribuido_cop'],r['sintetico']])
    e=libro.create_sheet('VSS COBERTURA');e.append(['Tipo','Archivo','SHA256','Reporte','Pagina','Linea documental','Control','Estado / valor','Unidad'])
    cobertura=v.get('cobertura_documental') or {}
    if cobertura:
        for k in ('filas_coincidentes','paginas_encontradas','paginas_con_identidad_incompleta','paginas_con_controles_incompletos','validacion_integral'):
            e.append(['RESUMEN',v['id_archivo'],cobertura['checksum_sha256'],None,None,None,k,cobertura[k],None])
        for p in cobertura['paginas']:
            prefijo=['PAGINA',v['id_archivo'],cobertura['checksum_sha256'],p['reporte'],p['pagina'],p['linea_cabecera']]
            for k in ('campos_ausentes','campos_contradictorios'):
                e.append([*prefijo,k,' | '.join(p[k]),None])
            for k, lineas in p['controles'].items():
                e.append([*prefijo,k,' | '.join(map(str,lineas)),'LINEAS_TEXTO_DOCUMENTAL'])
        for n in cobertura['netos_control']:
            e.append(['CONTROL_MONETARIO',v['id_archivo'],cobertura['checksum_sha256'],n['reporte'],n['pagina'],n['linea_origen'],'Liquidacion neta firmada',n['valor_firmado'],'USD'])
        venta=cobertura['ventas_control']
        if venta is not None:
            e.append(['CONTROL_MONETARIO',v['id_archivo'],cobertura['checksum_sha256'],'VSS-120',1,venta['linea_origen'],'Ventas firmadas',venta['valor_firmado'],'COP'])
        for p in cobertura['medidas_por_pagina']:
            for k in ('clearing_neto','credito_usd','debito_usd','neto_usd'):
                e.append(['MEDIDA',v['id_archivo'],cobertura['checksum_sha256'],'VSS-120',p['pagina'],p['linea_total'],k,p[k],p['moneda_clearing'] if k=='clearing_neto' else 'USD'])
    else:
        e.append(['RESUMEN',None,None,None,None,None,'Estado VSS',v.get('estado'),None])
    for hoja in (a,b,d,e):
        for row in hoja:
            for celda in row:
                if isinstance(celda.value,str):celda.data_type='s'
    return a,b,d
