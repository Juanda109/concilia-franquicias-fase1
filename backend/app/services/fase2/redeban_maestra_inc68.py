"""Bridge INC68 -> V12/FIX05. Diagnostic only; no accounting authorizations."""
from copy import deepcopy

FUENTES = ('HA22', 'HA26', 'HA32')
ESTADOS = frozenset(('DIAGNOSTICO_NO_CERTIFICADO', 'HOST_PENDIENTE',
    'HOST_SIN_DETALLE', 'HOST_SIN_DETALLE_HISTORICO', 'HOST_TRAZABILIDAD_INCOMPLETA',
    'CATALOGO_REGLAS_NO_VINCULADO', 'SIN_DIAGNOSTICO_INC68'))
SIN_CATALOGO = frozenset(('CATALOGO_REGLAS_NO_VINCULADO', 'SIN_DIAGNOSTICO_INC68'))
IMPORTES = ('neto_redeban', 'neto_host', 'diferencia')


def _entero(v, minimo=0):
    if type(v) is not int or v < minimo:
        raise ValueError('Conteo o identificador INC68 invalido')
    return v


def _vacio(jornada, fecha, estado):
    return dict(id_jornada=jornada, fecha_contable=str(fecha), estado=estado,
                certificado=False, version_catalogo=None, cantidad_filas_estructura=None,
                diferencias_calculadas=0, host_ha32_excluido_de_suma=None,
                cuentas=[], trazabilidad_host={})


def preparar(cruce, jornada, fecha):
    """Validate and copy the diagnostic contract; do not accept monetary approvals."""
    _entero(jornada, 1)
    if cruce is None:
        return _vacio(jornada, fecha, 'SIN_DIAGNOSTICO_INC68')
    if (not isinstance(cruce, dict) or cruce.get('certificado') is not False
            or cruce.get('id_jornada') != jornada or cruce.get('fecha_contable') != str(fecha)
            or cruce.get('estado') not in ESTADOS or type(cruce.get('diferencias_calculadas')) is not int
            or cruce['diferencias_calculadas'] != 0):
        raise ValueError('Contrato INC68 incompatible o con diferencias autorizadas')
    estado = cruce['estado']
    cuentas, fuentes = cruce.get('cuentas'), cruce.get('trazabilidad_host')
    if not isinstance(cuentas, list) or not isinstance(fuentes, dict):
        raise ValueError('Cobertura INC68 invalida')
    version, cantidad = cruce.get('version_catalogo'), cruce.get('cantidad_filas_estructura')
    ha32 = cruce.get('host_ha32_excluido_de_suma')
    if estado in SIN_CATALOGO:
        if cuentas or fuentes or version is not None or cantidad is not None or ha32 is not None:
            raise ValueError('INC68 sin catalogo contiene resultados')
        return _vacio(jornada, fecha, estado)
    if not isinstance(version, str) or not version.strip():
        raise ValueError('Version INC64 ausente')
    _entero(cantidad)
    if estado == 'HOST_PENDIENTE':
        if fuentes:
            raise ValueError('Host pendiente con fuentes publicadas')
    elif set(fuentes) != set(FUENTES):
        raise ValueError('Cobertura de fuentes INC68 incompleta')
    if estado != 'DIAGNOSTICO_NO_CERTIFICADO' and (cuentas or ha32 is not None):
        raise ValueError('Host bloqueado con cuentas comparadas')
    if any(not isinstance(f, dict) for f in fuentes.values()):
        raise ValueError('Fuente INC68 invalida')
    if estado == 'DIAGNOSTICO_NO_CERTIFICADO':
        _entero(ha32)
        if not cuentas or any(f.get('estado') != 'PARIDAD_INTERNA_F1_NO_HOMOLOGADA' for f in fuentes.values()):
            raise ValueError('Comparacion sin cobertura Host')
        if fuentes['HA32'].get('filas_coincidentes') != ha32:
            raise ValueError('Cobertura HA32 incompatible')
    salida = _vacio(jornada, fecha, estado)
    salida.update(version_catalogo=version, cantidad_filas_estructura=cantidad,
                  host_ha32_excluido_de_suma=ha32)
    ids = set()
    for tipo, f in fuentes.items():
        if not isinstance(f, dict) or not isinstance(f.get('estado'), str):
            raise ValueError('Fuente INC68 invalida')
        archivo = _entero(f.get('id_archivo'), 1)
        if archivo in ids:
            raise ValueError('Archivo Host duplicado')
        ids.add(archivo)
        for k in ('esperados', 'normalizados', 'detalles', 'filas_coincidentes'):
            if k in f:
                _entero(f[k])
        salida['trazabilidad_host'][tipo] = {k: deepcopy(f[k]) for k in (
            'id_archivo', 'estado', 'esperados', 'normalizados', 'detalles',
            'filas_coincidentes', 'checksum_sha256') if k in f}
    vistas = set()
    for c in cuentas:
        if (not isinstance(c, dict) or c.get('certificado') is not False
                or c.get('fecha_jornada') != str(fecha) or not isinstance(c.get('cuenta'), str)
                or not c['cuenta'].isdigit() or c['cuenta'] in vistas
                or not isinstance(c.get('estado'), str) or c['estado'] == 'CONCILIACION_DIAGNOSTICA'
                or any(k not in c or c[k] is not None for k in IMPORTES)):
            raise ValueError('Cuenta INC68 incompatible o monetaria')
        vistas.add(c['cuenta'])
        for k, n in (('filas_redeban','cantidad_redeban'), ('filas_redeban_pendientes','cantidad_redeban_pendientes'), ('host_origen','cantidad_host')):
            if not isinstance(c.get(k), list) or len(c[k]) != _entero(c.get(n)):
                raise ValueError('Detalle INC68 incompleto')
        filas = c['filas_redeban'] + c['filas_redeban_pendientes']
        for n in filas:
            _entero(n, 1)
        if len(set(filas)) != len(filas):
            raise ValueError('Fila ESTRUCTURA repetida')
        origen = []
        for h in c['host_origen']:
            if (not isinstance(h, dict) or h.get('fuente') not in ('HA22','HA26')
                    or h.get('id_archivo') != fuentes[h['fuente']]['id_archivo']
                    or h.get('fecha_contable') != str(fecha)):
                raise ValueError('Origen Host INC68 incompatible')
            _entero(h.get('linea'), 1)
            origen.append({k: deepcopy(h.get(k)) for k in ('fuente','id_archivo','linea','fecha_contable','fecha_movimiento','clacon')})
        # Duplicate source lines may be evidence of a blocked account. Preserve them.
        z = {k: deepcopy(c[k]) for k in ('cuenta','fecha_jornada','estado','certificado',
            'filas_redeban','filas_redeban_pendientes','cantidad_redeban','cantidad_redeban_pendientes',
            'cantidad_host',*IMPORTES)}
        z.update(regla_fecha=c.get('regla_fecha'),host_origen=origen)
        salida['cuentas'].append(z)
    return salida


