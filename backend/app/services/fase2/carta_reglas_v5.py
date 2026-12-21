"""Reglas diagnosticas, sin plantilla ni homologacion implicita."""
from decimal import Decimal
from app.services.fase2.centro_host_lectura import normalizar_centro_host

def evaluar(conceptos, host=None):
    salida=[]
    def add(fila, cuenta, destino, valor, estado, evidencia):
        salida.append(dict(fila_referencia=fila,cuenta=cuenta,destino=destino,valor=valor,estado=estado,evidencia=evidencia,certificado=False))
    # HA26: el filtro exacto evita incluir conceptos parecidos sin aprobacion.
    h=[r for r in (host or []) if str(r.get('nucta'))=='196095001035' and str(r.get('descon','')).strip().upper()=='CREDIBANCO' and normalizar_centro_host(r.get('cedestin')) in ('17','0017') and str(r.get('empresa'))=='13']
    for destino,campo in [('F4','haber'),('G4','debe')]:
        valido=bool(h) and all(isinstance(r.get(campo),Decimal) and r[campo].is_finite() for r in h)
        add(4,'196095001035',destino,sum((r[campo] for r in h),Decimal(0)) if valido else None,'DIAGNOSTICO' if valido else 'HOST_O_FILTRO_PENDIENTE',h)
    for fila,cuenta,tx,destino in [(6,'299095107','04','F6'),(16,'196095001859',None,'G16'),(17,'196095001859',None,'G17'),(18,'196095001859',None,'G18'),(26,'196095001861','36','G26'),(29,'196095001221','08','F29')]:
        candidatos=[r for r in conceptos if 'CAI160' in str(r.get('hoja_origen','')).replace(' ','').upper() and not r.get('es_control') and (str(r.get('tx','')).zfill(2)==tx if tx else 'DEVOL' in str(r.get('concepto','')).upper())]
        add(fila,cuenta,destino,None,'PENDIENTE_BIN_CAMPO_Y_SIGNO',candidatos)
    for fila,cuenta,destino,estado in [(9,'299095843','G9','PENDIENTE_CONCEPTO_INTEROPERABILIDAD'),(42,'TOTALCANJ','F42/G42','PENDIENTE_CAI250'),(49,'196095001839','G49','PENDIENTE_AMEX_CAI250'),(50,'196095001839','F50','PENDIENTE_CANJE_MANUAL'),(58,'299095302','G58','PENDIENTE_CONTROL_HA32'),(127,'196095001862','F127/G127','PENDIENTE_IDENTIDAD_BAI183'),(128,'196095001885','F128/G128','PENDIENTE_IDENTIDAD_BAI183'),(129,'196095001839','F129/G129','PENDIENTE_IDENTIDAD_BAI183')]:
        add(fila,cuenta,destino,None,estado,[])
    return salida
