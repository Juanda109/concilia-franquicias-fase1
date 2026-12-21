"""AUT04: literal totals from existing persisted Carta lines, no Excel."""
from decimal import Decimal, localcontext

VERSION = 'CARTA-AUT04-1'
FORMULAS = {'I40': '=SUM(SUMIF([1]CARTA!$B$1:$B$1048576,"0    T O T A L E S   A   F A V O R",[1]CARTA!$C$1:$C$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   F A V O R",[1]CARTA!$C$1:$C$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"1    T O T A L E S   A   F A V O R",[1]CARTA!$C$1:$C$1048576))', 'I90': '=SUM(SUMIF([1]CARTA!$B$1:$B$1048576,"0    T O T A L E S   A   C A R G O",[1]CARTA!$I$1:$I$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   C A R G O",[1]CARTA!$I$1:$I$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"1    T O T A L E S   A   C A R G O",[1]CARTA!$I$1:$I$1048576))', 'J40': '=+H40+I40', 'J90': '=+H90-I90', 'H40': '=+F42-G42+G38+G39+G40+G41', 'H90': '=+F98-G98'}


def calcular_totales(registros):
    from app.services.fase2.carta_inc021 import _importe, FAVOR, CARGO
    favor = tuple(p + FAVOR[5:] for p in ('0    ', '     ', '1    '))
    resultado = {}
    for celda, criterios, inicio, longitud, signo in (
        ('I40', favor, 43, 13, 56), ('I90', CARGO, 173, 15, 188)):
        filas = [r for r in registros if r['texto_original'][:34].casefold() in {x.casefold() for x in criterios}]
        valor = None
        estado = 'PENDIENTE_EVIDENCIA_LITERAL'
        if filas:
            try:
                with localcontext() as ctx:
                    ctx.prec = 64
                    valor = format(sum((_importe(r['texto_original'], inicio, longitud, signo) for r in filas), Decimal(0)), 'f')
                estado = 'CALCULADO_LITERAL_NO_HOMOLOGADO'
            except ValueError:
                estado = 'PENDIENTE_LAYOUT_LITERAL'
        resultado[celda] = dict(formula=FORMULAS[celda], valor=valor, estado=estado, lineas_origen=[r['linea_origen'] for r in filas], certificado=False)
    return dict(version=VERSION, reglas=resultado, certificado=False)


def validar_extension(ext):
    if ext is None:
        return None
    if ext.get('version') != VERSION or ext.get('certificado') is not False or set(ext['reglas']) != {'I40','I90'}:
        raise ValueError('Extension AUT04 incompatible')
    for c,r in ext['reglas'].items():
        if r.get('formula') != FORMULAS[c] or r.get('certificado') is not False:
            raise ValueError('Identidad AUT04 incompatible')
        ns=r['lineas_origen']
        if not isinstance(ns,list) or any(type(n) is not int or n<=0 for n in ns) or len(set(ns))!=len(ns):
            raise ValueError('Lineas AUT04 invalidas')
        if r['valor'] is not None:
            if not ns or r['estado']!='CALCULADO_LITERAL_NO_HOMOLOGADO' or not isinstance(r['valor'],str) or not Decimal(r['valor']).is_finite():
                raise ValueError('Importe AUT04 incompatible')
        elif r['estado'] not in ('PENDIENTE_EVIDENCIA_LITERAL','PENDIENTE_LAYOUT_LITERAL'):
            raise ValueError('Estado AUT04 incompatible')
    return ext


def controles(ext):
    reglas = (validar_extension(ext) or {'reglas':{}})['reglas']
    return {c: dict(formula=FORMULAS[c], valor=None, estado='PENDIENTE_SUBTOTAL_COMPLETO', dependencias=[h,i], valor_carta=reglas.get(i,{}).get('valor'), certificado=False) for c,h,i in [('J40','H40','I40'),('J90','H90','I90')]}