def obtener(reporte, jornada, fecha):
    """Reuse the already consulted PMD report. No sign/date/class approvals supplied."""
    if reporte.get('id_jornada') != jornada or reporte.get('certificado') is not False:
        raise ValueError('Reporte PMD incompatible')
    if str(reporte.get('fecha_contable', fecha)) != str(fecha):
        raise ValueError('Fecha PMD incompatible')
    diag = reporte.get('diagnostico_redeban_inc64')
    if diag is None:
        return _vacio(jornada, fecha, 'CATALOGO_REGLAS_NO_VINCULADO')
    from app.services.fase2.integracion_redeban_host_inc68 import diagnosticar_jornada
    resultado = diagnosticar_jornada(jornada, consultar_reporte=lambda _: reporte)
    resultado.update(version_catalogo=diag['version_catalogo'],
                     cantidad_filas_estructura=diag['cantidad_filas'])
    return preparar(resultado, jornada, fecha)


CABECERA = ['Cuenta','Regla fecha','Estado','Filas calculadas','Filas pendientes',
            'Cantidad Host','Neto Redeban','Neto Host','Diferencia','Certificado',
            'Jornada','Fecha contable','Version catalogo','Filas ESTRUCTURA','HA32 excluidas']
CABECERA_TRAZA = ['Tipo','Cuenta','Fuente','Archivo','Linea','Fecha jornada','Fecha movimiento',
                  'CLACON','Estado fuente','Esperados','Normalizados','Detalles','Coincidentes','SHA256']


def agregar_hojas(libro, modelo):
    m = preparar(modelo, modelo['id_jornada'], modelo['fecha_contable'])
    s = libro.create_sheet('REDEBAN INC68')
    s.append(CABECERA)
    s.append([None,None,m['estado'],None,None,None,None,None,None,'NO',
              m['id_jornada'],m['fecha_contable'],m['version_catalogo'],
              m['cantidad_filas_estructura'],m['host_ha32_excluido_de_suma']])
    for c in m['cuentas']:
        s.append([c['cuenta'],c['regla_fecha'],c['estado'],c['cantidad_redeban'],
                  c['cantidad_redeban_pendientes'],c['cantidad_host'],None,None,None,'NO'])
    t = libro.create_sheet('REDEBAN HOST TRAZA')
    t.append(CABECERA_TRAZA)
    t.append(['RESUMEN',None,None,None,None,m['fecha_contable'],None,None,m['estado']])
    for tipo, f in m['trazabilidad_host'].items():
        t.append(['FUENTE',None,tipo,f['id_archivo'],None,m['fecha_contable'],None,None,
                  f['estado'],*[f.get(k) for k in ('esperados','normalizados','detalles','filas_coincidentes','checksum_sha256')]])
    for c in m['cuentas']:
        for h in c['host_origen']:
            t.append(['MOVIMIENTO',c['cuenta'],h['fuente'],h['id_archivo'],h['linea'],
                      h['fecha_contable'],h['fecha_movimiento'],h['clacon']])
        for tipo, key in (('ESTRUCTURA_CALCULADA','filas_redeban'),('ESTRUCTURA_PENDIENTE','filas_redeban_pendientes')):
            for fila in c[key]:
                t.append([tipo,c['cuenta'],'PMD',None,fila,m['fecha_contable']])
    # Evidence is literal, never executable Excel formulas.
    for hoja in (s,t):
        for fila in hoja.iter_rows():
            for celda in fila:
                if isinstance(celda.value, str):
                    celda.data_type = 's'
    return s,t
