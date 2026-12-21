"""Aggregate comparison, never an accounting allocation."""
from decimal import Decimal
from app.services.fase2.batch_monetario_v8 import money

FIELDS = ('total', 'descuento', 'intercambio', 'iva')

def contrastar(rows, fecha=None):
    out = dict(reporte='MRLS7802', estado='SIN_EVIDENCIA', homologado=False,
               certificado=False, ajuste=None, diferencia=None, diferencias=None)
    pairs = [[r for r in rows if r[1] == name] for name in ('MRLS7801','MRLS7802')]
    if any(len(p)>1 for p in pairs):
        return dict(out, estado='AMBIGUO')
    if any(not p for p in pairs): return out
    a,b = (p[0] for p in pairs)
    out.update(id_evidencia=b[0], version=b[2], id_resumen=a[0], version_resumen=a[2])
    if any(r[3]!='PROCESADO' or not r[4] for r in (a,b)): return out
    s,d=a[4],b[4]
    if not s.get('fecha_canje') or s.get('fecha_canje')!=d.get('fecha_canje') or (fecha is not None and s['fecha_canje']!=str(fecha)):
        return dict(out, estado='FECHA_NO_VALIDADA')
    if s.get('reporte')!=a[1] or d.get('reporte')!=b[1]: raise ValueError('Reporte inconsistente')
    sr,dr,tot=s['detalles'],d['detalles'],s['totales']
    if not sr or not dr or not tot: return out
    if len({(x['bin'],x['tx']) for x in dr})!=len(dr) or len({x['grupo'] for x in tot})!=len(tot): return dict(out,estado='AMBIGUO')
    def count(items):
        if any(type(x['cantidad']) is not int or x['cantidad']<=0 for x in items): raise ValueError('Cantidad invalida')
        return sum(x['cantidad'] for x in items)
    def sums(items): return {k:sum((money(x[k]) for x in items),Decimal(0)) for k in FIELDS}
    ns,nd=count(sr),count(dr)
    st,dt=sums(tot),sums(dr)
    # Compare magnitudes only; preserve signed totals and never infer a sign rule.
    dif={k:str(abs(st[k])-abs(dt[k])) for k in FIELDS}
    ok=ns==nd and all(money(v)==0 for v in dif.values())
    return dict(out,estado='COINCIDE_MAGNITUD_AGREGADA' if ok else 'DIFERENCIA_AGREGADA', fecha_canje=s['fecha_canje'], operaciones_resumen=ns, operaciones_detalle=nd,diferencia_cantidad=ns-nd,totales_resumen={k:str(v) for k,v in st.items()},totales_detalle={k:str(v) for k,v in dt.items()},diferencias=dif, criterio='MAGNITUD_AGREGADA_NO_HOMOLOGADA', grupos_detalle=[{k:x[k] for k in ('bin','tx','cantidad',*FIELDS)} for x in dr])
