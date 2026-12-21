"""Projection of approved V36 calculations; batch candidates never become adjustments."""
from decimal import Decimal


def construir(batch, maestro):
    if any(batch[k] != maestro[k] for k in ('id_jornada','fecha_contable')):
        raise ValueError('Jornadas incompatibles')
    if batch.get('certificado') is not False or maestro.get('certificado') is not False:
        raise ValueError('Contrato incompatible')
    cobertura = {str(x['cuenta']): x for x in maestro['cobertura_contable_host']}
    if len(cobertura) != len(maestro['cobertura_contable_host']) or set(cobertura) != {x['cuenta'] for x in batch['cuentas']}:
        raise ValueError('Catalogos incompatibles')
    cruces = maestro['cruces_monetarios_v36']['resultados']
    cuentas = []
    for b in batch['cuentas']:
        c = b['cuenta']; m = cobertura[c]
        reglas = [r for r in cruces if str(r.get('cuenta')) == c]
        fila = dict(b, franquicia=m.get('franquicia_relacionada'), descripcion=m.get('descripcion'), reglas=reglas,
                    valor_franquicia=None, fuente_host=None, estado='SIN_REGLA_MONETARIA_APROBADA', certificado=False)
        # Multiple concepts may overlap the same Host population. Do not aggregate them.
        if len(reglas) > 1:
            fila['estado']='MULTIPLES_REGLAS_REQUIEREN_AGREGACION'
        elif len(reglas)==1:
            r=reglas[0]; fila['estado']=r.get('estado','REGLA_INCOMPLETA')
            if r.get('estado') in ('COINCIDE_CALCULO','DIFERENCIA_CALCULO') and r.get('ids_origen') and r.get('ids_host'):
                f=Decimal(r['valor_franquicia']); h=Decimal(r['neto_host']); d=Decimal(r['diferencia'])
                if not all(x.is_finite() for x in (f,h,d)) or f-h!=d: raise ValueError('Cruce inconsistente')
                fila.update(valor_franquicia=str(f), fuente_host=r['fuente_host'], diferencia_original=str(d), diferencia_explicada='0', diferencia_residual=str(d), estado='CALCULO_NO_CERTIFICADO')
        fila['diagnostico']={'candidatos':len(b['candidatos']), 'ajustes_aplicados':0, 'motivo':'Las coincidencias batch no acreditan identidad contable.'}
        cuentas.append(fila)
    return dict(id_jornada=batch['id_jornada'],fecha_contable=batch['fecha_contable'],certificado=False,cuentas=cuentas,controles=batch['controles'])
