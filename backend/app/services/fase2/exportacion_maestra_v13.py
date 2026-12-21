"""FIX05: shared diagnostic model plus INC021, INC46 and INC56-I.
Monetary origin is not a debit/credit homologation.
"""
from collections import defaultdict, Counter
from functools import lru_cache
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from pathlib import Path
import hashlib
import json
import re
from openpyxl import Workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.hyperlink import Hyperlink
from app.services.fase2.partidas_maestra_fix05 import construir as modelo_fix05
from app.services.fase2.carta_maestra_inc021 import agregar_hoja, agregar_subtotales
from app.services.fase2.depo_maestra_inc021 import agregar_hoja as agregar_depo_inc021, agregar_cobertura as agregar_cobertura_depo
from app.services.fase2.redeban_maestra_inc68 import agregar_hojas as agregar_redeban_inc68
from app.services.fase2.visa_maestra_inc020 import agregar_hojas as agregar_visa_inc020
from app.services.fase2.paridad_plantilla_inc021 import evaluar as evaluar_paridad_inc021, CELDAS_OBJETIVO

PLANTILLA = Path(__file__).with_name('plantilla_maestra_v13.xlsx')
CATALOGO = Path(__file__).with_name('catalogo_plantilla_maestra_v13.json')
FUENTES = ('HA22', 'HA26', 'HA32')
FORMATO = '#,##0.00;[Red](#,##0.00);0.00'
# Original section boundaries. Guard empty input rather than displaying false zero.
SECCIONES = {42:('CUADRE CANJE MANUAL',6,41),56:('CUADRE CANJE ELECTRONICO',43,55),98:('TOTAL CANJE RECIBIDO',57,97),122:('TOTAL DEPOSITOS ELECTRONICOS',100,121),134:('TOTAL CANJE INTERNAL ENVIADO',126,133),207:('TOTAL CANJE INTERNAL RECIBIDO',135,206)}
ACUMULADOS = {99:('CUADRE CANJE DEPOSITOS',(42,56,98)),208:('TOTAL CANJE INTERNAL ENVIADO Y RECIBIDO',(134,207)),210:('TOTAL GENERAL PARCIAL',(4,5,99,122,208))}
URL_PLANTILLA='https://docs.google.com/spreadsheets/d/1rUDbRxr-tURQfzFV1auJJ8OTPaBjJ0h7/edit'

def txt(v): return str(v if v is not None else '').strip()

def dec(v):
    if v is None or v == '' or isinstance(v,bool): return None
    try: d=Decimal(str(v))
    except (InvalidOperation,ValueError,TypeError): return None
    return d if d.is_finite() else None

def put(s,row,col,value):
    c=s.cell(row,col)
    if isinstance(c,MergedCell): raise ValueError('Destino combinado: '+c.coordinate)
    c.value=value
    if isinstance(value,str) and value.startswith(('=','+','-','@')): c.data_type='s'
    if isinstance(value,Decimal): c.number_format=FORMATO
    return c

def append(s,values):
    r=s.max_row+1 if s.cell(1,1).value is not None else 1
    for col,v in enumerate(values,1): put(s,r,col,v)
    return r

def estilo(s,headers=1):
    s.sheet_view.showGridLines=False
    s.freeze_panes=f'C{headers+1}'
    s.auto_filter.ref=f'A{headers}:{get_column_letter(s.max_column)}{s.max_row}'
    for row in s.iter_rows():
        for c in row:
            if c.row<=headers:
                c.fill=PatternFill('solid',fgColor='043263'); c.font=Font(name='Calibri',bold=True,color='FFFFFF',size=10)
            else:
                c.font=Font(name='Calibri',size=10,color='043263')
                if c.row%2==0:c.fill=PatternFill('solid',fgColor='EAF1F7')
            c.alignment=Alignment(vertical='top',wrap_text=True)
    for col in s.columns:
        width=max((len(str(c.value or '')) for c in col),default=15)
        s.column_dimensions[get_column_letter(col[0].column)].width=min(65,max(14,width+2))
    s.sheet_properties.pageSetUpPr.fitToPage=True
    s.page_setup.orientation='landscape';s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0
    s.print_title_rows=f'1:{headers}'

