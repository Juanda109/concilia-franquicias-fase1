"""Simulacion monetaria de evidencias manuales, sin persistencia ni imputacion."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date

def importe(value):
    if not isinstance(value,str) or len(value)>40: raise ValueError('Importe decimal requerido')
    try: d=Decimal(value)
    except InvalidOperation: raise ValueError('Importe invalido')
    if not d.is_finite() or d<0 or d>Decimal('999999999999999999') or d.as_tuple().exponent < -8: raise ValueError('Importe fuera de rango')
    return d

def calcular(fecha, datos):
    fecha=str(fecha); date.fromisoformat(fecha)
    filas=[]
    for clave,cuenta,lado in [('posicion_neta','196095001035','CREDITO'),('conexion_directa','196095001035','DEBITO'),('visa_usd','196095001063','DEBITO')]:
        fila=dict(concepto=clave,cuenta=cuenta,naturaleza=lado,importe_cop=None,estado='SIN_EVIDENCIA',certificado=False)
        ev=datos.get(clave)
        if ev is not None:
            if not isinstance(ev,dict) or ev.get('fecha')!=fecha or not isinstance(ev.get('referencia'),str) or not ev['referencia'].strip() or len(ev['referencia'])>250: raise ValueError('Evidencia sin referencia o de otra fecha')
            if ev.get('moneda')!=('USD' if clave=='visa_usd' else 'COP'): raise ValueError('Moneda incorrecta')
            valor=importe(ev.get('importe'))
            fila.update(referencia=ev['referencia'],fecha=fecha,importe_origen=str(valor))
            if clave=='visa_usd':
                trm=datos.get('trm_trading')
                if trm is None:
                    fila['estado']='SIN_TRM_TRADING'; filas.append(fila); continue
                if not isinstance(trm,dict) or trm.get('fecha')!=fecha or trm.get('tipo')!='TRADING' or not isinstance(trm.get('referencia'),str) or not trm['referencia'].strip() or len(trm['referencia'])>250: raise ValueError('TRM Trading sin evidencia valida')
                tasa=importe(trm.get('importe'))
                if tasa<=0: raise ValueError('TRM debe ser positiva')
                valor=-(valor*tasa); fila.update(trm=str(tasa),referencia_trm=trm['referencia'])
            fila.update(importe_cop=str(valor.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)),estado='SIMULACION_NO_HOMOLOGADA')
        filas.append(fila)
    return dict(fecha_contable=fecha,filas=filas,certificado=False,persistido=False,imputado=False)
