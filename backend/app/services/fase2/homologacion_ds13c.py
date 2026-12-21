"""Diagnostic candidates only. No CLACON dependency or accounting writes."""
from decimal import Decimal, InvalidOperation
from collections import Counter
import re

def money(v):
    if v is None or isinstance(v,(float,bool)): return None
    try:
        d=Decimal(v)
        return d if d.is_finite() else None
    except (InvalidOperation,ValueError,TypeError): return None

def norm(v): return ' '.join(str(v or '').upper().split())

def analyze(rows, refs, fecha, target=None):
    rows=[r for r in rows if str(r['fecha_contable'])==str(fecha)]
    keys=Counter((r['id_archivo'],r['linea_origen']) for r in rows)
    movements=[]; candidates=[]; duplicates=[]
    for r in rows:
        k=(r['id_archivo'],r['linea_origen']); d,h=money(r.get('debe')),money(r.get('haber'))
        obs,obs2=norm(r.get('observ')),norm(r.get('observ2'))
        desc=norm(r.get('descon')); synthetic=bool(re.search(r'SINTET|SIMULACION|^QA',desc)) or obs.startswith('QA')
        valid=d is not None and h is not None and d>=0 and h>=0 and keys[k]==1
        item={x:r.get(x) for x in ('id_archivo','linea_origen','nucta','numas','numap','ceorigen','cedestin','fecon','feproc','observ','observ2','descon')}
        item.update(debe=str(d) if d is not None else None,haber=str(h) if h is not None else None,neto=str(d-h) if valid else None,estado='SINTETICO' if synthetic else 'PENDIENTE_CLASIFICACION' if valid else 'EVIDENCIA_INVALIDA',certificado=False)
        movements.append(item)
        if synthetic or not valid: continue
        if str(r['nucta'])=='299095302' and norm(r.get('cedestin')).rstrip('.').zfill(4)=='0017' and money(target) is not None and money(target)>0 and d==money(target) and h==0:
            candidates.append(dict(celda='G58',importe=str(d),id_archivo=k[0],linea_origen=k[1],observ=obs,observ2=obs2,estado='COINCIDENCIA_MONETARIA_NO_HOMOLOGADA',certificado=False))
        for s in refs:
            if str(s['fecha_contable'])==str(fecha) and obs and obs2 and obs==norm(s.get('observ')) and obs2==norm(s.get('observ2')):
                duplicates.append(dict(ha22=list(k),ha26=[s['id_archivo'],s['linea_origen']],estado='REFERENCIA_COINCIDENTE_NO_DEDUPLICADA',certificado=False))
    return dict(movimientos=movements,candidatos=candidates if len(candidates)==1 else [],coincidencias_referencia=duplicates,ambiguos_g58=len(candidates)>1,certificado=False,imputados=0)

def consultar(resultado):
    from app.repositories.database import connection
    from psycopg.rows import dict_row
    fecha=str(resultado['fecha_contable']); jid=resultado['id_jornada']
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute("SELECT i.tipo_insumo,a.id_archivo FROM con_insumo_esperado i JOIN con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo WHERE i.id_jornada=%s AND i.estado='PROCESADO' AND a.estado='PROCESADO' AND i.tipo_insumo IN ('HA22','HA26')",(jid,))
            ids=cur.fetchall()
            if len(ids)!=2 or {x['tipo_insumo'] for x in ids}!={'HA22','HA26'}: return dict(estado='ARCHIVOS_AUSENTES_O_AMBIGUOS',certificado=False)
            ids={x['tipo_insumo']:x['id_archivo'] for x in ids}
            cur.execute('SELECT id_archivo,linea_origen,fecha_contable,nucta,ceorigen,cedestin,fecon,feproc,numas,numap,debe,haber,descon,observ,observ2 FROM con_ha22_detalle WHERE id_archivo=%s AND fecha_contable=%s',(ids['HA22'],fecha)); rows=cur.fetchall()
            cur.execute('SELECT id_archivo,linea_origen,fecha_contable,observ,observ2 FROM con_ha26_detalle WHERE id_archivo=%s AND fecha_contable=%s',(ids['HA26'],fecha)); refs=cur.fetchall()
    targets=[x['importe_origen'] for x in resultado.get('homologacion_ds07_qa',{}).get('operandos',[]) if x['celda']=='G58']
    return analyze(rows,refs,fecha,targets[0] if len(targets)==1 else None)