def origen_partida(c,p,partidas):
    # Equivalent to FIX02 origin()/partidaOrigen(): exact row, or unique DEPO concept.
    matches=[]; visas=[]
    for e in c.get('evidencia_origen_v12',[]):
        d=e['detalle']; f=e['fuente']
        if e.get('certificado') is not False or e.get('homologado') is not False: raise ValueError('Evidencia no diagnostica')
        if f=='CREDIBANCO' and txt(d.get('cuenta'))==p['cuenta'] and txt(d.get('concepto'))==txt(p['concepto']):
            fila=d.get('fila_plantilla')
            if (fila is not None and str(fila)==str(p['fila'])) or (fila is None and d.get('insumo')=='DEPO' and sum(txt(x['concepto'])==txt(p['concepto']) for x in partidas)==1): matches.append(d)
        if f=='VISA_V7' and txt(d.get('cuenta'))==p['cuenta'] and d.get('celda') in ('F'+str(p['fila']),'G'+str(p['fila'])): visas.append(d)
    if len(matches)>1 or len(visas)>1 or (matches and visas):return None,None,None,None,'CONFLICTO_FUENTES',None
    if matches:
        d=matches[0]; q=dec(d.get('cantidad_operaciones')); f=d.get('insumo')
        if 'SIN_COINCIDENCIA' in txt(d.get('unidad_origen')) or q is None or q<=0:return None,None,q,f,'SIN_COINCIDENCIAS',d
        return dec(d.get('vl_total')),dec(d.get('vl_interc')),q,f,'ORIGEN_NO_HOMOLOGADO',d
    if visas:
        d=visas[0]
        return dec(d.get('valor_origen')),dec(d.get('intercambio_origen')),dec(d.get('cantidad_origen')),'VISA_V7',txt(d.get('estado')),d
    return None,None,None,None,'SIN_IMPORTE_ASIGNADO',None

def candidato_fg(p,total,inter,fuente,d):
    # Legacy entry point retained for regression compatibility. No raw
    # amount is a homologated debit or credit. B is a count; D2 needs a
    # selected HOST source; V36 does not define an F/G side.
    return None,None,None


def _host(c,src,key='neto'):
    m=c.get('host',{}).get(src,{})
    if m.get('estado')!='CON_MOVIMIENTOS' or (dec(m.get('cantidad')) or 0)<=0:return None
    return dec(m.get(key))

def _agregado(c):
    # Same legacy product grouping, restricted to positive count and valid origin.
    rows=[e['detalle'] for e in c.get('evidencia_origen_v12',[]) if e['fuente']=='CREDIBANCO']
    rows=[r for r in rows if 'SIN_COINCIDENCIA' not in txt(r.get('unidad_origen')) and (dec(r.get('cantidad_operaciones')) or 0)>0]
    def total(key):
        vals=[dec(r.get(key)) for r in rows];vals=[v for v in vals if v is not None];return sum(vals,Decimal(0)) if vals else None
    visa=[e['detalle'] for e in c.get('evidencia_origen_v12',[]) if e['fuente']=='VISA_V7']
    if len(visa)==1:return dec(visa[0].get('valor_origen')),dec(visa[0].get('intercambio_origen'))
    return total('vl_total'),total('vl_interc')


ESTRUCTURA = Path(__file__).with_name('estructura_maestra_v13.json')
ESTRUCTURA_SHA256 = "746226d22f070abb974efd50fc230a1f14471005c0ca40458ca7a32409c00ccf"


def cargar_estructura(cat):
    raw = ESTRUCTURA.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(raw).hexdigest() != ESTRUCTURA_SHA256:
        raise ValueError('Estructura autonoma alterada')
    z = json.loads(raw)
    if z['sha256'] != cat['sha256'] or z['hoja'] != cat['hoja']:
        raise ValueError('Estructura distinta del catalogo')
    return z


def crear_libro(z):
    w = Workbook(); s = w.active; s.title = z['hoja']
    for a, v in z['celdas'].items():
        c = s[a]; put(s,c.row,c.column,v)
    for rg in z['combinadas']: s.merge_cells(rg)
    estilo(s,3)
    return w


