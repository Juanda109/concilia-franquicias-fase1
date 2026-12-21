"""INC035: exportacion diaria de datos persistidos, sin certificar conciliaciones.
No modifica la base de datos. Las hojas de detalle son vistas tecnicas de origen.
"""
import io
from collections import Counter
from datetime import date
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from psycopg.rows import dict_row
from app.repositories.database import connection

SOURCES = {
    'CAET': ('con_canje_detalle', 'CAET'),
    'CANT': ('con_canje_detalle', 'CANT'),
    'DEPO - Revision campos': ('con_depo_detalle', 'DEPO'),
    'DEPO - Contabilidad': ('con_depo_detalle', 'DEPO'),
    'REDEBAN - PMD': ('con_pmd_detalle', 'PMD'),
    'REDEBAN - ESTRUCTURA': ('con_pmd_detalle', 'PMD'),
    'VISA - MAESTRA': ('con_vss_detalle', 'VSS'),
}
# Estas hojas conservan campos persistidos, no reproducen formulas de las plantillas.
# La hoja ESTRUCTURA no atribuye cuentas a PMD sin homologacion documentada.
COLUMNS = {
    'CAET': ['linea_origen','tx','bin_dest','tipo','fecha_canje','ofi','vl_total','vl_descue','vl_interc','comision_op_exitosas','cuenta'],
    'CANT': ['linea_origen','tx','bin_dest','tipo','fecha_canje','ofi','vl_total','vl_descue','vl_interc','comision_op_exitosas','cuenta'],
    'DEPO - Revision campos': ['linea_origen','tipo_movimiento','bin_fuente','bin_destino','fecha_del_canje','cuenta','valor_total','valor_intercambio','tasa_de_intercambio'],
    'DEPO - Contabilidad': ['linea_origen','tipo_movimiento','cuenta','cuenta_de_deposito','valor_total','valor_deposito_neto','valor_intercambio','tasa_de_intercambio'],
    'REDEBAN - PMD': ['linea_origen','producto_servicio','nivel','es_control','debito_cantidad','debito_valor','debito_comision_intercambio','debito_comision_administrativa','debito_neto','credito_cantidad','credito_valor','credito_comision_intercambio','credito_comision_administrativa','credito_neto','total'],
    'REDEBAN - ESTRUCTURA': ['linea_origen','producto_servicio','nivel','total'],
    'VISA - MAESTRA': ['linea_origen','reporte','pagina','moneda_liquidacion','moneda_compensacion','fecha_reporte','concepto','valores','signos','es_control'],
}

def _value(v):
    if isinstance(v, Decimal):
        return float(v) if v.is_finite() else None
    if isinstance(v, (dict,list)):
        import json
        return json.dumps(v,ensure_ascii=False,default=str)
    if isinstance(v,str) and v.startswith(('=','+','-','@')):
        return "'"+v
    return v

def build(journey_id:int)->bytes:
    if type(journey_id) is not int or journey_id<=0:
        raise ValueError('Jornada invalida')
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SELECT fecha_contable FROM public.con_jornada WHERE id_jornada=%s',(journey_id,))
            journey=cur.fetchone()
            if not journey: raise LookupError('Jornada inexistente')
            cur.execute('''SELECT a.tipo_archivo, a.id_archivo, v.numero_version
              FROM public.con_insumo_esperado e
              JOIN public.con_insumo_archivo_version v ON v.id_insumo_esperado=e.id_insumo_esperado
              JOIN public.con_archivo_carga a ON a.id_archivo=v.id_archivo
              WHERE e.id_jornada=%s AND v.estado_version='VIGENTE' AND a.estado='PROCESADO'
              ORDER BY a.tipo_archivo,a.id_archivo''',(journey_id,))
            files=cur.fetchall()
            by_type={}
            for f in files:
                if f['tipo_archivo'] in by_type: raise ValueError('Fuente vigente ambigua: '+f['tipo_archivo'])
                by_type[f['tipo_archivo']]=f
            wb=Workbook();wb.remove(wb.active)
            for name,(table,source) in SOURCES.items():
                ws=wb.create_sheet(name)
                columns=COLUMNS[name]
                headers=['ESTADO CONCILIACION','ID ARCHIVO','VERSION','FECHA CONTABLE']+[c.upper() for c in columns]
                ws.append(headers)
                f=by_type.get(source)
                if f:
                    # Table and columns are constants from this module, never user input.
                    cur.execute(f'SELECT {", ".join(columns)} FROM public.{table} WHERE id_archivo=%s ORDER BY linea_origen',(f['id_archivo'],))
                    for record in cur:
                        ws.append(['SIN EVALUAR',f['id_archivo'],f['numero_version'],journey['fecha_contable']]+[_value(record[c]) for c in columns])
                ws.freeze_panes='E2';ws.auto_filter.ref=ws.dimensions
                for cell in ws[1]:
                    cell.fill=PatternFill('solid',fgColor='12345A');cell.font=Font(color='FFFFFF',bold=True)
                    cell.alignment=Alignment(wrap_text=True,vertical='center')
                ws.row_dimensions[1].height=34
                ws.column_dimensions['A'].width=24
                for i in range(2,len(headers)+1): ws.column_dimensions[get_column_letter(i)].width=19
                for row in ws.iter_rows(min_row=2):
                    row[0].fill=PatternFill('solid',fgColor='FFF0CF')
                    for c in row:
                        if isinstance(c.value,float): c.number_format='#,##0.00;[Red](#,##0.00);-'
                        if c.column>4 and (c.column-5)<len(columns) and columns[c.column-5] in {'cuenta','cuenta_de_deposito','bin_dest','bin_fuente','bin_destino','nivel'}:
                            c.number_format='@'
            ws=wb.create_sheet('CONTROL EXPORTACION')
            ws.append(['JORNADA',journey_id]);ws.append(['FECHA CONTABLE',journey['fecha_contable']])
            ws.append(['ALCANCE','Datos persistidos de fuentes vigentes; NO certifica conciliacion'])
            ws.append(['ESTADO','SIN EVALUAR: no se ha consultado un motor de conciliacion homologado'])
            ws.append(['NOTA','Las hojas tecnicas no sustituyen las formulas originales de las plantillas'])
            for f in files: ws.append([f['tipo_archivo'],f['id_archivo'],f['numero_version']])
            ws.column_dimensions['A'].width=26;ws.column_dimensions['B'].width=85
    output=io.BytesIO();wb.save(output);return output.getvalue()
