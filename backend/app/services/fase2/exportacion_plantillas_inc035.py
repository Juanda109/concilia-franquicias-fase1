"""INC035.3 - exportacion por jornada desde PostgreSQL, sin archivos Excel plantilla.

Los encabezados de referencia son constantes de codigo (JSON), no plantillas XLSX.
Las hojas sin homologacion incluyen evidencia tecnica en columnas separadas;
no inventan importes contables ni estados de conciliacion.
"""
import io
import json
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from app.services.fase2.exportacion_diaria_inc035 import build as build_raw

HEADERS = Path(__file__).with_name('inc035_plantillas_headers.json')
PROVENANCE = ['ID ARCHIVO', 'VERSION', 'FECHA CONTABLE', 'LINEA ORIGEN']
TECHNICAL = {
    'DEPO - Contabilidad': ['tipo_movimiento','cuenta','cuenta_de_deposito','valor_total','valor_deposito_neto','valor_intercambio','tasa_de_intercambio'],
    'REDEBAN - ESTRUCTURA': ['producto_servicio','nivel','total'],
    'VISA - MAESTRA': ['reporte','pagina','moneda_liquidacion','moneda_compensacion','fecha_reporte','concepto','valores','signos','es_control'],
}
ALIASES = {
    'no_tarjeta':'no_tarjeta','no_comprobante':'no_comprobante',
    'indicador_mo_to_o_cormecio_electro':'indicador_mo_to_o_comercio_electro',
    '017_vr_comisiones_adq_en_atms_bbv_2_888':'comision_adq_atm_2888',
    'valor_intercambio_2':'valor_intercambio_2',
}
TEXT_KEYS = {'cuenta','cuenta_de_deposito','tarjeta','no_tarjeta','bin_dest','bin_fuente','bin_destino','nivel','numero_del_registro','numero_secuencia','cod_oficina','referencia'}

def norm(value):
    s = unicodedata.normalize('NFKD',str(value or ''))
    return re.sub(r'[^a-z0-9]+','_', ''.join(c for c in s if not unicodedata.combining(c)).lower()).strip('_')

def safe(value):
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else None
    if isinstance(value, (dict,list)):
        return json.dumps(value,ensure_ascii=False,default=str)
    if isinstance(value,str) and value.startswith(('=','+','-','@')):
        return "'"+value
    return value

def project(name, labels, record):
    if name in TECHNICAL:
        # No llenar celdas contables sin mapeo acreditado.
        return [None]*len(labels)
    if name == 'REDEBAN - PMD':
        fields = [None,'producto_servicio','nivel','debito_cantidad','debito_valor',
                  'debito_comision_intercambio','debito_comision_administrativa','debito_neto',
                  'credito_cantidad','credito_valor','credito_comision_intercambio',
                  'credito_comision_administrativa','credito_neto','total',None]
        return [safe(record.get(k)) if k else None for k in fields[:len(labels)]]
    result=[]
    seen={}
    for label in labels:
        key=norm(label)
        count=seen.get(key,0)
        seen[key]=count+1
        if name=='DEPO - Revision campos' and key=='valor_intercambio' and count==1:
            key='valor_intercambio_2'
        key=ALIASES.get(key,key)
        result.append(safe(record.get(key)))
    return result

def build(journey_id:int)->bytes:
    if type(journey_id) is not int or journey_id<=0:
        raise ValueError('Jornada invalida')
    raw = load_workbook(io.BytesIO(build_raw(journey_id)),read_only=True,data_only=True)
    spec=json.loads(HEADERS.read_text(encoding='utf-8'))
    wb=Workbook();wb.remove(wb.active)
    for name,meta in spec.items():
        ws=wb.create_sheet(name)
        labels=meta['headers']
        extra=TECHNICAL.get(name,[])
        ws.append(['ESTADO CONCILIACION']+labels+PROVENANCE+['ORIGEN TECNICO: '+k.upper() for k in extra])
        src=raw[name]
        rows=src.iter_rows(values_only=True)
        source_headers=[norm(x) for x in next(rows)]
        for values in rows:
            record=dict(zip(source_headers,values))
            if not any(x is not None for x in values): continue
            # El origen no aporta estados homologados. No inferirlos.
            provenance=[record.get(norm(k)) for k in PROVENANCE]
            projected=project(name,labels,record)
            technical=[safe(record.get(k)) for k in extra]
            ws.append(['SIN EVALUAR']+projected+provenance+technical)
        ws.freeze_panes='B2';ws.auto_filter.ref=ws.dimensions
        ws.row_dimensions[1].height=42
        for idx,cell in enumerate(ws[1],1):
            cell.fill=PatternFill('solid',fgColor='12345A')
            cell.font=Font(color='FFFFFF',bold=True)
            cell.alignment=Alignment(wrap_text=True,vertical='center')
            ws.column_dimensions[get_column_letter(idx)].width=26 if idx==1 else 19
        for row in ws.iter_rows(min_row=2):
            row[0].fill=PatternFill('solid',fgColor='FFF0CF')
            for idx,c in enumerate(row[1:],1):
                field=norm(labels[idx-1]) if idx<=len(labels) else (extra[idx-len(labels)-len(PROVENANCE)-1] if idx>len(labels)+len(PROVENANCE) else '')
                if field in TEXT_KEYS and c.value is not None:
                    c.value=str(c.value);c.number_format='@'
                elif isinstance(c.value,(int,float)) and not isinstance(c.value,bool):
                    c.number_format='#,##0.00;[Red](#,##0.00);-'
    control=wb.create_sheet('CONTROL EXPORTACION')
    control.append(['JORNADA',journey_id])
    control.append(['ORIGEN','PostgreSQL: versiones vigentes y procesadas; exportacion tecnica'])
    control.append(['ESTADO','SIN EVALUAR: no se acreditan conciliaciones ni homologaciones'])
    control.append(['ESTRUCTURAS','Encabezados funcionales integrados en codigo; ninguna plantilla XLSX requerida'])
    control.append(['EVIDENCIAS','Hojas contables sin mapeo: datos persistidos en columnas ORIGEN TECNICO'])
    control.column_dimensions['A'].width=28;control.column_dimensions['B'].width=110
    from app.services.fase2.carta_integracion_v6 import consultar
    from app.services.fase2.carta_exportacion_v7 import agregar
    agregar(wb, consultar(journey_id))
    raw.close()
    output=io.BytesIO();wb.save(output)
    return output.getvalue()
