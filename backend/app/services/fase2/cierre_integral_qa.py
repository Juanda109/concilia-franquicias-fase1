from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal
from app.services.fase2.homologacion_ds13d import norm
from app.services.fase2.homologacion_ds13c import money
from app.services.fase2.cierre_meet_09_11 import calcular

def construir(r, reglas):
    grafo=deepcopy(r['plantilla_fix05']['dependencias_inc021'])
    nodos={n['celda']:n for n in grafo['nodos']}
    ms=r.get('homologacion_ds13c_qa',{}).get('movimientos',[])
    keys=Counter((m.get('id_archivo'),m.get('linea_origen')) for m in ms)
    grupos=defaultdict(list); pendientes=[]
    for m in ms:
        matches=[a for a in reglas if a['activo'] and a['cuenta']==str(m.get('nucta')) and norm(a['observ'])==norm(m.get('observ')) and norm(m.get('observ'))]
        k=(m.get('id_archivo'),m.get('linea_origen'))
        if len(matches)!=1 or keys[k]!=1 or None in k or m.get('estado')!='PENDIENTE_CLASIFICACION':
            pendientes.append(dict(m,motivo='SIN_REGLA_UNICA_O_EVIDENCIA'));continue
        a=matches[0]; n=nodos.get(a['celda'],{}); v=money(m.get(a['medida']))
        if not a['celda'].startswith('G') or str(n.get('cuenta'))!=a['cuenta'] or n.get('formula') or n.get('dependencias') or v is None:
            pendientes.append(dict(m,motivo='DESTINO_O_IMPORTE_INVALIDO'));continue
        grupos[a['celda']].append((a,m,v*a['signo']))
    partidas=[]
    for c,items in grupos.items():
        v=sum((i[2] for i in items),Decimal(0)); n=nodos[c]
        partidas.append(dict(celda=c,cuenta=n['cuenta'],host=str(v),evidencias=[dict(id_archivo=m['id_archivo'],linea_origen=m['linea_origen'],regla=a['id']) for a,m,_ in items],estado='ESCENARIO_QA_NO_HOMOLOGADO'))
        # Existing evidence is never replaced, even when it is a franchise projection.
        if n.get('valor_evidencia') is None: n['valor_evidencia']=str(v)
    return dict(partidas=partidas,pendientes=pendientes,cierre=calcular(grafo),batch=r.get('controles',[]),contrastes=r.get('contraste_ds14_qa',{}).get('contrastes',[]),certificado=False)
