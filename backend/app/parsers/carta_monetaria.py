"""Extraccion aditiva, sin homologacion ni plantillas de cuadre."""
import re
import hashlib
from decimal import Decimal
from pathlib import Path
from openpyxl import load_workbook
from io import BytesIO

VERSION = 'CARTA-MON-3'
ES = r'(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?'
US = r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'

def numero(texto, formato='ES'):
    t=texto.strip(); patron=ES if formato=='ES' else US
    if not re.fullmatch(r'-?'+patron+r'-?',t) or (t.startswith('-') and t.endswith('-')):
        raise ValueError('Importe invalido: '+t)
    neg=t.startswith('-') or t.endswith('-'); t=t.strip('-')
    v=Decimal(t.replace('.','').replace(',','.') if formato=='ES' else t.replace(',',''))
    return -v if neg else v

def entero_cai160(texto):
    """Campos enteros de CAI160: agrupadores de miles punto o coma."""
    t=texto.strip()
    if not re.fullmatch(r'-?(?:\d+|\d{1,3}(?:[.]\d{3})+|\d{1,3}(?:[,]\d{3})+)-?',t) or (t.startswith('-') and t.endswith('-')):
        raise ValueError('Entero CAI160 invalido: '+t)
    return Decimal(t.replace('.', '').replace(',', '').rstrip('-')) * (-1 if t.endswith('-') else 1)