def recuperar_formulas(w, estructura):
    """Recover only references whose meaning is already established by INC021.

    Do not repair a broken AK by guessing its target, and do not activate the
    original external VLOOKUP or monetary formulas with missing dependencies.
    Returns independently known caches for text/date formulas and the original
    19 totals for the INC021 arithmetic cross-check.
    """
    s=w['PLANTILLA (2)']; orig=w['Formulas originales']
    originales={str(a):b for a,b,*_ in list(orig.values)[1:] if a and isinstance(b,str)}
    regs=estructura['ak']
    estados=Counter(x['estado'] for x in regs)
    cache={}; fecha=txt(s['E2'].value)
    if not re.fullmatch(r'\d{6}',fecha):raise ValueError('Fecha de plantilla invalida')
    # Direct references to the current date, plus the two original date chains.
    fechas={'E2':fecha}
    control=w.create_sheet('CONTROL FORMULAS')
    append(control,['Celda / control','Estado','Referencia / criterio','Valor actual'])
    append(control,['INC021 AK validas',estados['REFERENCIA_VALIDA'],'Solo referencias literales a C no vacia',None])
    append(control,['INC021 AK rotas',estados['REFERENCIA_ROTA_EXCLUIDA'],'No se infiere destino; formula historica en hoja de auditoria',None])
    append(control,['INC021 AK sin origen',estados['ORIGEN_C_NO_RESUELTO'],'No se genera etiqueta si C esta vacia',None])
    append(control,['INC43 / INC45 / INC46','CONSERVADO','B = cantidad de registros; C = VL_INTERC; D = VL_TOTAL; H = comision. INC021 usa medidas, no posiciones historicas; F/G sin homologar.',None])
    append(control,['F92','DEPENDENCIA_PENDIENTE','INC45 exige descontar F90. INC46 exige validar F90 por jornada; no usar cero historico.',None])
    for reg in regs:
        ref=reg['celda']; st=reg['estado']; origen=reg.get('referencia_c'); val=None
        if st=='REFERENCIA_VALIDA':
            if not origen or s[origen].value is None or '17 '+str(s[origen].value)!=reg['etiqueta']:
                raise ValueError('Origen AK alterado: '+ref)
            s[ref]=reg['formula_original'];val=cache[ref]=reg['etiqueta']
        else:
            s[ref]=None
            s[ref].comment=Comment('INC021: '+st+'. No se inventa una referencia.','Concilia')
        append(control,[ref,st,origen or 'No acreditada',val])
    pendientes={a:f for a,f in originales.items() if re.fullmatch(r'E\d+',a) or a=='G124'}
    # 167 date formulas, all grounded in the original. Normalize unary plus to
    # direct references so Excel retains leading zeros of DDMMYY text.
    while pendientes:
        prev=len(pendientes)
        for a,f in list(pendientes.items()):
            if f=='="17"&MID(E2,3,2)&MID(E2,1,2)':
                form=f;val='17'+fecha[2:4]+fecha[:2]
            else:
                m=re.fullmatch(r'=\+?(\$?[EG]\$?\d+)',f)
                if not m:raise ValueError('Formula fecha no reconocida: '+a)
                key=m.group(1).replace('$','')
                if key not in fechas:continue
                form='='+m.group(1);val=fechas[key]
            s[a]=form;fechas[a]=cache[a]=val;del pendientes[a]
            append(control,[a,'FECHA_RECUPERADA',f,val])
        if len(pendientes)==prev:raise ValueError('Dependencia de fecha sin resolver')
    # Keep the exact historical formulas recoverable without displaying them as
    # operational errors to the customer. No deletion of evidence.
    orig.sheet_state='hidden'
    append(control,['Formulas originales','AUDITORIA OCULTA','Mostrar hoja desde Excel si se necesita la expresion historica',None])
    append(control,['Totales INC021',len(CELDAS_OBJETIVO),'Paridad aritmetica de datos parciales, sin certificar',None])
    if any(c.data_type=='e' or (c.data_type=='f' and ('#REF!' in str(c.value).upper() or '[' in str(c.value))) for t in w for row in t for c in row):
        raise ValueError('La exportacion contiene una referencia activa no permitida')
    return cache,{a:originales[a] for a in CELDAS_OBJETIVO}


def agregar_proyecciones_canje(w,modelo):
    """Exposes the shared model without writing any homologated F/G value."""
    proy=w.create_sheet('CANJE INC021');append(proy,['Cuenta','Celda','Concepto','Familia','Medida','Base cruda','Proyeccion','Estado','Dependencias','Archivos','Certificado'])
    for p in modelo['partidas']:
        z=p.get('inc46')
        if z:
            append(proy,[p['cuenta'],z['celda'],p['concepto'],z.get('familia'),z.get('unidad'),dec(z.get('valor_base')),dec(z.get('valor_proyectado')),z.get('estado'),', '.join(z.get('dependencias',[])),', '.join(map(str,z.get('archivos',[]))),'NO'])
    return proy


def agregar_carta_v6(w, filas):
    """Preserve missing states; render optional usage without inventing approval."""
    carta = w.create_sheet('CARTA V6')
    append(carta, ['Cuenta / referencia','Fila','Destino','Valor candidato','Estado','En catalogo de 29'])
    for z in filas:
        estado = ' / '.join(v for v in (txt(z.get('estado')), txt(z.get('uso'))) if v) or None
        append(carta, [z['cuenta'], z['fila'], z['destino'], dec(z['valor']), estado,
                       'SI' if z['en_catalogo'] else 'NO - REFERENCIA EXTERNA'])
    return carta


