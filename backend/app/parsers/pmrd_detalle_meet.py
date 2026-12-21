"""MRLS7802: aggregate monetary detail without exposing card identifiers."""
import re
from datetime import datetime
from decimal import Decimal
from collections import defaultdict
import hashlib


def parse_detail(raw):
    rows=raw.splitlines()
    if not rows or any(len(x)!=133 for x in rows):
        raise ValueError('Longitud MRLS7802 invalida')
    lines=[x.replace(b'\x00',b' ').decode('ascii') for x in rows]
    dates={datetime.strptime(m,'%d-%m-%Y').date().isoformat() for line in lines for m in re.findall(r'CANJE ENVIADO DEL (\d{2}-\d{2}-\d{4})',line)}
    if len(dates)!=1 or not any('MRLS7802' in x for x in lines):
        raise ValueError('Encabezado o fecha invalida')
    groups=defaultdict(lambda: dict(cantidad=0, operaciones=Decimal(0), iva=Decimal(0), propinas=Decimal(0), total=Decimal(0), descuento=Decimal(0), intercambio=Decimal(0), lineas=[]))
    consumed=set()
    for i,line in enumerate(lines):
        m=re.match(r'^ [0-9]{2} (\d{6})\d+ ',line)
        if not m: continue
        if i+1>=len(lines): raise ValueError('Detalle incompleto')
        parts=lines[i+1].split()
        if len(parts)!=8 or not all(re.fullmatch(r'-?\d+(?:,\d{3})*(?:\.\d{2})?',x) for x in parts):
            raise ValueError('Continuacion monetaria invalida')
        vals=[Decimal(x.replace(',','')) for x in parts[2:]]
        tx=line[1:3]; g=groups[(m.group(1),tx)]
        g['cantidad']+=1; g['lineas'].append(i+1); consumed.add(i+1)
        for k,v in zip(('operaciones','iva','propinas','total','descuento','intercambio'),vals): g[k]+=v
    if not groups: raise ValueError('Sin detalle reconocido')
    # Reject orphan numeric continuations rather than silently dropping movements.
    for i,line in enumerate(lines):
        if i not in consumed and re.match(r'^\s{20,}\d+\s+\d+\.\d{2}\s+',line): raise ValueError('Continuacion sin operacion')
    return dict(reporte='MRLS7802',proceso='PMRD8000',estado='PROCESADO',fecha_canje=dates.pop(),sha256=hashlib.sha256(raw).hexdigest(),registros_fisicos=len(rows),layout_detalle='AGREGADO_BIN_TX',detalles=[dict(bin=b,tx=t,**{k:str(v) if isinstance(v,Decimal) else v for k,v in g.items()}) for (b,t),g in sorted(groups.items())])