def extraer(path):
    data=Path(path).read_bytes(); wb=load_workbook(BytesIO(data),read_only=True,data_only=True)
    rows=[]; alerts=[]; factores={}; cai250=[]
    def emit(sheet,n,line,concept,field,raw,start,end,**kw):
        if not raw.strip(): return
        try:
            formato=kw.pop('formato','ES')
            value=entero_cai160(raw) if formato=='CAI160_ENTERO' else numero(raw,formato)
        except ValueError as e:
            alerts.append({'hoja':sheet,'fila':n,'campo':field,'error':str(e)});return
        rows.append(dict(hoja_origen=sheet,linea_origen=n,posicion_origen=f'A{n}:{start+1}-{end}',concepto=concept,campo_monetario=field,importe=value,texto_original=line,token_original=raw,version_parser=VERSION,**kw))
    try:
        for ws in wb:
            name=ws.title; key=re.sub(r'[^A-Z0-9]','',name.upper()); ws.reset_dimensions()
            if key not in {'CARTACOMPENSACION224A','CAI160A','CAI250A','CEI240A','BAI485A','BAI483A'}:continue
            bin_=None; report=None; segment=None; parent=None; section=None; clearing=None; settlement=None; fecha=None; entidad=None; mode=None; pagina=0
            for n,row in enumerate(ws.iter_rows(min_col=1,max_col=1,values_only=True),1):
                line=str(row[0] or ''); up=line.upper(); norm=' '.join(up.split())
                def out(concept,field,raw,a,b,**kw):emit(name,n,line,concept,field,raw,a,b,**kw)
                if key=='CARTACOMPENSACION224A':
                    for label in ('CARGO STANDARD RATE','CONVERS. DCC'):
                        if label in up:
                            m=re.search(r'(-?'+ES+r'-?)\s*$',line)
                            if m:out(label,'importe',m[1],m.start(1),m.end(1))
                            else:alerts.append({'hoja':name,'fila':n,'error':'Importe final ausente'})
                elif key=='CAI160A':
                    if 'FECHA DE IMPRESION' in up or '_X000C_' in up:bin_=None
                    m=re.match(r'^\s*(\d{6})\s+[A-Z]',line)
                    if m:bin_=m[1];continue
                    tx=line[:5].strip(); desc=line[5:26].strip()
                    if not tx.isdigit() or not desc or not re.match(r'[A-Z]',desc) or tx in ('0','1'):continue
                    if not bin_:alerts.append({'hoja':name,'fila':n,'error':'TX sin BIN'});continue
                    fields=[('cantidad_cargo',27,6),('compras_cargo',33,13),('propinas_cargo',46,11),('comision_cargo',57,12),('total_cargo',69,14),('cantidad_favor',83,9),('compras_favor',92,13),('propinas_favor',105,11),('comision_favor',116,12),('total_favor',128,13),('cantidad_neto',141,8),('compras_neto',150,13),('propina_neto',163,10),('comision_neto',173,12),('total_neto',185,12)]
                    for f,a,l in fields:out(desc,f,line[a-1:a-1+l],a-1,a-1+l,bin=bin_,tx=tx,es_control=tx in ('99','099'),formato='CAI160_ENTERO')
                elif key=='BAI485A':
                    m=re.search(r'FACTOR/DOLAR\s+(COMPRA|VENTA)\s+US\s*\$\s*('+ES+r')',up)
                    if 'FECHA DE IMPRESION' in up or '_X000C_' in up: pagina+=1; section=None
                    if m:
                        out('FACTOR DOLAR',m[1].lower(),m[2],m.start(2),m.end(2),es_control=True,pagina_logica=pagina)
                        factores.setdefault(m[1],[]).append((n,numero(m[2])))
                    if 'VALORES DE INTERCAMBIO' in norm:section='VALORES DE INTERCAMBIO'
                    elif any(x in norm for x in ('CUOTAS DE INTERCAMBIO','CARGOS VISA INTERNACIONAL','T O T A L E S','FECHA DEL CANJE')):section=None
                    if section and 'TOTAL INCOMING' in norm:
                        tail=re.search(r'TOTAL\s+INCOMING',up).end(); ms=list(re.finditer(r'-?'+ES+r'-?',line[tail:]))
                        if len(ms)==4:
                            for f,m in zip(('cantidad','credito','debito','neto'),ms):out(section,f,m[0],tail+m.start(),tail+m.end(),es_control=True,naturaleza=(norm[-2:] if f=='neto' and norm[-2:] in ('DB','CR') else None))
                        else:alerts.append({'hoja':name,'fila':n,'error':'TOTAL INCOMING ambiguo'})
                    if 'VALOR EN $ PESOS A CARGO' in norm:
                        m=re.search(r'('+ES+r'-?)\s+(DB|CR)\s*$',up)
                        if m:out('VALOR EN PESOS A CARGO','importe',m[1],m.start(1),m.end(1),naturaleza=m[2],moneda='COP',es_control=True)
                elif key=='CEI240A':
                    m=re.match(r'^0\s+(?:(\d{2})\s+(.+?)|(TOTALES GENERALES):?)\s*$',line)
                    if m:segment=(m[1],(m[2] or m[3]).strip(': '));continue
                    if segment and re.fullmatch(r'[\d.,\s-]+',line) and re.search(r'\d',line) and len(line)>40:
                        # Columnas delimitadas por el encabezado fijo de la muestra.
                        bounds=[(2,10),(10,19),(19,30),(30,54),(54,75),(75,96),(96,117),(117,138),(138,159),(159,200)]
                        fields=['cantidad_nacional','cantidad_internacional','cantidad_total','valor_nacional','valor_internacional','valor_total','valor_girar','intercambio','comision_visa','pendiente_total']
                        for f,(a,b) in zip(fields,bounds):out(segment[1],f,line[a:b],a,b,tx=segment[0],es_control=segment[0] is None)
                        segment=None
                elif key=='BAI483A':
                    m=re.search(r'REPORT ID:\s*(VSS-\d+)',up)
                    if m:
                        report=m[1]; bin_=None; parent=None; clearing=None; settlement=None; fecha=None; entidad=None; mode=None; pagina+=1
                    m=re.search(r'REPORTING FOR:\s*(\d+)',up)
                    if m:
                        entidad=m[1]; bin_=entidad[4:10] if len(entidad)==10 else None
                        d=re.search(r'PROC DATE:\s*(\d{2}[A-Z]{3}\d{2})',up); fecha=d[1] if d else None
                    m=re.search(r'CLEARING CURRENCY:\s*([A-Z]{3})',up)
                    if m:clearing=m[1]
                    m=re.search(r'SETTLEMENT CURRENCY:\s*([A-Z]{3})',up)
                    if m:settlement=m[1]
                    if re.search(r'END OF VSS-',norm):report=None;parent=None;continue
                    if norm in ('ISSUER TRANSACTIONS','ACQUIRER TRANSACTIONS'):mode=norm
                    if norm.startswith('BUSINESS MODE:'):mode=norm.split(':',1)[1].strip()
                    ctx=dict(bin=bin_,reporte=report,pagina_logica=pagina,entidad_reporte=entidad,fecha_proceso_literal=fecha,modo=mode,moneda_clearing=clearing)
                    if report=='VSS-900':
                        if norm in ('DISPUTE FIN','DISPUTE RESP FIN','FEE COLL','FUNDS DISBURSE'):parent=norm;continue
                        if parent and re.match(r'^\s*(RECEIVED FROM VISA|SENT TO VISA|TOTAL SENT TO SETTLEMENT)',up):
                            total=norm.startswith('TOTAL'); bounds=((90,108),(108,132)) if total else ((55,67),(67,88))
                            for field,(a,b) in zip(('cantidad','clearing'),bounds):
                                raw=line[a:b].strip(); nat=raw[-2:] if raw[-2:] in ('DB','CR') else None
                                if raw:out(parent,field,raw[:-2] if nat else raw,a,b,formato='US',naturaleza=nat,moneda=clearing if field=='clearing' else None,es_control=total,**ctx)
                        elif parent and norm:parent=None
                    if report=='VSS-120' and (norm.startswith('NET ISSUER INTERCHANGE ') or (norm.startswith('NET PURCHASE ') and bin_=='454100')):
                        concept='NET ISSUER INTERCHANGE' if 'ISSUER' in norm else 'NET PURCHASE'
                        for field,a,b in [('interchange_credito',90,110),('interchange_debito',111,131)]:
                            raw=line[a:b].strip()
                            if raw:out(concept,field,raw,a,b,formato='US',moneda=settlement,es_control=True,**ctx)
                elif key=='CAI250A' and norm:
                    if not any(x in norm for x in ('PAGINA','CAI0250A','T A R J','BANCO RECEPTOR','CODIGO','---','FECHA DE IMPRESION','_X000C_')) and not norm.startswith('+'):
                        cai250.append(n)
    finally:wb.close()
    factor_control={k:{'apariciones':len(v),'valores':sorted(set(x[1] for x in v)),'estado':'UNICO_EN_MUESTRA' if len(set(x[1] for x in v))==1 else 'CONFLICTO'} for k,v in factores.items()}
    return {'control_factores':factor_control,'control_cai250':{'filas_candidatas':cai250,'estado':'SIN_MOVIMIENTOS_VISIBLES_EN_A' if not cai250 else 'PENDIENTE_CONTRATO'},'sha256':hashlib.sha256(data).hexdigest(),'registros':rows,'alertas':alerts,'pendientes':['CAI250A: contrato monetario no acreditado','VSS y contracargos: homologar columnas token','Reglas H y motor F2 pendientes'],'certificado':False}
