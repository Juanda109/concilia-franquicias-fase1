"""Projection only: no inferred account mapping or monetary approval."""
from copy import deepcopy
from app.services.fase2.carta_maestra_inc021 import preparar
from app.services.fase2.trazabilidad_pmd_fix07 import preparar as preparar_pmd


from app.services.fase2.redeban_maestra_inc68 import preparar as preparar_redeban


from app.services.fase2.visa_maestra_inc020 import preparar as preparar_visa

def integrar(base, cred, red, *, cruce_redeban=None, diagnostico_visa=None):
    out = deepcopy(base)
    jornada = out['id_jornada']
    for fuente in (cred, red):
        if fuente.get('id_jornada') != jornada or fuente.get('certificado') is not False:
            raise ValueError('Evidencia incompatible')
        if fuente.get('fecha_contable', out['fecha_contable']) != out['fecha_contable']:
            raise ValueError('Fecha incompatible')
    cuentas = {c['cuenta']: c for c in out['cuentas']}
    for c in cuentas.values():
        c['evidencia_origen_v12'] = []
    sin_cuenta = []
    def incorporar(fuente, filas, clave):
        for fila in filas:
            if fila.get('certificado') is True or fila.get('certificable') is True:
                raise ValueError('Evidencia certificada inesperada')
            cuenta = str(fila.get(clave) or '')
            evidencia = dict(fuente=fuente, certificado=False, homologado=False, detalle=deepcopy(fila))
            if cuenta in cuentas:
                cuentas[cuenta]['evidencia_origen_v12'].append(evidencia)
            else:
                sin_cuenta.append(evidencia)
    incorporar('CREDIBANCO', cred['filas'], 'cuenta')
    incorporar('VISA_V7', cred.get('visa_cuentas_origen_v7', []), 'cuenta')
    carta = preparar(cred.get('carta_monetaria', {}).get('inc021'), jornada, out['fecha_contable'])
    literales = carta.pop('reglas')
    destinos = {r['celda']: r for r in literales}
    anteriores = deepcopy(cred.get('carta_monetaria', {}).get('filas', []))
    for r in anteriores:
        nuevo = destinos.get(r.get('destino'))
        if nuevo:
            r['uso'] = ('REFERENCIA_HISTORICA_NO_SUMAR' if r.get('cuenta') == nuevo['cuenta'] and str(r.get('fila_referencia')) == str(nuevo['fila'])
                        else 'REFERENCIA_V6_CUENTA_O_FILA_DISTINTA_NO_SUMAR')
    incorporar('CARTA_V6', anteriores, 'cuenta')
    incorporar('CARTA_INC021', literales, 'cuenta')
    diag = red.get('diagnostico_pmd_inc59', {})
    if diag.get('id_jornada') != jornada or diag.get('certificado') is not False:
        raise ValueError('PMD incompatible')
    red64 = red.get('diagnostico_redeban_inc64')
    if red64 is not None:
        if red64.get('id_jornada') != jornada or red64.get('certificado') is not False:
            raise ValueError('INC64 incompatible')
        incorporar('REDEBAN_INC64', red64['detalle'], 'cuenta_contable')
    out['evidencia_v12'] = dict(certificado=False, pmd_niveles=deepcopy(diag['detalle_niveles']),
        redeban_estado='CATALOGO_VINCULADO' if red64 is not None else 'CATALOGO_REGLAS_NO_VINCULADO',
        carta_inc021=carta, sin_cuenta=sin_cuenta, pendientes=deepcopy(cred.get('pendientes_reales', [])))
    cruce = preparar_redeban(cruce_redeban, jornada, out['fecha_contable'])
    if cruce_redeban is not None:
        if red64 is None:
            if cruce['estado'] != 'CATALOGO_REGLAS_NO_VINCULADO':
                raise ValueError('INC68 sin INC64 vinculado')
        elif (cruce['version_catalogo'] != red64['version_catalogo'] or
              cruce['cantidad_filas_estructura'] != red64['cantidad_filas']):
            raise ValueError('Catalogo INC64/INC68 incompatible')
    out['evidencia_v12']['redeban_inc68'] = cruce
    if 'diagnostico_pmd_fix07' in red:
        pmd = preparar_pmd(red['diagnostico_pmd_fix07'], jornada, out['fecha_contable'])
        t = pmd.get('trazabilidad') if pmd else None
        if red64 is not None and (t is None or t['version_catalogo'] != red64['version_catalogo']
                                  or t['cantidad_reglas'] != red64['cantidad_filas']):
            raise ValueError('Catalogo PMD FIX07/INC64 incompatible')
        if red64 is None and t is not None:
            raise ValueError('Traza PMD sin catalogo INC64')
        out['evidencia_v12']['pmd_fix07'] = pmd
    out['evidencia_v12']['visa_inc020'] = preparar_visa(diagnostico_visa,jornada,out['fecha_contable'])
    if 'control_cobertura_canje' in cred:
        control_canje = deepcopy(cred['control_cobertura_canje'])
        if isinstance(control_canje, dict):
            identidad = dict(id_jornada=cred['id_jornada'], fecha_contable=cred.get('fecha_contable'))
            if any(k in control_canje and control_canje[k] != v for k,v in identidad.items()):
                raise ValueError('Identidad cobertura Canje incompatible')
            control_canje.update(identidad)
        out['evidencia_v12']['control_cobertura_canje'] = control_canje
    cobertura_depo = cred.get('control_cobertura_depo')
    if cobertura_depo is not None:
        out['evidencia_v12']['control_cobertura_depo'] = deepcopy(cobertura_depo)
    depo = cred.get('depo_inc021')
    if depo is not None:
        if (depo.get('id_jornada') != jornada or depo.get('fecha_contable') != str(out['fecha_contable'])
                or depo.get('certificado') is not False or any(r.get('certificado') is not False
                    or r.get('valor_contable') is not None for r in depo['reglas'])):
            raise ValueError('Evidencia DEPO INC021 incompatible')
        out['evidencia_v12']['depo_inc021'] = deepcopy(depo)
    return out
