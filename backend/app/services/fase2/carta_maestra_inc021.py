"""Transport of existing Carta INC021 evidence; no accounting imputation or DB access."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import re
from app.services.fase2.reglas_plantilla_maestra import REGLAS_CARTA
from app.services.fase2.carta_inc021 import VERSION, MAPA

CALCULADO = 'CALCULADO_LITERAL_NO_HOMOLOGADO'
SIN_MOV = 'SIN_COINCIDENCIA_LITERAL_NO_ACREDITA_MOVIMIENTO'
DERIVADO = 'CALCULADO_DERIVADO_NO_HOMOLOGADO'
FORMULA_G95 = '=+IF(F95<0,F95*1,0)'


def _decimal(v):
    if not isinstance(v, str) or not re.fullmatch(r'-?\d+(?:\.\d+)?(?:[eE][+-]?\d{1,2})?', v):
        raise ValueError('Importe Carta INC021 no decimal exacto')
    try:
        d = Decimal(v)
    except InvalidOperation as exc:
        raise ValueError('Importe Carta INC021 invalido') from exc
    if not d.is_finite():
        raise ValueError('Importe Carta INC021 no finito')
    return d


def preparar(inc, jornada, fecha):
    """Validate all twelve identities and derive G95 without imputing F/G."""
    if inc is None:
        return dict(estado='SIN_CONTRATO_INC021', reglas=[], certificado=False)
    if not isinstance(inc, dict) or inc.get('certificado') is not False or inc.get('version') != VERSION:
        raise ValueError('Contrato Carta INC021 incompatible')
    estado = inc.get('estado')
    if not isinstance(estado, str) or not estado:
        raise ValueError('Estado Carta INC021 ausente')
    reglas = inc.get('reglas')
    if not isinstance(reglas, list):
        raise ValueError('Reglas Carta INC021 invalidas')
    if estado != CALCULADO:
        if reglas:
            raise ValueError('Carta pendiente con importes')
        return dict(estado=estado, version=VERSION, reglas=[], certificado=False)
    if (inc.get('id_jornada') != jornada or inc.get('fecha_contable') != fecha
            or type(inc.get('id_archivo')) is not int or inc['id_archivo'] <= 0
            or not re.fullmatch(r'[a-f0-9]{64}', str(inc.get('sha256')))
            or not isinstance(inc.get('hoja_origen'), str) or not inc['hoja_origen']):
        raise ValueError('Procedencia Carta INC021 incompatible')
    if len(reglas) != len(REGLAS_CARTA) or any(not isinstance(r, dict) or not isinstance(r.get('celda'),str) for r in reglas):
        raise ValueError('Cobertura Carta INC021 incompleta')
    por = {r.get('celda'): r for r in reglas}
    if set(por) != set(REGLAS_CARTA):
        raise ValueError('Destinos Carta INC021 invalidos o duplicados')
    fuente = {k: inc[k] for k in ('id_archivo','id_jornada','fecha_contable','sha256','hoja_origen','version')}
    filas = []
    for celda, (cuenta, formula) in REGLAS_CARTA.items():
        r = por[celda]
        lineas = r.get('lineas_origen')
        if (r.get('cuenta') != cuenta or r.get('formula') != formula or r.get('columna') != MAPA[celda][1]
                or r.get('certificado') is not False or r.get('certificable') is True
                or not isinstance(lineas, list) or any(type(n) is not int or n <= 0 for n in lineas)
                or len(set(lineas)) != len(lineas)
                or r.get('estado') != (CALCULADO if lineas else SIN_MOV)):
            raise ValueError('Regla Carta INC021 incompatible: '+celda)
        d = _decimal(r.get('valor'))
        if not lineas and d != 0:
            raise ValueError('Importe sin coincidencia literal: '+celda)
        filas.append(dict(celda=celda, cuenta=cuenta, formula=formula, columna=r['columna'],
                          valor=format(d,'f'), estado=r['estado'], lineas_origen=list(lineas),
                          dependencias=[], fila=int(celda[1:]), certificado=False, **fuente))
    f95 = next(x for x in filas if x['celda']=='F95')
    d = _decimal(f95['valor'])
    # An absent source is not a zero. F95 normally has mandatory cargo coverage.
    filas.append(dict(f95, celda='G95', formula=FORMULA_G95, columna=None,
                      valor=format(min(d,Decimal(0)),'f') if f95['estado']==CALCULADO else None,
                      estado=DERIVADO if f95['estado']==CALCULADO else 'PENDIENTE_F95_SIN_EVIDENCIA',
                      dependencias=['F95']))
    return dict(estado=estado, reglas=filas, certificado=False, **fuente)


def proyectar(data, catalogo):
    """Consume the V12 envelopes exactly once, including out-of-universe rules."""
    meta = deepcopy(data.get('evidencia_v12', {}).get('carta_inc021',
                    dict(estado='SIN_CONTRATO_INC021', certificado=False)))
    if not isinstance(meta,dict) or meta.get('certificado') is not False:
        raise ValueError('Carta INC021 certificada inesperadamente')
    ids = {str(c['cuenta']) for c in data['cuentas']}
    reglas = []
    grupos = [(str(c['cuenta']), c.get('evidencia_origen_v12', [])) for c in data['cuentas']]
    grupos.append((None,data.get('evidencia_v12', {}).get('sin_cuenta', [])))
    for cuenta, evidencias in grupos:
        for e in evidencias:
            if e.get('fuente') != 'CARTA_INC021':
                continue
            r = e['detalle']
            if (not isinstance(r,dict) or not isinstance(r.get('celda'),str)
                    or e.get('certificado') is not False or e.get('homologado') is not False
                    or r.get('certificado') is not False or r.get('certificable') is True
                    or (cuenta is None and r.get('cuenta') in ids)
                    or (cuenta is not None and r.get('cuenta') != cuenta)):
                raise ValueError('Evidencia Carta INC021 mal clasificada')
            reglas.append(deepcopy(r))
    if meta.get('estado') != CALCULADO:
        if reglas:
            raise ValueError('Carta INC021 sin cobertura')
        return dict(meta, reglas=[])
    if meta.get('id_jornada') != data['id_jornada'] or meta.get('fecha_contable') != data['fecha_contable']:
        raise ValueError('Jornada Carta INC021 incompatible')
    # Revalidate the contract and recompute G95. Never trust an injected derived value.
    externas = [r for r in reglas if r.get('celda') != 'G95']
    canon = preparar(dict(meta, reglas=externas),data['id_jornada'],data['fecha_contable'])['reglas']
    por = {r.get('celda'):r for r in reglas}
    if len(reglas)!=len(canon) or len(por)!=len(canon) or any(por.get(r['celda'])!=r for r in canon):
        raise ValueError('Proyeccion Carta INC021 alterada o duplicada')
    for r in canon:
        ps = [p for p in catalogo['filas'] if p.get('fila')==r['fila'] and p.get('tipo')=='CUENTA']
        if len(ps)!=1 or ps[0]['cuenta']!=r['cuenta'] or ps[0].get('formula_'+r['celda'][0])!=r['formula']:
            raise ValueError('Destino Carta INC021 distinto del catalogo: '+r['celda'])
        r.update(concepto=ps[0]['concepto'], en_catalogo=r['cuenta'] in ids)
    return dict(meta, reglas=canon)


def agregar_hoja(w, carta):
    """Exact decimal text and literal formulas; never create active external links."""
    s = w.create_sheet('CARTA INC021')
    s.append(['Cuenta','Celda','Concepto','Importe literal (texto decimal)','Estado','Lineas origen',
              'Dependencias','En catalogo de 29','Formula original (texto)','Archivo','Jornada',
              'Fecha contable','Hoja origen','SHA256','Version','Certificado'])
    for r in carta['reglas']:
        s.append([r['cuenta'],r['celda'],r['concepto'],r['valor'],r['estado'],', '.join(map(str,r['lineas_origen'])),
                  ', '.join(r['dependencias']),'SI' if r['en_catalogo'] else 'NO - REFERENCIA EXTERNA',r['formula'],
                  r['id_archivo'],r['id_jornada'],r['fecha_contable'],r['hoja_origen'],r['sha256'],r['version'],'NO'])
        s.cell(s.max_row,9).data_type='s'
    if not carta['reglas']:
        s.append([None,None,None,None,carta['estado']])
    return s
