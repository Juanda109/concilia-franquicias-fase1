"""Local deterministic reconciliation assistant; no LLM, writes or network."""
from collections import Counter

def analizar(data):
    cierre = data['cierre_monetario_qa']
    filas = cierre['filas']
    faltantes = Counter(c for r in filas for c in r['faltantes'])
    p = data['plantilla_fix05']
    fuentes = {k: p.get(k, {}).get('estado', 'SIN_ESTADO') for k in ('carta_inc021','redeban_inc68','visa_inc020','depo_inc021')}
    return dict(modo='REGLAS_LOCALES_NO_LLM', id_jornada=data['id_jornada'], fecha_contable=data['fecha_contable'], certificado=False, imputado=False,
                objetivos=len(filas), resueltos=sum(r['importe'] is not None for r in filas), fuentes=fuentes,
                prioridades=[dict(celda=c, objetivos_afectados=n) for c,n in sorted(faltantes.items(), key=lambda x:(-x[1],x[0]))[:20]],
                diferencia_final=next((r['importe'] for r in filas if r['celda']=='G211'),None))
