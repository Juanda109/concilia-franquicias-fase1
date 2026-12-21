"""QA evidence comparison; never overwrite franchise or official ledger values."""
from collections import Counter
from decimal import Decimal
from app.services.fase2.homologacion_ds13c import money

def construir(resultado):
    ds=resultado.get('homologacion_ds13c_qa',{})
    nodes={n['celda']:n for n in resultado['plantilla_fix05']['dependencias_inc021']['nodos']}
    movements=ds.get('movimientos',[])
    keys=Counter((m.get('id_archivo'),m.get('linea_origen')) for m in movements)
    bykey={(m.get('id_archivo'),m.get('linea_origen')):m for m in movements}
    candidates=ds.get('candidatos',[])
    counts=Counter(c.get('celda') for c in candidates)
    out=[]
    for c in candidates:
        key=(c.get('id_archivo'),c.get('linea_origen'))
        m=bykey.get(key,{})
        n=nodes.get(c.get('celda'),{})
        f=money(n.get('valor_evidencia')); h=money(m.get('debe')); credit=money(m.get('haber'))
        if counts[c.get('celda')]!=1 or keys[key]!=1 or m.get('estado')!='PENDIENTE_CLASIFICACION' or str(n.get('cuenta'))!=str(m.get('nucta')) or not m.get('observ') or f is None or h is None or credit!=Decimal(0) or h<=0 or f!=h or money(c.get('importe'))!=h:
            continue
        out.append(dict(celda=c['celda'],cuenta=n['cuenta'],franquicia=str(f),host=str(h),diferencia=str(f-h),id_archivo=key[0],linea_origen=key[1],estado='COINCIDENCIA_CANDIDATA_NO_HOMOLOGADA',certificado=False))
    return dict(contrastes=out,pendientes=len(movements),imputados=0,certificado=False)
