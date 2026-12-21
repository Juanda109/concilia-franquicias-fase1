"""Exact arithmetic on existing evidence only; never approve accounting rules."""
from decimal import Decimal, localcontext
import ast,re,copy

def resolver(grafo):
    g=copy.deepcopy(grafo)
    nodos={n['celda']:n for n in g['nodos']}
    if len(nodos)!=len(g['nodos']): raise ValueError('Nodos duplicados')
    nuevos=[]
    def valor(c,pila=()):
        if c in pila: return None
        n=nodos.get(c,{})
        v=n.get('valor_evidencia')
        if v is not None:
            if isinstance(v,(bool,float)): raise ValueError('Importe no exacto')
            d=Decimal(v)
            if not d.is_finite(): raise ValueError('Importe no finito')
            return d
        f=n.get('formula') or ''
        if not f.startswith('=') or not re.fullmatch(r'[A-Z0-9$()+*\-]+',f[1:]): return None
        expr=f[1:].replace('$','')
        refs=list(dict.fromkeys(re.findall(r'[A-Z]+[0-9]+',expr)))
        if not refs or refs!=n.get('dependencias',[]): return None
        vs={r:valor(r,pila+(c,)) for r in refs}
        if any(v is None for v in vs.values()): return None
        def ev(a):
            if isinstance(a,ast.Name): return vs[a.id]
            if isinstance(a,ast.Constant) and type(a.value) is int and a.value in (0,1): return Decimal(a.value)
            if isinstance(a,ast.UnaryOp) and isinstance(a.op,(ast.UAdd,ast.USub)): return ev(a.operand) if isinstance(a.op,ast.UAdd) else -ev(a.operand)
            if isinstance(a,ast.BinOp) and isinstance(a.op,(ast.Add,ast.Sub,ast.Mult)):
                l,r=ev(a.left),ev(a.right)
                if isinstance(a.op,ast.Mult) and not any((isinstance(k,ast.Constant) or (isinstance(k,ast.UnaryOp) and isinstance(k.operand,ast.Constant))) for k in (a.left,a.right)): raise ValueError('Producto no admitido')
                return l+r if isinstance(a.op,ast.Add) else l-r if isinstance(a.op,ast.Sub) else l*r
            raise ValueError('Formula no admitida')
        try:
            with localcontext() as ctx:
                ctx.prec=80
                v=ev(ast.parse(expr,mode='eval').body)
        except (SyntaxError,ValueError,KeyError): return None
        n['valor_evidencia']=format(v,'f'); n['estado']='CALCULADO_QA_NO_HOMOLOGADO'; n['certificado']=False; n['homologado']=False
        nuevos.append(dict(celda=c,formula=f,dependencias=refs,importe=format(v,'f')))
        return v
    for c in nodos: valor(c)
    return g,nuevos
