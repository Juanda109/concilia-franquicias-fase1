"""Arithmetic of internal formulas only. No source selection or approval."""
import ast,re
from decimal import Decimal, localcontext

def evaluar(formula, refs, valores):
    if not isinstance(formula,str) or not formula.startswith('='): return None
    expr=formula[1:].replace('$','')
    if not re.fullmatch(r'[A-Z0-9()+*\-]+',expr): return None
    if list(dict.fromkeys(re.findall(r'[A-Z]+[0-9]+',expr)))!=refs: return None
    if any(not isinstance(valores.get(c),Decimal) or not valores[c].is_finite() for c in refs): return None
    def ev(n):
        if isinstance(n,ast.Name): return valores[n.id]
        if isinstance(n,ast.Constant) and type(n.value) is int and n.value in (0,1): return Decimal(n.value)
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            v=ev(n.operand); return -v if isinstance(n.op,ast.USub) else v
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Sub,ast.Mult)):
            if isinstance(n.op,ast.Mult) and not any(isinstance(x,ast.Constant) or (isinstance(x,ast.UnaryOp) and isinstance(x.operand,ast.Constant)) for x in (n.left,n.right)): raise ValueError('Producto no autorizado')
            l,r=ev(n.left),ev(n.right)
            return l+r if isinstance(n.op,ast.Add) else l-r if isinstance(n.op,ast.Sub) else l*r
        raise ValueError('Formula no admitida')
    try:
        with localcontext() as ctx:
            ctx.prec=80
            return ev(ast.parse(expr,mode='eval').body)
    except (ValueError,KeyError,SyntaxError,ArithmeticError): return None
