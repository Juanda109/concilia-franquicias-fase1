"""Explicit QA source selection; never writes accounting values."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation

def exact(v):
    if v is None or isinstance(v,(bool,float)): return None
    try:
        d=Decimal(v)
        return d if d.is_finite() else None
    except (InvalidOperation,TypeError,ValueError): return None

def integrar(r, calcular):
    p=r['plantilla_fix05']; g=deepcopy(p['dependencias_inc021']); d=p['depo_inc021']; nuevos=[]
    before=calcular(g)
    def same(x): return str(x.get('id_jornada'))==str(r['id_jornada']) and str(x.get('fecha_contable'))==str(r['fecha_contable'])
    if not same(g) or not same(d): raise ValueError('Jornada incompatible')
    c=d.get('control_cobertura_persistida') or {}; aid=d.get('id_archivo')
    coverage=r.get('homologacion_ds07_qa',{}).get('cobertura',[])
    authorized=[x for x in coverage if x.get('cuenta')=='196095001838' and x.get('tx_host')=='HA32' and x.get('tipo_consulta')=='SALDO']
    nodes=[n for n in g['nodos'] if n['celda']=='G100']
    rules=[x for x in d.get('reglas',[]) if x.get('celda')=='G100' and x.get('fuente_host')=='HA32']
    groups=[x for x in d.get('familias',{}).get('AB',{}).get('grupos',[]) if x.get('concepto')=='017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS']
    if len(nodes)==len(rules)==len(groups)==len(authorized)==1 and type(aid) is int and aid>0 and c.get('id_archivo')==aid and c.get('fecha_contable')==d['fecha_contable'] and c.get('completa') is True and c.get('td_compatible') is True and type(c.get('declarados')) is int and c['declarados']>0 and c['declarados']==c.get('registros_detalle')==c.get('registros_agregados') and not c.get('motivos'):
        n,q,a,h=nodes[0],rules[0],groups[0],authorized[0].get('host') or {}
        v=exact(q.get('valor_literal')); matches=[e for e in n.get('candidatos',[]) if e.get('fuente_host')=='HA32' and e.get('id_archivo')==aid and exact(e.get('valor'))==v and e.get('estado')=='EVIDENCIA_HOST_NO_HOMOLOGADA']
        if n.get('valor_evidencia') is None and n.get('estado')=='PENDIENTE_SELECCION_HOST_NO_SUMAR' and n.get('cuenta')==q.get('cuenta')=='196095001838' and n.get('formula')==q.get('formula')=="=VLOOKUP(C100,'[3]td cuadre'!$N$1:$O$1048576,2,0)" and q.get('concepto')==a['concepto'] and q.get('estado')=='EVIDENCIA_HOST_NO_HOMOLOGADA' and q.get('certificado') is False and q.get('valor_contable') is None and len(matches)==1 and v is not None and v>0 and v==exact(a.get('valor'))==exact(h.get('debe'))==exact(h.get('haber')):
            n['valor_evidencia']=str(v); n['estado']='SELECCION_QA_NO_HOMOLOGADA'; n['certificado']=False; n['homologado']=False
            nuevos.append(dict(celda='G100',importe=str(v),archivo=aid,fuente='DEPO',tx_host='HA32',certificado=False))
    return dict(nuevos=nuevos,antes=before,cierre=calcular(g),certificado=False,modo='ESCENARIO_QA_NO_OFICIAL')
