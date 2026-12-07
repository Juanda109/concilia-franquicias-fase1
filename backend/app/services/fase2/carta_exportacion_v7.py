from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
import json

def agregar(wb, resultado):
    ws=wb.create_sheet('CREDIBANCO - CARTA RESULTADO')
    ws.append(['JORNADA','FECHA','ESTADO FUENTE','CUENTA','DESTINO','VALOR EXACTO','ESTADO REGLA','CERTIFICADO','EVIDENCIAS'])
    for r in resultado['filas']:
        ws.append([resultado['id_jornada'],resultado['fecha_contable'],resultado['estado'],r['cuenta'],r['destino'],r['valor'],r['estado'],False,r['evidencia_cantidad']])
    ev=wb.create_sheet('CARTA - TRAZABILIDAD')
    ev.append(['CUENTA','DESTINO','EVIDENCIA JSON'])
    for r in resultado['filas']:
        for x in r['evidencia']:
            ev.append([r['cuenta'],r['destino'],json.dumps(x,ensure_ascii=False,default=str)])
    for hoja in (ws,ev):
        hoja.freeze_panes='A2'; hoja.auto_filter.ref=hoja.dimensions
        for c in hoja[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='12345A'); hoja.column_dimensions[get_column_letter(c.column)].width=30
