"""Technical report parsing, independent of the functional input registry."""
import hashlib
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

REPORTS = {'MRLS7801': 'PMRD8000', 'MRLS7802': 'PMRD8000', 'MPLS5434': 'PMPD1322', 'MPLS5435': 'PMPD1322'}
GROUPS = {'ADQUIRIENTEAMERICA', 'ADQUIRIENTEVISA', 'EMISORTD', 'EMISORTC'}
FIELDS = ('operaciones', 'propinas', 'total', 'descuento', 'intercambio')


def identify(name):
    parts = Path(name).name.upper().split('.')
    aliases = {'MPLC5434':'MPLS5434','MPLC5435':'MPLS5435','MRLC7801':'MRLS7801'}
    found = [aliases.get(r,r) for r in parts if r in REPORTS or r in aliases]
    if len(found) != 1:
        raise ValueError('Reporte tecnico fuera de alcance o ambiguo')
    return found[0]


def amount(value):
    value = value.strip()
    if not value:
        return None
    if not re.fullmatch(r'-?(?:\d+|\d{1,3}(?:,\d{3})+)\.\d{2}', value):
        raise ValueError('Formato monetario no reconocido')
    return str(Decimal(value.replace(',', '')))


def parse_report(path):
    path = Path(path)
    report = identify(path.name)
    if report == 'MRLS7802':
        from app.parsers.pmrd_detalle_meet import parse_detail
        return parse_detail(path.read_bytes())
    if report != 'MRLS7801':
        return parse_incidence(path, report)
    raw = path.read_bytes()
    lines = raw.splitlines()
    if not lines or any(len(line) != 133 for line in lines):
        raise ValueError('Longitud fisica distinta de 133 bytes')
    rows = [line.replace(b'\x00', b' ').decode('ascii') for line in lines]
    if not any('MRLS7801' in row for row in rows):
        raise ValueError('Encabezado MRLS7801 ausente')
    dates = {datetime.strptime(m.group(1), '%d-%m-%Y').date().isoformat()
             for row in rows for m in re.finditer(r'CANJE ENVIADO DEL (\d{2}-\d{2}-\d{4})', row)}
    if len(dates) != 1:
        raise ValueError('Fecha de canje ausente o ambigua')
    group = None
    totals = []
    details = []
    warnings = []
    page = None
    pending = None
    consumed = set()
    for i, row in enumerate(rows):
        if i in consumed:
            continue
        match = re.search(r'PAGINA:\s*(\d+)', row)
        if match:
            page = int(match.group(1))
        label = ''.join(row[1:38].split())
        if label in GROUPS:
            group = label
        if label in GROUPS or 'MRLS7801' in row:
            if pending:
                warnings.append({'linea': pending[1], 'motivo': 'CONCEPTO_SIN_IMPORTES'})
                pending = None
        if label != 'TOTAL':
            if group is None or label in GROUPS or any(x in row for x in ('MRLS7801', 'FECHA:', 'CANJE ENVIADO', 'GENERACION ARCHIVO', 'VLR.', 'DETALLE')):
                continue
            concept = row[1:31].strip()
            count = row[31:38].strip()
            if concept and not row[31:].strip() and re.fullmatch(r'[A-Z][A-Z 0-9/.-]+', concept):
                if pending:
                    warnings.append({'linea': pending[1], 'motivo': 'CONCEPTO_SIN_IMPORTES'})
                pending = (concept, i+1)
                continue
            if count.isdigit() and (concept or pending):
                name, start = (concept, i+1) if concept else pending
                if i+1 >= len(rows):
                    raise ValueError('Detalle sin continuacion IVA')
                continuation = rows[i+1]
                if continuation[:57].strip() or continuation[76:].strip():
                    raise ValueError('Continuacion IVA de detalle no reconocida')
                values = {field: amount(row[a:b]) for field,a,b in zip(FIELDS,(38,57,76,95,114),(57,76,95,114,133))}
                values['iva'] = amount(continuation[57:76])
                if any(v is None for v in values.values()):
                    raise ValueError('Detalle monetario incompleto')
                details.append(dict(grupo=group, concepto=name, cantidad=int(count), pagina=page, linea_concepto=start, linea_origen=i+1, linea_iva=i+2, **values))
                consumed.add(i+1)
                pending = None
            continue
        if pending:
            warnings.append({'linea': pending[1], 'motivo': 'CONCEPTO_SIN_IMPORTES'})
            pending = None
        if group is None or i+1 >= len(rows):
            raise ValueError('Total sin agrupacion o continuacion')
        continuation = rows[i+1]
        if continuation[:57].strip() or continuation[76:].strip():
            raise ValueError('Continuacion IVA no reconocida')
        values = {field: amount(row[start:end]) for field, start, end in
                  zip(FIELDS, (38,57,76,95,114), (57,76,95,114,133))}
        values['iva'] = amount(continuation[57:76])
        consumed.add(i+1)
        totals.append({'pagina': page, 'grupo': group, 'linea_origen': i+1, 'linea_iva': i+2, **values})
    if not totals or any(t[f] is None for t in totals for f in (*FIELDS, 'iva')):
        raise ValueError('Sin totales reconocidos')
    if len({t['grupo'] for t in totals}) != len(totals):
        raise ValueError('Totales repetidos')
    return {'reporte': report, 'proceso': REPORTS[report], 'sha256': hashlib.sha256(raw).hexdigest(),
            'fecha_canje': dates.pop(), 'registros_fisicos': len(lines), 'bytes_nul': raw.count(b'\x00'),
            'estado': 'PROCESADO', 'totales': totals, 'detalles': details,
            'advertencias': warnings, 'layout_detalle': 'TOTALES_Y_CONCEPTOS'}


