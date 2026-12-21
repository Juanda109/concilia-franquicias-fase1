"""Read-only monetary comparison; candidates never become accounting entries."""
from decimal import Decimal, InvalidOperation
from app.services.fase2.reglas_plantilla_maestra import calcular


def monto(v):
    if v is None or isinstance(v,(bool,float)):
        raise ValueError('Importe ausente o invalido')
    try: d=Decimal(v)
    except (InvalidOperation,TypeError): raise ValueError('Importe invalido')
    if not d.is_finite(): raise ValueError('Importe no finito')
    return d


def comparar(filas, control):
    salida=[]
    for tx,celda,formula in [('04','F6','=+M18'),('02','G7','=+M15')]:
        f=[r for r in filas if r['tx']==tx]
        c=[r for r in control.get('controles',[]) if r['tx']==tx]
        r=dict(tx=tx,celda=celda,formula=formula,valor_contable=None,certificado=False,estado='SIN_EVIDENCIA',comparaciones=[])
        if len(f)==len(c)==1 and len(f[0]['evidencias'])==1 and c[0].get('estado_control_pmrd')=='COINCIDE':
            ev=f[0]['evidencias'][0]; det=c[0]['detalle_pmrd']
            try:
                for a in ('total_cargo','total_favor','total_neto'):
                    for b in ('total','intercambio'):
                        x,y=monto(ev['importes'][a]),monto(det[b])
                        r['comparaciones'].append(dict(campo_carta=a,campo_pmrd=b,carta=str(x),pmrd=str(y),diferencia=str(x-y),diferencia_magnitudes=str(abs(x)-abs(y))))
                r.update(estado='COMPARADO_NO_HOMOLOGADO',id_archivo=f[0]['id_archivo'],linea_carta=ev['linea'],id_evidencia=c[0]['id_evidencia'],id_evidencia_detalle=c[0]['id_evidencia_detalle'])
            except (ValueError,KeyError): r.update(estado='EVIDENCIA_INCOMPLETA',comparaciones=[])
        salida.append(r)
    return salida


def carta224(conceptos):
    salida=[]
    for etiqueta,fila in [('COMISION INTEROPERABILI. ATM',9),('CARGO STANDARD RATE',51),('CONVERS. DCC',54)]:
        matches=[x for x in conceptos if ''.join(ch for ch in str(x.get('hoja_origen','')).upper() if ch.isalnum())=='CARTACOMPENSACION224A' and x.get('concepto')==etiqueta and x.get('campo_monetario')=='importe']
        r=dict(concepto=etiqueta,fila_candidata=fila,importe=None,estado='SIN_EVIDENCIA',certificado=False)
        if len(matches)==1:
            try: r.update(importe=str(monto(matches[0]['importe'])),linea=matches[0]['linea_origen'],estado='EVIDENCIA_NO_HOMOLOGADA')
            except (ValueError,KeyError): r['estado']='EVIDENCIA_INVALIDA'
        elif matches: r['estado']='EVIDENCIA_AMBIGUA'
        salida.append(r)
    return salida


def subtotal(celdas):
    """Only explicitly supplied, evidenced cells; never fill missing sides."""
    faltantes=[f'{c}{i}' for c in 'FG' for i in range(6,42) if celdas.get(f'{c}{i}') is None]
    out=dict(faltantes=faltantes,debito=None,credito=None,diferencia=None,certificado=False,estado='EVIDENCIA_INSUFICIENTE')
    if not faltantes:
        f=calcular('PM37-F42',celdas).valor; g=calcular('PM37-G42',celdas).valor
        out.update(debito=str(f),credito=str(g),diferencia=str(f-g),estado='CUADRADO_ARITMETICO' if f==g else 'DESCUADRADO_ARITMETICO')
    return out


def construir(filas,control,conceptos,inc021):
    # Literal Carta contributions are not certified accounting cells.
    aportes={r['celda']:r['valor'] for r in inc021.get('reglas',[]) if r.get('celda') in ('G38','G39','G40','G41') and r.get('estado')=='CALCULADO_LITERAL_NO_HOMOLOGADO' and r.get('lineas_origen')}
    return dict(pagos_avances=comparar(filas,control),carta224=carta224(conceptos),aportes_literales=aportes,subtotal_107_022=subtotal({}),certificado=False)
