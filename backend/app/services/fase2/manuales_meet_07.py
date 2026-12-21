"""QA: snapshots manuales, nunca imputados ni certificados."""
from app.services.fase2.compensacion_meet_05 import importe, calcular

CAMPOS = {'posicion_neta':'COP','conexion_directa':'COP','visa_usd':'USD','trm_trading':'COP'}

def validar(fecha, datos):
    if not isinstance(datos,dict) or not datos or set(datos)-set(CAMPOS):
        raise ValueError('Campos manuales invalidos')
    for k,v in datos.items():
        if not isinstance(v,dict) or set(v)-{'importe','referencia','fecha','moneda','tipo'}:
            raise ValueError('Evidencia invalida')
        if v.get('fecha')!=str(fecha) or v.get('moneda')!=CAMPOS[k]:
            raise ValueError('Fecha o moneda incorrecta')
        ref=v.get('referencia')
        if not isinstance(ref,str) or not ref.strip() or len(ref)>250 or any(ord(c)<32 for c in ref):
            raise ValueError('Referencia invalida')
        d=importe(v.get('importe'))
        if k=='trm_trading' and (d<=0 or v.get('tipo')!='TRADING'):
            raise ValueError('TRM Trading invalida')
    return calcular(fecha,datos)

def agregar_hoja(w, historial):
    s=w.create_sheet('MANUALES MEET 07')
    s.append(['Revision','Fecha contable','Actor local','Registro UTC','Concepto','Importe origen','Moneda','Referencia','Estado'])
    for r in historial:
        for k,v in sorted(r['datos'].items()):
            s.append([r['revision'],str(r['fecha_contable']),r['actor'],str(r['fecha_registro']),k,v['importe'],v['moneda'],v['referencia'],'NO IMPUTADO'])
            for c in s[s.max_row]:
                if isinstance(c.value,str): c.data_type='s'
    s.freeze_panes='A2'; s.auto_filter.ref=s.dimensions
