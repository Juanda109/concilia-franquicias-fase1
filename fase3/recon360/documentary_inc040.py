"""Read-only reuse of F2 documentary services; never assign totals to accounts."""
from decimal import Decimal


def documentary(journey, franchise, sources, *, visa=None, carta=None):
    ids = dict(sources)
    result = {'status': 'SIN_FUENTE_DOCUMENTAL', 'rows': [], 'certified': False}
    if franchise == 'VISA' and 'VSS' in ids:
        if visa is None:
            from app.api.visa_documental_inc018 import consultar_visa_documental as visa
        from fastapi import HTTPException
        try:
            data = visa(journey)
        except (HTTPException, ValueError, LookupError):
            return dict(result, status='VSS_DOCUMENTAL_NO_DISPONIBLE')
        if data['id_jornada'] != journey or data['id_archivo'] != ids['VSS'] or data['certificado'] is not False:
            raise ValueError('Referencia VSS inconsistente')
        summary = data['resumen_monetario']
        for field, currency in [('liquidacion_neta_usd','USD'), ('interchange_neto_usd','USD'), ('clearing_ventas_cop','COP'), ('liquidacion_neta_cop','COP')]:
            result['rows'].append({'source':'VSS','file_id':ids['VSS'],'concept':field,'amount':summary[field],'currency':currency,'status':summary['estado_conversion'] if field=='liquidacion_neta_cop' else 'DOCUMENTAL_NO_HOMOLOGADO','trm_version':summary['trm_version'] if field=='liquidacion_neta_cop' else None})
        result['status']='VSS_DOCUMENTAL_NO_HOMOLOGADO'
    elif franchise == 'CREDIBANCO' and 'CARTA_COMPENSACION' in ids:
        if carta is None:
            from app.services.fase2.carta_integracion_v6 import consultar as carta
        try:
            data=carta(journey)
        except (ValueError, LookupError):
            return dict(result,status='CARTA_DOCUMENTAL_NO_DISPONIBLE')
        if data['id_jornada'] != journey or data['certificado'] is not False:
            raise ValueError('Referencia Carta inconsistente')
        for row in data['filas']:
            result['rows'].append({'source':'CARTA_COMPENSACION','file_id':None,'concept':row['destino'],'amount':row['valor'],'currency':None,'status':row['estado'],'account_reference':row['cuenta'],'evidence_count':row['evidencia_cantidad']})
        result['status']=data['estado']
    return result
