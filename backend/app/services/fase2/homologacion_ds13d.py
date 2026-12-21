"""Read-only QA allocation by account and full observation. No CLACON."""
import re, unicodedata
from collections import defaultdict, Counter
from decimal import Decimal

def norm(v):
    s=unicodedata.normalize('NFKD',str(v or '').upper())
    s=''.join(c for c in s if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[A-Z0-9]+',s))

def analizar(movimientos, partidas):
    index=defaultdict(list)
    for p in partidas:
        c=norm(p.get('concepto'))
        if c: index[(str(p.get('cuenta')),c)].append(p['fila'])
    groups=defaultdict(list); pending=[]
    keys=Counter((m.get('id_archivo'),m.get('linea_origen')) for m in movimientos)
    for m in movimientos:
        k=(m.get('id_archivo'),m.get('linea_origen'))
        obs=norm(m.get('observ'))
        if m.get('estado')!='PENDIENTE_CLASIFICACION' or keys[k]!=1 or m.get('neto') is None:
            pending.append(dict(m,motivo='EVIDENCIA_NO_ELEGIBLE')); continue
        matches=index.get((str(m.get('nucta')),obs),[]) if obs else []
        if len(matches)!=1:
            pending.append(dict(m,motivo='AMBIGUO' if matches else 'SIN_COINCIDENCIA_EXACTA')); continue
        groups[(str(m['nucta']),matches[0])].append(m)
    out=[]
    for (cuenta,fila),ms in groups.items():
        out.append(dict(cuenta=cuenta,fila=fila,debe=str(sum((Decimal(m['debe']) for m in ms),Decimal(0))),haber=str(sum((Decimal(m['haber']) for m in ms),Decimal(0))),neto=str(sum((Decimal(m['neto']) for m in ms),Decimal(0))),movimientos=ms,estado='COINCIDENCIA_TEXTUAL_NO_HOMOLOGADA',certificado=False))
    return dict(partidas=out,pendientes=pending,certificado=False,imputados=0)

def consultar(resultado):
    from app.services.fase2.homologacion_ds13c import consultar as origen
    ds=resultado.get('homologacion_ds13c_qa') or origen(resultado)
    if 'movimientos' not in ds: return dict(estado='EVIDENCIA_NO_DISPONIBLE',certificado=False,imputados=0)
    return analizar(ds['movimientos'],resultado['plantilla_fix05']['partidas'])