def agregar_dependencias_inc021(w, modelo):
    """Audit-only sheets. Exact decimal text, no active formulas or F/G writes."""
    z=modelo['dependencias_inc021']
    s=w.create_sheet('INC021 SUBTOTALES')
    append(s,['Celda','Formula original (texto)','Dependencias directas','Celdas con evidencia','Celdas pendientes','Celdas externas','Subtotal homologado','Estado','Jornada','Fecha','Certificado'])
    for r in z['objetivos']:
        append(s,[r['celda'],r['formula'],', '.join(r['dependencias']),', '.join(r['celdas_con_evidencia']),', '.join(r['celdas_pendientes']),', '.join(r['celdas_externas']),None,r['estado'],z['id_jornada'],z['fecha_contable'],'NO'])
    s=w.create_sheet('INC021 DEPENDENCIAS')
    append(s,['Celda','Cuenta','Fuente','Formula original (texto)','Dependencias','Valor evidencia (texto decimal)','Estado','En universo de 29','Cantidad candidatos separados','Certificado'])
    for r in z['nodos']:
        append(s,[r['celda'],r['cuenta'],r['fuente'],r['formula'],', '.join(r['dependencias']),r['valor_evidencia'],r['estado'],'SI' if r['en_catalogo'] else 'NO',len(r['candidatos']),'NO'])
    s=w.create_sheet('INC021 CANDIDATOS')
    append(s,['Celda','Candidato','Fragmento','Evidencia JSON no homologada'])
    for r in z['nodos']:
        for i,candidato in enumerate(r['candidatos'],1):
            texto=json.dumps(candidato,ensure_ascii=False,default=str)
            for pos in range(0,len(texto),30000):
                append(s,[r['celda'],i,pos//30000+1,texto[pos:pos+30000]])


def generar(data,plantilla=None,catalogo=CATALOGO):
    if data.get('certificado') is not False:raise ValueError('Solo diagnostico')
    fecha=date.fromisoformat(str(data['fecha_contable'])); cuentas=data['cuentas']; ids=[txt(c['cuenta']) for c in cuentas]
    if len(ids)!=29 or len(set(ids))!=29 or not all(x.isdigit() for x in ids):raise ValueError('Universo contable incompatible')
    cat=json.loads(Path(catalogo).read_text(encoding='utf-8'))
    estructura=cargar_estructura(cat)
    if plantilla is not None and hashlib.sha256(Path(plantilla).read_bytes()).hexdigest()!=cat['sha256']:raise ValueError('Plantilla distinta del catalogo')
    modelo=modelo_fix05(data,catalogo)
    if 'plantilla_fix05' in data and data['plantilla_fix05']!=modelo:raise ValueError('Modelo FIX05 incompatible')
    por_partida={(r['cuenta'],r['fila']):r for r in modelo['partidas']}
    por_resumen={r['cuenta']:r for r in modelo['resumen']}
    w=crear_libro(estructura);s=w[cat['hoja']]
    w.calculation=CalcProperties(calcMode='auto',fullCalcOnLoad=True,forceFullCalc=True)
    orig=w.create_sheet('Formulas originales');append(orig,['Celda','Formula original (texto)'])
    for a,f in estructura['formulas'].items(): append(orig,[a,f])
    # Retain the original row layout, replacing historical inputs by current date.
    s['B1']='PLANTILLA MAESTRA - DIAGNOSTICO NO CERTIFICADO';s['C2']=fecha.strftime('%d%m%y');s['E2']=fecha.strftime('%d%m%y')
    s['B1'].comment=Comment('FIX05: valores disponibles en AL:AU y en REPORTE MAESTRO. F/G exige naturaleza, fuente y medida acreditadas. Totales por medida en TOTALES SECCION. '+URL_PLANTILLA,'Concilia')
    s['H1']='Ver REPORTE MAESTRO con valores';s['H1'].hyperlink=Hyperlink(ref="H1",location="'REPORTE MAESTRO'!A1",display="Ver REPORTE MAESTRO con valores");s['H1'].font=Font(bold=True,color='1464A5',underline='single')
    s.sheet_view.showGridLines=False
    s['W3']=None  # obsolete local workbook path
    rep=w.create_sheet('REPORTE MAESTRO',1);headers=['Tipo','Cuenta','Concepto / descripcion','Fila plantilla','Bloque','Fuente','Cantidad','Valor origen (crudo)','Intercambio origen (crudo)','HA22 neto COP','HA26 neto COP','HA32 neto COP','Valor homologado','Diferencia original','Explicada','Residual','Estado','Medida INC021','Proyeccion INC021 no homologada','Neto PMD parcial','PMD calculadas','PMD pendientes']
    append(rep,headers)
    resumen=w.create_sheet('Cuentas');append(resumen,['Cuenta','Franquicias relacionadas','Descripcion','Valor origen (crudo)','Intercambio (crudo)','HA22 neto COP','HA26 neto COP','HA32 neto COP','Valor homologado','Fuente HOST homologada','Diferencia original','Explicada','Residual','Estado','Neto PMD parcial','PMD calculadas','PMD pendientes'])
    host=w.create_sheet('HOST');append(host,['Cuenta','Fuente','Cantidad','Debe COP','Haber COP','Neto COP','Estado'])
    mapa=w.create_sheet('MAPEO FIX05');append(mapa,['Cuenta','Fila','Concepto','Fuente','Cantidad','Valor origen','Intercambio','Celda F/G','Importe escrito','Criterio / estado'])
    pendientes=w.create_sheet('Origen por cuenta');append(pendientes,['Cuenta','Fuente','Concepto','Cantidad','Valor origen','Intercambio','Neto PMD','Estado','Referencia'])
    evidencia=w.create_sheet('Evidencias');append(evidencia,['Cuenta','Fuente','Indice','JSON no certificado'])
    por=defaultdict(list)
    for p in cat['filas']:
        if p.get('tipo')=='CUENTA' and p.get('cuenta') in ids:por[p['cuenta']].append(p)
    escrituras={}; conflictos=0
    # Separate origin fields from debits and credits, never repeat HOST by concept.
    if 'S' in s.column_dimensions and (s.column_dimensions['S'].max or 0)>37:s.column_dimensions['S'].max=37
    for col,h in enumerate(['Valor origen crudo','Intercambio origen crudo','Cantidad','Fuente / estado','Medida INC021','Proyeccion INC021 no homologada','Destino original','DEPO G100 HA22 (COP)','DEPO G100 HA26 (COP)','DEPO G100 HA32 (COP)'],38):
        c=put(s,3,col,h);c.fill=PatternFill('solid',fgColor='043263');c.font=Font(bold=True,color='FFFFFF');s.column_dimensions[c.column_letter].width=25 if col<41 else 47
    for c in cuentas:
        cuenta=txt(c['cuenta']); ps=por[cuenta]; hay=False
        for p in ps:
            r=p['fila']; pr=por_partida[(cuenta,r)]
            total,inter,q=map(dec,(pr['valor_origen'],pr['intercambio'],pr['cantidad']))
            fuente=pr['fuente'];estado=pr['estado']; regla=pr.get('inc46') or {}
            celda=regla.get('celda'); literal=dec(regla.get('valor_proyectado')); unidad=regla.get('unidad')
            if estado=='CONFLICTO_FUENTES':conflictos+=1
            # INC46 B/C/D and the raw origin stay separate from F/G.
            for col,val in enumerate([total,inter,q,(fuente+' / ' if fuente else '')+estado,unidad,literal,celda],38):
                cell=put(s,r,col,val)
                if val is not None:cell.comment=Comment('FIX05 | Jornada '+str(data['id_jornada'])+' | '+cuenta+' | '+(fuente or 'SIN_FUENTE')+' | NO HOMOLOGADO','Concilia')
            if r==100 and cuenta=='196095001838':
                for col,f in enumerate(FUENTES,45):
                    h=next(x for x in modelo['depo'] if x['cuenta']==cuenta and x['fuente_host']==f)
                    put(s,r,col,dec(h['debe_host'])).comment=Comment('INC56-I D2 / O7 por '+f+'; fuente no seleccionada para G100.','Concilia')
            append(rep,['PARTIDA',cuenta,p['concepto'],r,p['bloque'],fuente,q,total,inter,None,None,None,None,None,None,None,estado,unidad,literal,None,None,None])
            append(mapa,[cuenta,r,p['concepto'],fuente,q,total,inter,celda,None,('INC46 '+str(unidad)+'; no imputar F/G') if regla else estado])
        su=por_resumen[cuenta];ag=dec(su['valor_origen']);ai=dec(su['intercambio']);pm=dec(su['pmd_neto_parcial'])
        append(resumen,[cuenta,c.get('franquicia'),c.get('descripcion'),ag,ai,*[_host(c,f) for f in FUENTES],dec(c.get('valor_franquicia')),c.get('fuente_host'),dec(c.get('diferencia_original')),dec(c.get('diferencia_explicada')),dec(c.get('diferencia_residual')),c.get('estado'),pm,su['pmd_calculadas'],su['pmd_pendientes']])
        for f in FUENTES:
            m=c.get('host',{}).get(f,{})
            append(host,[cuenta,f,dec(m.get('cantidad')),_host(c,f,'debe'),_host(c,f,'haber'),_host(c,f),m.get('estado')])
        append(rep,['RESUMEN_CUENTA',cuenta,c.get('descripcion') or 'Resumen contable de cuenta',None,None,su.get('fuente_origen') or c.get('franquicia'),dec(su['cantidad']),ag,ai,*[_host(c,f) for f in FUENTES],dec(c.get('valor_franquicia')),dec(c.get('diferencia_original')),dec(c.get('diferencia_explicada')),dec(c.get('diferencia_residual')),c.get('estado'),None,None,pm,su['pmd_calculadas'],su['pmd_pendientes']])
        for i,e in enumerate(c.get('evidencia_origen_v12',[]),1):
            d=e['detalle'];fu=e['fuente'];q=d.get('cantidad_operaciones',d.get('cantidad_origen'));v=d.get('vl_total',d.get('valor_origen',d.get('valor')));inter=d.get('vl_interc',d.get('intercambio_origen'));net=d.get('neto_diagnostico')
            if fu=='CREDIBANCO' and ('SIN_COINCIDENCIA' in txt(d.get('unidad_origen')) or (dec(q) or 0)<=0):v=inter=None
            append(pendientes,[cuenta,fu,d.get('concepto',d.get('codigo_operacion')),dec(q),dec(v),dec(inter),dec(net),d.get('estado',d.get('estado_conciliacion')),txt(d.get('celda') or d.get('destino') or d.get('fila_plantilla') or d.get('fila_excel'))])
            text=json.dumps(e,ensure_ascii=False,default=str,allow_nan=False)
            for pos in range(0,len(text),30000):append(evidencia,[cuenta,fu,i,text[pos:pos+30000]])
    # Restore the original section totals, but guard missing inputs and label partial.
    control=w.create_sheet('CONTROL FIX05');append(control,['Control','Resultado','Observacion'])
    for item in [('Jornada',data['id_jornada'],str(fecha)),('Cuentas',len(ids),'Una fila de resumen por cuenta'),('Partidas',sum(map(len,por.values())),'Catalogo FIX02'),('Celdas F/G escritas',len(escrituras),'No existe mapeo de naturaleza y fuente aprobado'),('Conflictos',conflictos,'No se escoge fuente arbitraria'),('Certificado','NO','No sumar HOST entre fuentes'),('Plantilla',cat['sha256'],URL_PLANTILLA),('Evidencias de cuenta',sum(len(c.get('evidencia_origen_v12',[])) for c in cuentas),'No sumar fuentes ni niveles PMD sin regla'),('Unidad','ORIGEN CRUDO','No mezclar cantidades, comisiones, intercambio, valores o fuentes HOST')]:append(control,item)
    for r,(label,ini,fin) in SECCIONES.items():
        for col in 'FG':
            rg=f'{col}{ini}:{col}{fin}';s[f'{col}{r}']=f'=IF(COUNT({rg})=0,"",SUM({rg}))';s[f'{col}{r}'].number_format=FORMATO
        put(s,r,41,'PARCIAL POR MEDIDA: ver TOTALES SECCION');append(control,[label,f'F{r}/G{r}',f'Parcial: {sum(ini<=int(x[1:])<=fin for x in escrituras)} celdas F/G de origen'])
    for r,(label,rs) in ACUMULADOS.items():
        for col in 'FG':
            refs=','.join(col+str(n) for n in rs);s[f'{col}{r}']=f'=IF(COUNT({refs})=0,"",SUM({refs}))';s[f'{col}{r}'].number_format=FORMATO
        put(s,r,41,'PENDIENTE COBERTURA Y HOMOLOGACION');append(control,[label,f'F{r}/G{r}','Parcial, no acredita cuadre'])
    s['F211']='DIF. CONTABLE'
    s['G211']='=IF(AND(AO210="COMPLETO",COUNT(F210:G210)=2),F210-G210,"")';s['G211'].number_format=FORMATO;put(s,211,41,'No calcular diferencia con totales parciales')
    s['G212']='=IF(AND(ISNUMBER(G211),ISNUMBER(J162)),G211+J162,"")';s['G212'].number_format=FORMATO;put(s,212,41,'Cierre pendiente de G211 y J162')
    # Keep independent global and pending evidence, including batch and unmapped data.
    for title,items in [('Batch',data.get('controles',[])),('Candidatos',[x for c in cuentas for x in c.get('candidatos',[])]),('Reglas',[x for c in cuentas for x in c.get('reglas',[])]),('PMD y pendientes',[data.get('evidencia_v12',{})])]:
        t=w.create_sheet(title);append(t,['Evidencia JSON no certificada'])
        for item in items:
            text=json.dumps(item,ensure_ascii=False,default=str,allow_nan=False)
            for pos in range(0,len(text),30000):append(t,[text[pos:pos+30000]])
    # Explicit, section-level subtotals from the SAME API model. Cross-source
    # totals are intentionally not computed; formulas refer to original rows.
    t=w.create_sheet('TOTALES SECCION',2);append(t,['Fila total','Seccion','Fuente / grupo','Medida','Total parcial','Filas incluidas','Partidas en alcance','Estado'])
    cache_extra={}; cache_main={}
    cols={'cantidad':'AN','valor_origen':'AL','intercambio':'AM'}
    for z in modelo['totales']:
        rr=append(t,[z['fila_total'],z['seccion'],z['grupo'],z['medida'],None,', '.join(map(str,z['filas'])),z['partidas'],z['estado']])
        if z['valor'] is not None:
            refs=','.join("'PLANTILLA (2)'!"+cols[z['medida']]+str(n) for n in z['filas'])
            t[f'E{rr}']=f'=IF(COUNT({refs})={len(z["filas"])},SUM({refs}),"")';t[f'E{rr}'].number_format=FORMATO
            cache_extra[f'E{rr}']=dec(z['valor'])
    for r in list(SECCIONES)+list(ACUMULADOS):
        for k,col in cols.items():
            zs=[z for z in modelo['totales'] if z['fila_total']==r and z['medida']==k and z['filas']]
            if len(zs)==1 and zs[0]['valor'] is not None:
                z=zs[0];refs=','.join(col+str(n) for n in z['filas']);key=col+str(r)
                s[key]=f'=IF(COUNT({refs})={len(z["filas"])},SUM({refs}),"")';s[key].number_format=FORMATO;cache_main[key]=dec(z['valor'])
    d=w.create_sheet('DEPO INC56-I');append(d,['Cuenta','Concepto','Fuente HOST','Referencia debe','Debe COP','Referencia haber','Haber COP','Estado'])
    for z in modelo['depo']:append(d,[z['cuenta'],z['concepto'],z['fuente_host'],z['referencia_debe'],dec(z['debe_host']),z['referencia_haber'],dec(z['haber_host']),z['estado']])
    append(d,['G100','O7 / D2',None,None,None,None,None,'Seleccion de fuente no acreditada; ver sumatorias por fuente'])
    append(d,['G103/G104/F105/F106','O5/O6/O8/O9',None,None,None,None,None,'Pendiente escala, poblacion y fuente aprobadas; no restar crudos'])
    agregar_depo_inc021(w,modelo['depo_inc021'])
    agregar_cobertura_depo(w,modelo['depo_inc021'])
    append(control,['DEPO INC021',modelo['depo_inc021']['estado'],'Ver DEPO INC021: referencias por fuente, no sumar ni imputar F/G'])
    agregar_proyecciones_canje(w,modelo)
    red=w.create_sheet('REDEBAN INC64');append(red,['Cuenta','Fila ESTRUCTURA','Nivel PMD','Categoria','Neto diagnostico','Estado'])
    for z in modelo['redeban']:append(red,[z['cuenta'],z['fila_excel'],z['nivel'],z['categoria'],dec(z['neto']),z['estado']])
    pmd = modelo.get('pmd_fix07')
    if pmd is not None:
        s_pmd = w.create_sheet('PMD COBERTURA')
        append(s_pmd,['Control','Valor'])
        for k,v in pmd['cobertura'].items():append(s_pmd,[k,v])
        traza = pmd.get('trazabilidad')
        if traza is not None:
            for k in ('version_catalogo','cantidad_reglas','reglas_con_candidatos','reglas_sin_candidatos_o_no_aplicables'):
                append(s_pmd,[k,traza[k]])
            for k,v in traza['estados'].items():append(s_pmd,[k,v])
            append(s_pmd,['operandos_reutilizados',len(traza['operandos_reutilizados'])])
            t=w.create_sheet('PMD TRAZA')
            append(t,['Fila ESTRUCTURA','Cuenta','Nivel','Categoria','Estado','Archivo','Linea PMD','Producto','Lado','Indice PMD','Medida','Signo','Importe origen (texto exacto)','Neto diagnostico (texto exacto)','Estado cantidad','Cantidad PMD','Cantidad plantilla'])
            for r in traza['detalle']:
                for o in r['operandos']:
                    q=next((x for x in r['cantidades'] if x['lado']==o['lado']),{})
                    for f in r['origenes']:
                        append(t,[r['fila_excel'],r['cuenta'],r['nivel'],r['categoria'],r['estado'],f['id_archivo'],f['linea'],f['producto_servicio'],o['lado'],o['indice'],o['medida'],o['signo'],o['valor'],r['neto'],q.get('estado'),q.get('cantidad_pmd'),q.get('cantidad_plantilla')])
        append(control,['PMD FIX07',pmd['cobertura']['estado'],'Ver PMD COBERTURA y PMD TRAZA si hay catalogo; cantidades A/B/C no sumables, sin homologar'])
    agregar_redeban_inc68(w,modelo['redeban_inc68'])
    agregar_visa_inc020(w,modelo['visa_inc020'])
    append(control,['Visa INC020',modelo['visa_inc020']['estado'],'VISA INC020 / VISA SS DETALLE / VISA HOST TRAZA / VSS COBERTURA; V7 es origen CAET/CANT/DEPO, no sumar ni imputar F/G'])
    append(control,['Redeban INC68',modelo['redeban_inc68']['estado'],'Ver REDEBAN INC68 y REDEBAN HOST TRAZA; no imputar F/G'])
    agregar_carta_v6(w,modelo['carta_v6'])
    agregar_hoja(w,modelo['carta_inc021'])
    agregar_subtotales(w,modelo['carta_inc021'])
    agregar_dependencias_inc021(w,modelo)
    append(control,['INC021 FIX06','DIAGNOSTICO_NO_HOMOLOGADO','Ver INC021 SUBTOTALES e INC021 DEPENDENCIAS; no imputar F/G'])
    append(control,['Carta INC021',modelo['carta_inc021']['estado'],'Ver CARTA INC021 y CARTA SUBTOTALES: aportes parciales, no imputar F/G ni sumar Carta V6'])
    un=w.create_sheet('SIN PARTIDA');append(un,['Cuenta','Concepto','Fuente','Cantidad','Valor origen','Intercambio','Estado'])
    for z in modelo['sin_partida']:append(un,[z['cuenta'],z['concepto'],z['fuente'],dec(z['cantidad']),dec(z['valor_origen']),dec(z['intercambio']),z['estado']])
    append(control,['Cobertura','PARCIAL','43 partidas de alcance; otras partidas de plantilla no se inventan'])
    append(control,['G58','INC021 VL_INTERC','Cantidad en AN; base monetaria en AM; proyeccion en AQ si hay cobertura; G58 no homologado'])
    append(control,['G100','INC56-I D2','Debe separado por fuente en AS:AU; no usar bruto DEPO'])
    append(control,['Carta V6','OBSERVACIONES 23/11/2026','Ver hoja CARTA V6; no agregar cuentas 035/107/221/843 sin alcance aprobado'])
    append(control,['Fuente reunion','23/11/2026','https://docs.google.com/document/d/1TZLERCnW80lwX_dmjWVgCvBf39YiHDXlsE9OhR7RmX4/edit'])
    adicionales,literales=recuperar_formulas(w,estructura)
    adicionales.update(cache_main)
    adicionales['G212']=None
    for t in w:
        if t is not s:estilo(t)
    rep.column_dimensions['C'].width=65;rep.column_dimensions['Q'].width=42;rep.print_title_rows='1:1'
    rep.row_dimensions[1].height=32
    for idx in range(2,rep.max_row+1):rep.row_dimensions[idx].height=34
    resumen.column_dimensions['C'].width=65;resumen.row_dimensions[1].height=32
    for idx in range(2,resumen.max_row+1):resumen.row_dimensions[idx].height=34
    # Distinguish summaries without changing numeric values.
    for row in rep.iter_rows(min_row=2):
        if row[0].value=='RESUMEN_CUENTA':
            for cell in row:cell.fill=PatternFill('solid',fgColor='D5E8F5');cell.font=Font(bold=True,color='043263',size=10)
    s.print_area=['B1:G212','AL1:AU212']
    # Open on the readable report, retaining the original template as sheet 1.
    w.active=0
    s.freeze_panes='D4'
    if "manuales_meet_07" in data:
        from app.services.fase2.manuales_meet_07 import agregar_hoja as agregar_hoja_manuales_07
        agregar_hoja_manuales_07(w,data["manuales_meet_07"])
    from app.services.fase2.cierre_meet_09_11 import calcular as calcular_cierre, agregar_hoja as agregar_cierre
    cierre = calcular_cierre(modelo["dependencias_inc021"])
    if "cierre_monetario_qa" in data and data["cierre_monetario_qa"] != cierre:
        raise ValueError("Cierre monetario incompatible")
    agregar_cierre(w, cierre)
    # Present exact backend results separately from homologated accounting.
    # Never promote partial amounts or activate historical formulas.
    append(rep, ["CIERRE PYTHON QA - NO HOMOLOGADO"])
    append(rep, ["Celda", "Estado", "Importe exacto (texto decimal)", "Operandos pendientes"])
    for fila in cierre["filas"]:
        append(rep, [fila["celda"], fila["estado"], fila["importe"], ", ".join(fila["faltantes"])])
    out=BytesIO();w.save(out);return _cache_totales(out.getvalue(),escrituras,adicionales,literales,{'xl/worksheets/sheet'+str(w.index(w['TOTALES SECCION'])+1)+'.xml':cache_extra})


def _cache_totales(contenido,escrituras,adicionales=None,literales=None,otras=None):
    # Populate caches for the explicit, audited subtotal formulas only. Excel
    # still recalculates on open; no dependency on external books or engines.
    valores=dict(escrituras); caches={}
    def sumar(refs):
        nums=[valores.get(k) for k in refs if valores.get(k) is not None]
        return sum(nums,Decimal(0)) if nums else None
    for r,(_,ini,fin) in SECCIONES.items():
        for col in 'FG':
            key=col+str(r);valores[key]=caches[key]=sumar([col+str(n) for n in range(ini,fin+1)])
    for r,(_,rs) in ACUMULADOS.items():
        for col in 'FG':
            key=col+str(r);valores[key]=caches[key]=sumar([col+str(n) for n in rs])
    caches['G211']=None  # FIX05: coverage and accounting nature are unproven
    if literales is not None:
        for ref,valor in caches.items():
            if valor is not None and evaluar_paridad_inc021(ref,escrituras,literales)!=valor:
                raise ValueError('Diferencia con formula literal INC021: '+ref)
    if adicionales:
        if set(adicionales)&set(caches):raise ValueError('Caches duplicados')
        caches.update(adicionales)
    por_hoja={'xl/worksheets/sheet1.xml':caches,**(otras or {})}
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    dest=BytesIO()
    with ZipFile(BytesIO(contenido)) as src,ZipFile(dest,'w') as out:
        for info in src.infolist():
            data=src.read(info.filename)
            if info.filename in por_hoja:
                cc=por_hoja[info.filename];root=ET.fromstring(data); encontrados=set()
                for cell in root.iter(ns+'c'):
                    ref=cell.get('r')
                    if ref not in cc:continue
                    if cell.find(ns+'f') is None:raise ValueError('Cache sin formula: '+ref)
                    val=cell.find(ns+'v')
                    if val is None:val=ET.SubElement(cell,ns+'v')
                    d=cc[ref]
                    if d is None:cell.set('t','str');val.text=''
                    elif isinstance(d,str):cell.set('t','str');val.text=d
                    else:cell.set('t','n');val.text=format(d,'f')
                    encontrados.add(ref)
                if encontrados!=set(cc):raise ValueError('Cache de totales incompleto')
                data=ET.tostring(root,encoding='utf-8',xml_declaration=True)
            out.writestr(info,data)
    return dest.getvalue()
