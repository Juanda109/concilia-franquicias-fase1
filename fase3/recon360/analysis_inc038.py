"""Deterministic explanation and non-operational rule proposals."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from .monetary_evidence_inc035 import exact


def explain(rows, direct_status, functional_status):
    counts = Counter(r['status'] for r in rows)
    return {'status':'PENDIENTE_COMPARABILIDAD', 'difference':None,
            'causes':[{'code':k,'count':v} for k,v in sorted(counts.items())],
            'direct_status':direct_status,'functional_status':functional_status,
            'certified':False}


def propose(rows):
    groups=sorted({(r['source_type'],r['field'],r['status']) for r in rows})
    return [{'proposal_id':sha256(json.dumps(g).encode()).hexdigest(), 'version':1,
             'source_type':g[0],'field':g[1],'reason':g[2], 'status':'PROPUESTA',
             'executable':False,'certified':False} for g in groups]


def simulate_difference(franchise, host, factor='1'):
    """Arithmetic preview only; never an approved accounting rule."""
    f,h,s=map(exact,(franchise,host,factor))
    if s not in (Decimal(1),Decimal(-1)): raise ValueError('Factor invalido')
    return {'difference':str(f-h*s),'status':'SIMULACION_NO_CERTIFICADA','certified':False}


def ai_summary(rows, client):
    # Only generic status counts; no amounts, accounts, file IDs or free text.
    counts=Counter(r['status'] for r in rows)
    return client.explain(json.dumps({'status_counts':dict(counts),'task':'Explain missing comparability conditions; do not infer amounts or rules.'},sort_keys=True))
