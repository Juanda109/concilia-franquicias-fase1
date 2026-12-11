"""Cálculo de origen Visa por concepto parametrizado. No asigna VSS global.
F73/G87: la columna B de TOTALES es cantidad en el contrato actual;
los importes monetarios son candidatos, no equivalencia literal aprobada.
F113: AS4, AV4 y SUM(tasa) por TII, documentados en Reglas_DEPO_Fase1_Fase2.
"""
from decimal import Decimal, InvalidOperation

VALE = '017-CANJE  UTILIZACION VISA VALE'
COMISION = '017-CJE REC VISA NAL VR COM EXIT TC BATC'
TII = '017-TASA INTERBAN TD-TC D.E. VISA TII INTER'


def tasa_as4(total, intercambio_2, tipo):
    """No sustituir por el primer intercambio ni convertir ausencia en cero."""
    try:
        if total is None or intercambio_2 is None or isinstance(total, (float, bool)) or isinstance(intercambio_2, (float, bool)):
            return None
        a, b = Decimal(str(total)), Decimal(str(intercambio_2))
        if not a.is_finite() or not b.is_finite():
            return None
        return (a - b) * (-1 if tipo == '26' else 1)
    except (InvalidOperation, ValueError, TypeError):
        return None


def _normal(texto):
    return ' '.join(str(texto or '').split())


def _sum(rows, field, null_field):
    values = []
    for row in rows:
        if row.get(null_field) != 0 or row.get(field) is None:
            return None
        value = row[field]
        if isinstance(value, (float, bool)):
            return None
        try:
            d = Decimal(str(value))
            if not d.is_finite():
                return None
            values.append(d)
        except (InvalidOperation, ValueError, TypeError):
            return None
    return str(sum(values, Decimal(0))) if values else None


def construir_origen_visa(*, canje, depo, ids_validos, cuentas_activas, inconsistencias=()):
    """Solo filas verificadas por construir_cierre, sin nueva consulta ni escrituras.
    cuentas_activas proviene del catálogo del backend; reglas separadas del universo.
    """
    reglas = (
        ('259095341', 'F73', VALE, ('CAET', 'CANT'), 'VL_TOTAL_VALE'),
        ('299095303', 'G87', COMISION, ('CAET', 'CANT'), 'COMISION_EXITOSA_CREDITO_ELECTRONICO'),
        ('299095888', 'F113', TII, ('DEPO',), 'TASA_AS4_AV4'),
    )
    out = []
    inconsistencias = set(inconsistencias)
    for cuenta, celda, concepto, fuentes, medida in reglas:
        if cuenta not in cuentas_activas:
            continue
        ids = {ids_validos[t] for t in fuentes if t in ids_validos}
        base = dict(cuenta=cuenta, celda=celda, concepto=concepto, medida=medida,
                    fuentes=list(fuentes), archivos=sorted(ids), registros=None,
                    valor_origen=None, intercambio_origen=None, cantidad_origen=None,
                    unidad='UNIDADES_ORIGEN_NO_HOMOLOGADAS', diferencia=None,
                    certificado=False, homologado=False, evidencia=[])
        if len(ids) != len(fuentes) or ids & inconsistencias:
            out.append({**base, 'estado':'FUENTE_INCOMPLETA_O_INCONSISTENTE'}); continue
        if celda == 'F113':
            rows = [r for r in depo if r['id_archivo'] in ids and r.get('tipo_movimiento') != '05' and _normal(r.get('concepto_tii')) == TII]
            # The DEPO AV classifier also needs valid origin inputs. No partial sums.
            if any(r.get('estado_tasa_as4') != 'VALIDADA_CON_PERSISTENCIA' for r in rows):
                out.append({**base,'estado':'TASA_AS4_INCOMPLETA_O_DISCREPANTE','registros':sum(r['cantidad'] for r in rows),
                            'evidencia':[{k:r.get(k) for k in ('id_archivo','tipo_movimiento','cod_oficina','amex_nacional','cantidad','valor_total_crudo','valor_intercambio_2_crudo','tasa_intercambio_cruda','tasa_intercambio_calculada_cruda','estado_tasa_as4')} for r in rows]}); continue
            val = _sum([{**r,'nulos_as4':0} for r in rows], 'tasa_intercambio_calculada_cruda','nulos_as4')
            base['intercambio_origen'] = val
            base['evidencia'] = [{k:r.get(k) for k in ('id_archivo','tipo_movimiento','cod_oficina','amex_nacional','cantidad','valor_total_crudo','valor_intercambio_2_crudo','tasa_intercambio_cruda','tasa_intercambio_calculada_cruda','estado_tasa_as4')} for r in rows]
        else:
            campo = 'cuenta' if celda == 'F73' else 'cuentas_comisiones'
            candidatos = [r for r in canje if r['id_archivo'] in ids and _normal(r.get(campo)) == _normal(concepto)]
            rows = [r for r in candidatos if r.get('cod_error') == '00' and str(r.get('tx','')).isdigit() and int(r['tx']) % 2 == 0 and (celda != 'G87' or r['tx'] == '02')]
            if len(rows) != len(candidatos):
                out.append({**base,'estado':'CLASIFICACION_INCONSISTENTE'}); continue
            val = _sum(rows, 'total_valor' if celda == 'F73' else 'total_comision', 'nulos_total' if celda == 'F73' else 'nulos_comision')
            base['valor_origen'] = val
            if celda == 'F73':
                base['intercambio_origen'] = _sum(rows, 'total_intercambio', 'nulos_interc')
            base['evidencia'] = [{k:r.get(k) for k in ('id_archivo','tipo_archivo','cuenta','cuentas_comisiones','tx','cod_error','cantidad','total_valor','total_intercambio','total_comision','primera_linea','ultima_linea')} for r in rows]
            # Keep exact decimal strings in the API, no binary floats in the frontend.
            for e in base['evidencia']:
                for k in ('total_valor','total_intercambio','total_comision'):
                    if e[k] is not None: e[k] = str(e[k])
        base['registros'] = sum(r['cantidad'] for r in rows)
        if celda != 'F113': base['cantidad_origen'] = base['registros']
        if not rows: estado = 'SIN_MOVIMIENTOS_CLASIFICADOS'
        elif val is None or (celda=='F73' and base['intercambio_origen'] is None): estado = 'IMPORTE_INCOMPLETO'
        else: estado = 'ORIGEN_CALCULADO_PENDIENTE_HOMOLOGACION'
        out.append({**base,'estado':estado})
    return out
