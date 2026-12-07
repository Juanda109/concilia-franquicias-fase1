"""Non-operational, reproducible arithmetic previews with explicit operands."""
from decimal import localcontext
from hashlib import sha256
import json
from .monetary_evidence_inc035 import exact


def preview(franchise, host, adjustments=()):
    """Amounts must already be comparable; no source mapping is inferred."""
    f, h = exact(franchise), exact(host)
    items = []
    seen = set()
    for item in adjustments:
        ref = item['evidence_id']
        if not isinstance(ref, str) or not ref.strip() or ref in seen:
            raise ValueError('Referencia ausente o duplicada')
        seen.add(ref)
        items.append((ref, exact(item['amount'])))
    nums = [f, h] + [v for _, v in items]
    with localcontext() as ctx:
        ctx.prec = max(28, max(n.adjusted() for n in nums) - min(n.as_tuple().exponent for n in nums) + len(str(len(nums))) + 4)
        delta = f - h
        residual = delta - sum((v for _, v in items), exact(0))
    result = {'franchise': str(f), 'host': str(h), 'difference': str(delta),
              'residual': str(residual), 'adjustments': [{'evidence_id': k, 'amount': str(v)} for k,v in sorted(items)],
              'status': 'SIMULACION_ARITMETICA_NO_CERTIFICADA', 'certified': False}
    result['simulation_id'] = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result
