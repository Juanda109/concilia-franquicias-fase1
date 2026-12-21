"""Incremento 37: evaluación controlada de fórmulas verificadas de Plantilla Maestra.
No infiere correspondencias, no modifica base de datos y no certifica conciliación.
"""
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass
from typing import Mapping, Sequence

class InsumoPendiente(ValueError):
    pass

@dataclass(frozen=True)
class ResultadoRegla:
    regla: str
    cuenta: str
    celda: str
    formula_excel: str
    valor: Decimal
    certificado: bool = False
    estado: str = "CALCULADO_NO_HOMOLOGADO"

def _d(valor, nombre):
    if valor is None or isinstance(valor, bool):
        raise InsumoPendiente(f"Falta valor numérico: {nombre}")
    try:
        d = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        raise InsumoPendiente(f"Valor no numérico: {nombre}")
    if not d.is_finite():
        raise InsumoPendiente(f"Valor no finito: {nombre}")
    return d

def calcular(regla: str, celdas: Mapping[str, object], carta: Sequence[Mapping[str, object]] | None = None) -> ResultadoRegla:
    """Ejecuta solo fórmulas literales contrastadas; no evalúa expresiones arbitrarias."""
    r = regla.upper()
    def v(ref): return _d(celdas.get(ref), ref)
    if r == "PM37-O15":
        valor=v("M15")+v("N15")
        return ResultadoRegla(r,"196095001857","O15","=+M15+N15",valor)
    if r == "PM37-P15":
        valor=v("L15")-v("O15")
        return ResultadoRegla(r,"196095001857","P15","=+(L15)-O15",valor)
    if r == "PM37-O26":
        valor=v("M26")+v("N26")
        return ResultadoRegla(r,"196095001861","O26","=SUM(M26:N26)",valor)
    if r == "PM37-P26":
        valor=v("L26")-v("O26")
        return ResultadoRegla(r,"196095001861","P26","=+(L26)-O26",valor)
    if r == "PM37-M29":
        valor=v("M28")-v("M26")
        return ResultadoRegla(r,"196095001221","M29","=+M28-M26",valor)
    if r == "PM37-P29":
        valor=sum((v(f"P{i}") for i in range(15,27)),Decimal(0))
        return ResultadoRegla(r,"196095001221","P29","=SUM(P15:P26)",valor)
    if r.startswith('PM37-') and r[5:] in REGLAS_CARTA:
        celda = r[5:]
        cuenta, formula = REGLAS_CARTA[celda]
        if not carta:
            raise InsumoPendiente('Falta evidencia CARTA externa')
        # SUMIF exacto (ignora mayusculas, conserva espacios y prefijos).
        favor = '     T O T A L E S   A   F A V O R'
        cargo = ('0    T O T A L E S   A   C A R G O',
                 '     T O T A L E S   A   C A R G O',
                 '1    T O T A L E S   A   C A R G O')
        def sumar(criterios, col):
            criterios = {x.casefold() for x in criterios}
            return sum((_d(fila.get(col), f'CARTA fila {n} col {col}')
                        for n, fila in enumerate(carta, 1)
                        if isinstance(fila.get('B'), str) and fila['B'].casefold() in criterios), Decimal(0))
        if celda in ('G38','G39','G40','G41'):
            valor = sumar((favor,), {'G38':'D','G39':'E','G40':'F','G41':'G'}[celda])
        elif celda in ('F94','F95'):
            valor = sumar(cargo, {'F94':'D','F95':'E'}[celda])
        else:
            etiqueta = {'50':'                 VR A CARGO REDEBA',
                        '52':'                 A FAVOR OUTCLEAR ',
                        '55':'                 VR A CARGO DOC DE'}[celda[1:]]
            base = sumar((etiqueta,), 'C')
            activo = base < 0 if celda[0] == 'F' else base > 0
            valor = (base if celda[1:] == '52' else -base) if activo else Decimal(0)
        return ResultadoRegla(r, cuenta, celda, formula, valor)
    if r in {"PM37-F42","PM37-G42"}:
        col="F" if r.endswith("F42") else "G"
        valor=sum((v(f"{col}{i}") for i in range(6,42)),Decimal(0))
        return ResultadoRegla(r,"TOTALCANJ",f"{col}42",f"=SUM({col}6:{col}41)",valor)
    raise KeyError(f"Regla no autorizada: {regla}")


REGLAS_CARTA = {
    'G38': ('419595021', '=SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   F A V O R",[1]CARTA!$D$1:$D$1048576)'),
    'G39': ('519030008', '=SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   F A V O R",[1]CARTA!$E$1:$E$1048576)'),
    'G40': ('419595023', '=SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   F A V O R",[1]CARTA!$F$1:$F$1048576)'),
    'G41': ('419595022', '=SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   F A V O R",[1]CARTA!$G$1:$G$1048576)'),
    'F50': ('511595037', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO REDEBA",[1]CARTA!$C$1:$C$1048576)<0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO REDEBA",[1]CARTA!$C$1:$C$1048576)*-1,0)'),
    'G50': ('511595037', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO REDEBA",[1]CARTA!$C$1:$C$1048576)>0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO REDEBA",[1]CARTA!$C$1:$C$1048576)*-1,0)'),
    'F52': ('196095001839', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 A FAVOR OUTCLEAR ",[1]CARTA!$C$1:$C$1048576)<0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 A FAVOR OUTCLEAR ",[1]CARTA!$C$1:$C$1048576),0)'),
    'G52': ('196095001839', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 A FAVOR OUTCLEAR ",[1]CARTA!$C$1:$C$1048576)>0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 A FAVOR OUTCLEAR ",[1]CARTA!$C$1:$C$1048576),0)'),
    'F55': ('519095067', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO DOC DE",[1]CARTA!$C$1:$C$1048576)<0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO DOC DE",[1]CARTA!$C$1:$C$1048576)*-1,0)'),
    'G55': ('519095067', '=IF(SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO DOC DE",[1]CARTA!$C$1:$C$1048576)>0,SUMIF([1]CARTA!$B$1:$B$1048576,"                 VR A CARGO DOC DE",[1]CARTA!$C$1:$C$1048576)*-1,0)'),
    'F94': ('519030009', '=SUM(SUMIF([1]CARTA!$B$1:$B$1048576,"0    T O T A L E S   A   C A R G O",[1]CARTA!$D$1:$D$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   C A R G O",[1]CARTA!$D$1:$D$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"1    T O T A L E S   A   C A R G O",[1]CARTA!$D$1:$D$1048576))'),
    'F95': ('519030008', '=SUM(SUMIF([1]CARTA!$B$1:$B$1048576,"0    T O T A L E S   A   C A R G O",[1]CARTA!$E$1:$E$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   C A R G O",[1]CARTA!$E$1:$E$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"1    T O T A L E S   A   C A R G O",[1]CARTA!$E$1:$E$1048576))'),
}
