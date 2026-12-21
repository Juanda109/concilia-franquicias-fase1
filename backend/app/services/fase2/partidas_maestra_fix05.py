"""FIX05: shared diagnostic projection. No accounting approval or DB access.
Existing V67/INC46, Visa V7, INC64 and Carta V6 results are inputs.
Amounts in different measures, currencies or populations are never merged.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
import json
from app.services.fase2.totales_credibanco_inc46_fix import proyectar_medida_actual, regla_medida_actual
from app.services.fase2.integracion_depo_inc56i import (
    normalizar_sumifs_host, construir_evidencia_contable, CUENTAS_DEPO_APROBADAS,
)
from app.services.fase2.formulas_credibanco_inc45 import verificar_catalogo
from app.services.fase2.carta_maestra_inc021 import proyectar as proyectar_carta
from app.services.fase2.depo_maestra_inc021 import proyectar as proyectar_depo
from app.services.fase2.dependencias_maestra_inc021 import construir as dependencias_inc021
from app.services.fase2.redeban_maestra_inc68 import preparar as preparar_redeban
from app.services.fase2.trazabilidad_pmd_fix07 import preparar as preparar_pmd

from app.services.fase2.visa_maestra_inc020 import preparar as preparar_visa

CATALOGO = Path(__file__).with_name('catalogo_plantilla_maestra_v13.json')
INC44 = Path(__file__).resolve().parents[4] / 'catalogo_credibanco_inc44.json'
FUENTES = ('HA22','HA26','HA32')
SECCIONES = {42:('CUADRE CANJE MANUAL',6,41),56:('CUADRE CANJE ELECTRONICO',43,55),98:('TOTAL CANJE RECIBIDO',57,97),122:('TOTAL DEPOSITOS ELECTRONICOS',100,121),134:('TOTAL CANJE INTERNAL ENVIADO',126,133),207:('TOTAL CANJE INTERNAL RECIBIDO',135,206)}


def texto(v): return str(v if v is not None else '').strip()


def numero(v):
    if v is None or v == '' or isinstance(v,bool): return None
    try: n=Decimal(str(v))
    except (InvalidOperation,ValueError,TypeError): return None
    return format(n,'f') if n.is_finite() else None


def positivo(v):
    n=numero(v)
    return n is not None and Decimal(n)>0


def host(c,f,campo):
    m=c.get('host',{}).get(f,{})
    return numero(m.get(campo)) if m.get('estado')=='CON_MOVIMIENTOS' and positivo(m.get('cantidad')) else None


def _grupo(e):
    d=e['detalle']; f=e['fuente']
    if f=='CREDIBANCO':
        if 'SIN_COINCIDENCIA' in texto(d.get('unidad_origen')) or not positivo(d.get('cantidad_operaciones')):return None
        return d.get('insumo') if d.get('insumo') in ('CAET/CANT','DEPO') else None
    if f=='VISA_V7' and d.get('estado')=='ORIGEN_CALCULADO_PENDIENTE_HOMOLOGACION':return 'VISA_V7:'+texto(d.get('medida'))
    return None


def _medidas(e):
    d=e['detalle']; f=e['fuente']
    if f=='CREDIBANCO':return (numero(d.get('cantidad_operaciones')),numero(d.get('vl_total')),numero(d.get('vl_interc')))
    return (numero(d.get('cantidad_origen')),numero(d.get('valor_origen')),numero(d.get('intercambio_origen')))


def _inc46(p, e, cat):
    """Use the shared INC021 projection; never read B as monetary amount."""
    identidad = regla_medida_actual(p)
    if identidad is None or not e or e['fuente'] != 'CREDIBANCO' or e['detalle'].get('insumo') != 'CAET/CANT':
        return None
    d = e['detalle']
    proyectado = d.get('proyeccion_inc021')
    if proyectado is not None:
        celda, medida = identidad
        if (proyectado.get('celda') != celda or proyectado.get('unidad') != 'IMPORTE_' + medida
                or proyectado.get('certificado') is not False or proyectado.get('cuenta') != p['cuenta']
                or proyectado.get('concepto') != p['concepto']):
            raise ValueError('Proyeccion INC021 incompatible con partida')
        return dict(proyectado)
    # Evidencia legacy: solo base cruda, sin afirmar cobertura o ajuste.
    q,v,i = _medidas(e)
    filas = [{'A':p['concepto'],'B':q,'C':i,'D':v}] if _grupo(e) else []
    return proyectar_medida_actual(p, filas, cobertura=False)


def _matches(c,p,ps):
    result=[]
    for e in c.get('evidencia_origen_v12',[]):
        if e.get('certificado') is not False or e.get('homologado') is not False:raise ValueError('Evidencia no diagnostica')
        d=e['detalle']; f=e['fuente']; r=p['fila']
        if f=='CREDIBANCO' and texto(d.get('cuenta'))==p['cuenta'] and texto(d.get('concepto'))==texto(p['concepto']):
            fila=d.get('fila_plantilla')
            if (fila is not None and str(fila)==str(r)) or (fila is None and d.get('insumo')=='DEPO' and sum(texto(x['concepto'])==texto(p['concepto']) for x in ps)==1):result.append(e)
        if f=='VISA_V7' and texto(d.get('cuenta'))==p['cuenta'] and d.get('celda') in ('F'+str(r),'G'+str(r)):result.append(e)
    return result


def _valor_carta(c,p,literales):
    r=p['fila']; out=[]
    nuevos=[x for x in literales if x['cuenta']==p['cuenta'] and x['fila']==r]
    destinos={x['celda'] for x in nuevos}
    for x in nuevos:
        out.append(dict(destino=x['celda'],valor=x['valor'],estado=x['estado'],fuente='CARTA_INC021',certificado=False))
    for e in c.get('evidencia_origen_v12',[]):
        if e['fuente']!='CARTA_V6':continue
        d=e['detalle']
        if texto(d.get('cuenta'))==p['cuenta'] and str(d.get('fila_referencia'))==str(r):
            if d.get('destino') not in destinos:
                out.append({'destino':d.get('destino'),'valor':numero(d.get('valor')),'estado':d.get('estado')})
    return out


def _subtotal(filas, campo, grupo):
    # A single result is safe as a partial subtotal. Distinct V67 A keys
    # prove disjoint populations within CAET/CANT, not between source families.
    rs=[r for r in filas if r.get(campo) is not None]
    if not rs:return None,[],'SIN_EVIDENCIA'
    claves=[r.get('clave_poblacion') for r in rs]
    if len(rs)>1 and (grupo!='CAET/CANT' or any(not k for k in claves) or len(set(claves))!=len(claves)):
        return None,[r['fila'] for r in rs],'PENDIENTE_NO_DUPLICIDAD'
    return format(sum((Decimal(r[campo]) for r in rs),Decimal(0)),'f'),[r['fila'] for r in rs],'PARCIAL_NO_HOMOLOGADO'


def construir(data, catalogo=CATALOGO, inc44=INC44, *, ajustes_red=None):
    if data.get('certificado') is not False:raise ValueError('Solo diagnostico')
    cs=data['cuentas']; ids=[texto(c['cuenta']) for c in cs]
    if len(ids)!=29 or len(set(ids))!=29 or not all(i.isdigit() for i in ids):raise ValueError('Universo contable incompatible')
    cat=json.loads(Path(catalogo).read_text(encoding='utf-8')); reg=json.loads(Path(inc44).read_text(encoding='utf-8-sig')); verificar_catalogo(reg)
    carta_inc021=proyectar_carta(data,cat)
    depo_inc021=proyectar_depo(data,cat)
    por=defaultdict(list)
    for p in cat['filas']:
        if p.get('tipo')=='CUENTA' and p.get('cuenta') in ids:por[p['cuenta']].append(p)
    if len({p['fila'] for ps in por.values() for p in ps})!=sum(map(len,por.values())):raise ValueError('Fila de plantilla duplicada')
    pmd = preparar_pmd(data.get('evidencia_v12',{}).get('pmd_fix07'),data['id_jornada'],data['fecha_contable'])
    traza_pmd = pmd.get('trazabilidad') if pmd else None
    trazas = {r['fila_excel']:r for r in traza_pmd['detalle']} if traza_pmd else {}
    reusos = {n for r in traza_pmd['operandos_reutilizados'] for n in r['filas']} if traza_pmd else set()
    partidas=[]; resumen=[]; redeban=[]; sin_partida=[]; host_depo=[]; carta_v6=[]
    for c in cs:
        cuenta=texto(c['cuenta']);ps=por[cuenta]; asignados=set(); conflictos=set()
        for p in ps:
            es=_matches(c,p,ps); e=es[0] if len(es)==1 else None
            carta=_valor_carta(c,p,carta_inc021['reglas'])
            if len(es)>1:conflictos.update(id(x) for x in es)
            if e:asignados.add(id(e))
            grupo=_grupo(e) if e else None
            q,v,i=_medidas(e) if grupo else (None,None,None)
            d=e['detalle'] if e else {}
            estado=('CONFLICTO_FUENTES' if len(es)>1 else 'ORIGEN_NO_HOMOLOGADO' if grupo else texto(d.get('estado')) or ('SIN_COINCIDENCIAS' if e else 'SIN_IMPORTE_ASIGNADO'))
            if any(x['valor'] is not None for x in carta) and e:estado='FUENTES_DISTINTAS_NO_SUMAR'
            row=dict(cuenta=cuenta,fila=p['fila'],concepto=p['concepto'],bloque=p['bloque'],fuente=grupo or (d.get('insumo') if e else None),grupo=grupo,
                     cantidad=q,valor_origen=v,intercambio=i,estado=estado,inc46=_inc46(p,e,reg),carta=carta,clave_poblacion=d.get('clave_totales'),certificado=False)
            row['depo_inc021']=[dict(x) for x in depo_inc021['reglas'] if x['cuenta']==cuenta and x['fila']==p['fila']]
            partidas.append(row)
        # DEPO's approved account/nature references, by explicit source. No sum across sources.
        if cuenta in CUENTAS_DEPO_APROBADAS.values():
            for f in FUENTES:
                d,h=host(c,f,'debe'),host(c,f,'haber')
                if d is not None or h is not None:host_depo.append((f,cuenta,d,h))
        # Unassigned evidence is not lost or repeated in a summary. Multiple
        # aggregates with unknown overlap remain separate in the detail.
        no_asignados=[]; red=[]
        for e in c.get('evidencia_origen_v12',[]):
            d=e['detalle']; f=e['fuente']
            if f=='CARTA_V6':
                carta_v6.append(dict(cuenta=cuenta,fila=d.get('fila_referencia'),destino=d.get('destino'),valor=numero(d.get('valor')),estado=d.get('estado'),en_catalogo=True,certificado=False))
            if f=='REDEBAN_INC64':
                rr={'cuenta':cuenta,'fila_excel':d.get('fila_excel'),'nivel':d.get('codigo_operacion'),'categoria':d.get('categoria'),'estado':d.get('estado'),'neto':numero(d.get('neto_diagnostico')) if d.get('estado')=='CALCULO_DIAGNOSTICO' else None,'certificado':False}
                red.append(rr);redeban.append(rr)
            elif id(e) not in asignados and id(e) not in conflictos and _grupo(e):
                q,v,i=_medidas(e); item=dict(cuenta=cuenta,concepto=d.get('concepto'),fuente=_grupo(e),cantidad=q,valor_origen=v,intercambio=i,estado='SIN_PARTIDA_EXACTA')
                no_asignados.append(item);sin_partida.append(item)
        rr=[r for r in red if r['neto'] is not None]
        # Do not aggregate PMD rows with potentially reused level/category; even
        # unique calculated rows are partial when the rest lack operands.
        keys=[(r['nivel'],r['categoria']) for r in rr]
        neto_pmd=(format(sum((Decimal(r['neto']) for r in rr),Decimal(0)),'f') if rr and all(all(k) for k in keys) and len(set(keys))==len(keys) else None)
        if pmd is not None:
            if not pmd['cobertura']['completa'] or any(r['fila_excel'] in reusos for r in rr):
                neto_pmd = None
            for r in rr:
                t = trazas.get(r['fila_excel'])
                if not t or (t['cuenta'],t['nivel'],t['categoria'],numero(t['neto'])) != (cuenta,r['nivel'],r['categoria'],r['neto']):
                    raise ValueError('Neto INC64 sin traza PMD compatible')
        unico=no_asignados[0] if len(no_asignados)==1 else {}
        resumen.append(dict(cuenta=cuenta,descripcion=c.get('descripcion'),franquicia=c.get('franquicia'),valor_origen=unico.get('valor_origen'),intercambio=unico.get('intercambio'),fuente_origen=unico.get('fuente'),cantidad=unico.get('cantidad'),sin_partida=len(no_asignados),pmd_neto_parcial=neto_pmd,pmd_calculadas=len(rr),pmd_pendientes=len(red)-len(rr),host={f:{k:host(c,f,k) for k in ('debe','haber','neto')} for f in FUENTES},valor_homologado=numero(c.get('valor_franquicia')),diferencia_original=numero(c.get('diferencia_original')),diferencia_explicada=numero(c.get('diferencia_explicada')),diferencia_residual=numero(c.get('diferencia_residual')),estado=c.get('estado'),certificado=False))
    sumatorias=normalizar_sumifs_host(host_depo)
    depo=[x for f in FUENTES for x in construir_evidencia_contable(sumatorias,f)]
    totales=[]
    bloques=[(r,label,[(ini,fin)]) for r,(label,ini,fin) in SECCIONES.items()]
    bloques.extend([(99,"CUADRE CANJE DEPOSITOS",[(6,97)]),(208,"TOTAL CANJE INTERNAL ENVIADO Y RECIBIDO",[(126,206)]),(210,"TOTAL GENERAL PARCIAL",[(4,5),(6,97),(100,121),(126,206)])])
    for r,label,rangos in bloques:
        seccion=[p for p in partidas if any(ini<=p['fila']<=fin for ini,fin in rangos)]
        grupos=sorted({p['grupo'] for p in seccion if p['grupo']})
        if not grupos:totales.append(dict(fila_total=r,seccion=label,grupo=None,medida=None,valor=None,filas=[],estado='SIN_EVIDENCIA',partidas=len(seccion)))
        for g in grupos:
            for k in ('cantidad','valor_origen','intercambio'):
                val,refs,estado=_subtotal([p for p in seccion if p['grupo']==g],k,g)
                totales.append(dict(fila_total=r,seccion=label,grupo=g,medida=k,valor=val,filas=refs,estado=estado,partidas=len(seccion)))
    for e in data.get('evidencia_v12',{}).get('sin_cuenta',[]):
        if e.get('fuente')!='CARTA_V6':continue
        if e.get('certificado') is not False or e.get('homologado') is not False:raise ValueError('Carta fuera de catalogo incompatible')
        d=e['detalle']; cuenta=texto(d.get('cuenta'))
        if cuenta in ids:raise ValueError('Carta dentro del catalogo mal clasificada')
        carta_v6.append(dict(cuenta=cuenta,fila=d.get('fila_referencia'),destino=d.get('destino'),valor=numero(d.get('valor')),estado=d.get('estado'),en_catalogo=False,certificado=False))
    # V6 remains historical evidence, never added to INC021 for the same cell.
    claves={x['celda']:x for x in carta_inc021['reglas']}
    for x in carta_v6:
        literal=claves.get(x['destino'])
        if literal:
            x['uso']=('REFERENCIA_HISTORICA_NO_SUMAR' if literal['cuenta']==x['cuenta'] and str(literal['fila'])==str(x['fila'])
                      else 'REFERENCIA_V6_CUENTA_O_FILA_DISTINTA_NO_SUMAR')
    cruce=preparar_redeban(data.get('evidencia_v12',{}).get('redeban_inc68'),data['id_jornada'],data['fecha_contable'])
    if any(c['cuenta'] not in ids for c in cruce['cuentas']):raise ValueError('Cuenta INC68 fuera del universo contable')
    visa=preparar_visa(data.get('evidencia_v12',{}).get('visa_inc020'),data['id_jornada'],data['fecha_contable'])
    if visa['host'] is not None and any(c['cuenta'] not in ids for c in visa['host']['cuentas_candidatas']):raise ValueError('Cuenta Visa fuera del universo contable')
    dependencias=dependencias_inc021(data,cat,carta_inc021,depo_inc021, ajustes_red=ajustes_red)
    return dict(pmd_fix07=pmd,dependencias_inc021=dependencias,visa_inc020=visa,redeban_inc68=cruce,carta_inc021=carta_inc021,depo_inc021=depo_inc021,version='V13.10-FIX05',id_jornada=data['id_jornada'],fecha_contable=data['fecha_contable'],certificado=False,partidas=partidas,resumen=resumen,totales=totales,redeban=redeban,depo=depo,sin_partida=sin_partida,carta_v6=carta_v6,estado_total_contable='PENDIENTE_HOMOLOGACION_Y_COBERTURA')