def parse_incidence(path, report):
    raw = path.read_bytes()
    lines = raw.splitlines()
    if not lines or len({len(x) for x in lines}) != 1 or len(lines[0]) not in (132,133):
        raise ValueError('Longitud de incidencia invalida')
    offset = len(lines[0])-132
    if offset and any(x[:1] not in (b' ', b'0', b'1', b'-', b'+') for x in lines):
        raise ValueError('Control de impresion invalido')
    rows = [x[offset:].replace(b'\x00',b' ').decode('ascii') for x in lines]
    if not any(report in r for r in rows):
        raise ValueError('Encabezado ausente')
    details=[]; pending=None; page=None
    report_dates=set(); warnings=[]
    for i,r in enumerate(rows,1):
        if not r.strip(): continue
        for m in re.finditer(r'FECHA:\s*(\d{2}-\d{2}-\d{4})',r):
            if m.group(1)=='00-00-0000':
                warnings.append({'linea':i,'motivo':'FECHA_REPORTE_NULA'})
            else:
                report_dates.add(datetime.strptime(m.group(1),'%d-%m-%Y').date().isoformat())
        if report in r:
            if pending is not None: raise ValueError('Incidencia sin comercio')
            m=re.search(r'PAGINA:\s*(\d+)',r)
            if m: page=int(m.group(1))
            continue
        if pending is not None:
            if r[:15].strip() or r[40:].strip(): raise ValueError('Continuacion invalida')
            pending.update(comercio=r[15:40].strip(),linea_comercio=i)
            details.append(pending); pending=None; continue
        if r[:10].strip().isdigit():
            if any(r[a:b].strip() for a,b in [(10,15),(38,41),(45,49),(58,61),(80,89),(99,106),(123,126),(128,132)]): raise ValueError('Separadores invalidos')
            fecha=datetime.strptime(r[89:99],'%Y-%m-%d').date().isoformat() if re.fullmatch(r'\d{4}-\d{2}-\d{2}',r[89:99]) else datetime.strptime(r[89:99],'%d-%m-%Y').date().isoformat()
            importe=amount(r[106:123]); ref=r[15:38].strip()
            if importe is None or not ref or not r[41:45].strip(): raise ValueError('Incidencia incompleta')
            pending=dict(consecutivo=int(r[:10]),referencia=ref,codigo_incidencia=r[41:45].strip(),razon=r[49:58].strip(),tarjeta_ultimos4=r[61:80].strip()[-4:],fecha_operacion=fecha,importe=importe,codigo_operacion=r[126:128].strip(),pagina=page,linea_origen=i)
    if pending is not None or not details: raise ValueError('Sin incidencias completas')
    return dict(reporte=report,proceso=REPORTS[report],sha256=hashlib.sha256(raw).hexdigest(),fecha_canje=None,registros_fisicos=len(lines),estado='PROCESADO',detalles=details,layout_detalle='INCIDENCIAS_COBOL', fecha_reporte=next(iter(report_dates)) if len(report_dates)==1 else None, advertencias=warnings)
