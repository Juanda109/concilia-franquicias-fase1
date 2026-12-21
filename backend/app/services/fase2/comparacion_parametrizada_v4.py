"""Explicit franchise operand mapping; no implicit currency conversion or approval."""
from app.services.fase2.selector_monetario_host import numero
from app.services.fase2.monetario_parametrizado_v3 import comparar

TIPOS = {'REDEBAN': {'PMD','MEP'}, 'CREDIBANCO': {'CAET','CANT','DEPO','CARTA_COMPENSACION'}, 'VISA': {'VSS'}}

def integrar(cuentas, reglas, filas):
    salida = []
    for cuenta, fuentes in sorted(cuentas.items()):
        r = [x for x in reglas if x['cuenta']==cuenta]
        item = dict(cuenta=cuenta, estado='PENDIENTE_HOMOLOGACION', diferencia=None, certificado=False)
        salida.append(item)
        if len(r)!=1: continue
        p=r[0]
        item.update(franquicia=p['franquicia'], id_regla=p['id_regla'])
        if p['tipo_archivo'] not in TIPOS.get(p['franquicia'],set()) or p['moneda']!='COP': continue
        aplicables=[m for m in fuentes.values() if m['aplica']]
        if len(aplicables)!=1 or aplicables[0]['parametro']['id_parametro']!=p['id_parametro']: continue
        rr=[x for x in filas if all(x[k]==p[k] for k in ('franquicia','tipo_archivo','reporte_origen','concepto','moneda')) and x['cuenta']==p['cuenta_origen']]
        if not rr:
            item['estado']='SIN_EVIDENCIA_FRANQUICIA'; continue
        # Only one explicit aggregate row is supported; never sum ambiguous totals.
        if len(rr)!=1 or numero(rr[0]['valor']) is None:
            item['estado']='EVIDENCIA_FRANQUICIA_AMBIGUA'; continue
        x=rr[0]; valor=numero(x['valor'])*p['signo']
        item.update(comparar(fuentes,valor), importe_franquicia=str(valor), id_franquicia_resultado=x['id_franquicia_resultado'], id_archivo=x['id_archivo'])
    return salida

def consultar(cur, jornada, cuentas):
    cur.execute("""SELECT r.id_regla,p.cuenta,r.id_parametro,r.franquicia,r.tipo_archivo,r.reporte_origen,r.concepto,r.moneda,r.cuenta_origen,r.signo
      FROM public.con_regla_cruce_host r JOIN public.con_parametro_host_cuenta p USING(id_parametro)
      JOIN public.con_jornada j ON j.id_jornada=%s
      WHERE r.aprobada AND p.activo AND p.fec_desde<=j.fecha_contable AND (p.fec_hasta IS NULL OR j.fecha_contable<p.fec_hasta)""",(jornada,))
    keys=('id_regla','cuenta','id_parametro','franquicia','tipo_archivo','reporte_origen','concepto','moneda','cuenta_origen','signo')
    reglas=[dict(zip(keys,r)) for r in cur.fetchall()]
    cur.execute("""SELECT f.id_franquicia_resultado,f.id_archivo,f.franquicia,a.tipo_archivo,f.reporte_origen,f.concepto,f.moneda,f.cuenta,f.valor
      FROM public.con_franquicia_resultado f JOIN public.con_archivo_carga a USING(id_archivo)
      JOIN public.con_jornada j ON j.id_jornada=%s
      WHERE f.fecha_contable=j.fecha_contable AND a.fecha_contable=j.fecha_contable AND a.estado='PROCESADO'
      AND EXISTS (SELECT 1 FROM public.con_insumo_esperado i WHERE i.id_jornada=j.id_jornada AND i.id_archivo=a.id_archivo AND i.tipo_insumo=a.tipo_archivo AND i.estado='PROCESADO')""",(jornada,))
    keys=('id_franquicia_resultado','id_archivo','franquicia','tipo_archivo','reporte_origen','concepto','moneda','cuenta','valor')
    return integrar(cuentas,reglas,[dict(zip(keys,r)) for r in cur.fetchall()])
