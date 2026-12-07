"""Explicit monetary projection; no inferred currency, scale or account."""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json

HOST = {'HA22', 'HA26', 'HA32'}
FIELDS = {
    **{s: ('debit', 'credit', 'balance', 'normalized_value') for s in HOST},
    **{s: ('vl_total','vl_descue','vl_interc','comision_op_exitosas','tii_recibida_emisor_visa_op_rever_ventas') for s in ('CAET','CANT')},
    'DEPO': ('valor_compra','valor_propina','valor_total','valor_descuento','valor_intercambio','valor_deposito_neto','valor_intercambio_2','tasa_de_intercambio'),
    'CARTA_COMPENSACION': ('valor_principal','valor_proceso','valor_financiacion','valor_fotocopias','valor_red','valor_depositos_electronicos','valor_total','valor_outgoing','valor_incoming'),
    'PMD': ('debito_valor','debito_comision_intercambio','debito_comision_administrativa','debito_neto','credito_valor','credito_comision_intercambio','credito_comision_administrativa','credito_neto','total'),
    'VSS': (), 'VISA_SS_INTERNATIONAL': ('importe_neto',),
}

def exact(value):
    if value is None or isinstance(value, (bool,float)) or not isinstance(value,(str,int,Decimal)):
        raise ValueError('Importe no exacto')
    try:
        n = Decimal(value)
    except InvalidOperation:
        raise ValueError('Importe invalido') from None
    if not n.is_finite():
        raise ValueError('Importe no finito')
    return n

def project(payload):
    source = payload['source_type']
    if source not in FIELDS:
        raise ValueError('Fuente excluida')
    f = payload['fields']
    ref = {k: payload[k] for k in ('journey_id','source_type','file_id','file_version','source_line')}
    ref['physical_id'] = f.get('id_carta_detalle') if source == 'CARTA_COMPENSACION' else None
    if source == 'CARTA_COMPENSACION' and (type(ref['physical_id']) is not int or ref['physical_id'] <= 0):
        raise ValueError('Carta sin identidad fisica')
    ref['account'] = f.get('account', f.get('cuenta'))
    ref['accounting_date'] = f.get('accounting_date', f.get('fecha_contable'))
    control = f.get('es_control')
    operands = [(k,f.get(k),None) for k in FIELDS[source]]
    if source == 'VSS':
        values, signs = f.get('valores'), f.get('signos')
        if not isinstance(values,list) or not isinstance(signs,list) or len(values)!=len(signs):
            # F3-INC035-FIX01: preserve documentary evidence.
            identity = [
                ref[k] for k in (
                    'journey_id', 'source_type', 'file_id',
                    'file_version', 'source_line', 'physical_id'
                )
            ] + ['valores']
            return [{
                **ref,
                'evidence_id': sha256(
                    json.dumps(identity).encode()
                ).hexdigest(),
                'field': 'valores',
                'amount': None,
                'sign': None,
                'currency': None,
                'settlement_currency': f.get('moneda_liquidacion'),
                'clearing_currency': f.get('moneda_compensacion'),
                'status': 'OPERANDOS_VSS_INCONSISTENTES',
                'comparable': False,
            }]
        operands = [(f'valores[{i}]',v,signs[i]) for i,v in enumerate(values)]
    rows=[]
    for field,value,sign in operands:
        if value is None: continue
        state = 'PENDIENTE_HOMOLOGACION'
        if source == 'DEPO': state='ESCALA_PENDIENTE'
        if source == 'VSS': state='SIGNO_Y_CONCEPTO_PENDIENTES'
        if control is True: state='CONTROL_NO_SUMABLE'
        if field == 'balance': state='SALDO_NO_SUMABLE'
        try: amount=str(exact(value))
        except ValueError: amount=None; state='IMPORTE_INVALIDO'
        identity = [ref[k] for k in ('journey_id','source_type','file_id','file_version','source_line','physical_id')] + [field]
        rows.append({**ref,'evidence_id':sha256(json.dumps(identity).encode()).hexdigest(), 'field':field,'amount':amount,'sign':sign,'currency':f.get('moneda') if source=='VISA_SS_INTERNATIONAL' else None,'settlement_currency':f.get('moneda_liquidacion') if source=='VSS' else None,'clearing_currency':f.get('moneda_compensacion') if source=='VSS' else None,'status':state,'comparable':False})
    return rows

def account_projection(diagnostic, direct):
    keys={(e['source_type'],e['file_id'],e['file_version'],e['source_line'],e.get('physical_id')) for e in direct}
    result=[]
    for wrapper in diagnostic['diagnostic_report']['records']:
        p=wrapper['payload']; f=p['fields']
        key=(p['source_type'],p['file_id'],p['file_version'],p['source_line'],f.get('id_carta_detalle') if p['source_type']=='CARTA_COMPENSACION' else None)
        if key in keys: result.extend(project(p))
    return result
