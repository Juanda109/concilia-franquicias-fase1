"""QA monetary calculation: explicit configured operands, never certification."""
from app.services.fase2.selector_monetario_host import seleccionar, numero
from app.services.fase2.clasificacion_franquicias_v39 import clasificar_cuenta


def calcular(parametros, filas, cuentas=()):
    result = seleccionar(parametros, filas, cuentas)
    for cuenta, fuentes in result.items():
        aplicables = [m for m in fuentes.values() if m['aplica']]
        for fuente, m in fuentes.items():
            m['franquicia'] = clasificar_cuenta(cuenta)
            if m['estado'] != 'PENDIENTE_REGLA_MONETARIA':
                continue
            p = m['parametro']
            campo = p.get('campo_monetario')
            # Multiple sources require a separately approved composition rule.
            if len(aplicables) != 1 or fuente == 'HA26':
                continue
            if fuente == 'HA32' and campo == 'SALDO_INICIAL':
                saldos = m['saldos_observados']
                valor = numero(saldos[0]) if len(saldos) == 1 else None
            elif fuente == 'HA22' and campo == 'NETO':
                valor = numero(m['neto_diagnostico'])
            else:
                continue
            if valor is None:
                m['estado'] = 'DATO_INCOMPLETO_O_AMBIGUO'
                continue
            m.update(importe=str(valor), valor_mostrado=str(valor), estado='IMPORTE_CONFIGURADO_NO_CERTIFICADO')
    return result


def comparar(fuentes, importe_franquicia):
    """Caller must supply an independently homologated franchise operand."""
    aplicables = [m for m in fuentes.values() if m['aplica']]
    valor = numero(importe_franquicia)
    if len(aplicables) != 1 or valor is None:
        return dict(estado='PENDIENTE_HOMOLOGACION', diferencia=None, certificado=False)
    host = numero(aplicables[0]['importe'])
    if host is None:
        return dict(estado='PENDIENTE_HOMOLOGACION', diferencia=None, certificado=False)
    return dict(estado='COMPARACION_NO_CERTIFICADA', diferencia=str(host-valor), certificado=False)
