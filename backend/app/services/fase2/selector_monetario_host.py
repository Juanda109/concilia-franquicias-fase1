"""Diagnostic selector; no accounting approval or automatic cross-source sum."""
from decimal import Decimal, InvalidOperation
from app.services.fase2.centro_host_lectura import normalizar_centro_host
FUENTES=('HA22','HA26','HA32')

def numero(v):
    if v is None or isinstance(v,(bool,float)): return None
    try: n=Decimal(str(v))
    except (InvalidOperation,ValueError,TypeError): return None
    return n if n.is_finite() else None

def seleccionar(parametros, filas, cuentas=()):
    index={}
    for p in parametros:
        k=(p['cuenta'],p['tx_host'])
        if k in index: raise ValueError('Multiples centros o reglas: requiere resolucion explicita')
        index[k]=p
    result={}
    for c in sorted(set(cuentas)|{k[0] for k in index}):
        result[c]={}
        for f in FUENTES:
            p=index.get((c,f)); configured=any(k[0]==c for k in index)
            state='SIN_EVIDENCIA' if p else 'NO_APLICA' if configured else 'SIN_PARAMETRIZACION'
            result[c][f]=dict(estado=state,aplica=bool(p),cantidad=0,importe=None,valor_mostrado='0.00' if state=='NO_APLICA' else None,parametro=p,certificado=False)
    groups={}; seen=set()
    for r in filas:
        k=(str(r['cuenta']).strip(),str(r['tx_host']).strip()); p=index.get(k)
        if not p or normalizar_centro_host(r['centro'])!=p['centro']: continue
        if r['id_host_resultado'] in seen: continue
        seen.add(r['id_host_resultado']); groups.setdefault(k,[]).append(r)
    for (c,f), rr in groups.items():
        out=result[c][f]; p=index[c,f]; out['cantidad']=len(rr)
        out['ids_host']=[r['id_host_resultado'] for r in rr]
        out['estado']='PENDIENTE_REGLA_MONETARIA'
        out['saldos_observados']=[str(r['valor_saldo']) if r['valor_saldo'] is not None else None for r in rr]
        # No approved date/reference/provenance contract in this increment.
        # Even a configured field does not authorize a monetary comparison.
        ds=[numero(r['valor_debe']) for r in rr]; hs=[numero(r['valor_haber']) for r in rr]
        out['neto_diagnostico']=str(sum(ds)-sum(hs)) if all(v is not None for v in ds+hs) else None
    return result
