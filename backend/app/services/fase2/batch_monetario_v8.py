"""Read-only batch controls. No implicit accounting homologation."""
from decimal import Decimal
from collections import defaultdict


def money(value):
    if value is None or isinstance(value, (bool, float)):
        raise ValueError('Operando monetario invalido')
    d = Decimal(value)
    if not d.is_finite():
        raise ValueError('Operando no finito')
    return d


def evaluar(reporte, resultado, estado):
    if reporte not in ('MRLS7801', 'MPLS5434', 'MPLS5435'):
        raise ValueError('Reporte no soportado')
    out = dict(reporte=reporte, homologado=False, diferencia=None, ajuste=None)
    if estado != 'PROCESADO' or resultado is None:
        return dict(out, estado='SIN_RESULTADO_VIGENTE')
    if resultado.get('reporte') != reporte:
        raise ValueError('Reporte inconsistente')
    detalles = resultado['detalles']
    if reporte == 'MRLS7801':
        totales = resultado['totales']
        if not totales or len({r['grupo'] for r in totales}) != len(totales):
            raise ValueError('Totales ausentes o duplicados')
        campos = ('total', 'descuento', 'intercambio', 'iva')
        sumas = {k: sum((money(r[k]) for r in totales), Decimal(0)) for k in campos}
        controles = [dict(grupo=r['grupo'], diferencia=money(r['total'])-money(r['descuento'])-money(r['intercambio'])) for r in totales]
        return dict(out, estado='CONTROL_CALCULADO', fecha_canje=resultado['fecha_canje'], totales=sumas, controles=controles, conceptos=[{k:r[k] for k in ('grupo','concepto','cantidad','total','descuento','intercambio','linea_origen')} for r in detalles], operaciones=sum(r['cantidad'] for r in detalles), compensado=None)
    grupos = defaultdict(lambda: dict(cantidad=0, importe=Decimal(0)))
    for r in detalles:
        g = grupos[r['codigo_incidencia']]
        g['cantidad'] += 1
        g['importe'] += abs(money(r['importe']))
    neto = None
    if reporte == 'MPLS5434' and detalles and set(grupos) <= {'05','06','25'}:
        neto = sum((g['importe'] * (1 if k == '05' else -1) for k,g in grupos.items()), Decimal(0))
    return dict(out, estado='CONTROL_CALCULADO', cantidad=len(detalles), bruto=sum((g['importe'] for g in grupos.values()), Decimal(0)), por_codigo=dict(grupos), neto_candidato_830=neto)


def diferencia_residual(original, ajustes):
    """Only explicitly approved, unique, non-incorporated adjustments."""
    if original is None:
        return None
    ids = set()
    total = Decimal(0)
    for a in ajustes:
        if a.get('homologado') is not True or a.get('incorporado') is not False or not a.get('id_evidencia') or a['id_evidencia'] in ids:
            raise ValueError('Ajuste no elegible o duplicado')
        ids.add(a['id_evidencia'])
        total += money(a['importe'])
    return money(original)-total
