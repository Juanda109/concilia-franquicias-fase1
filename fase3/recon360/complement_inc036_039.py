"""Account-level diagnostic candidates and optional aggregate-only AI."""
from collections import Counter
import json
import os
from .azure_openai_client_inc024 import AIClientError, Recon360AzureClient, settings_from_env

HOST = {'HA22','HA26','HA32'}

def candidate_summary(diagnostic, direct):
    # Reuse existing candidate engine; do not infer a match from amount.
    refs = {(r['source_type'],r['file_id'],r['source_line']) for r in direct}
    result = []
    for c in diagnostic.get('candidates', []):
        h = (c['host_source'],c['host_file_id'],c['host_line'])
        f = (c['franchise_source'],c['franchise_file_id'],c['franchise_line'])
        if h in refs and f in refs and c.get('certified') is False:
            result.append({k:c[k] for k in ('host_source','host_file_id','host_line','franchise_source','franchise_file_id','franchise_line','criterion')} | {'status':'CANDIDATO_DIAGNOSTICO','certified':False})
    return result

def aggregate_ai(rows, *, client=None, env=None):
    env = os.environ if env is None else env
    result = {'status':'MODELO_NO_HABILITADO','analysis':None,'audit':None,'ai_generated':False}
    if not rows or env.get('RECON360_AGGREGATE_AI') != '1':
        return result
    allowed = {'PENDIENTE_HOMOLOGACION','ESCALA_PENDIENTE','SIGNO_Y_CONCEPTO_PENDIENTES','CONTROL_NO_SUMABLE','SALDO_NO_SUMABLE','IMPORTE_INVALIDO','OPERANDOS_VSS_INCONSISTENTES'}
    counts = Counter(r['status'] if r['status'] in allowed else 'OTRO' for r in rows)
    try:
        if client is None:
            client = Recon360AzureClient(settings_from_env(env),enable_network=True,api_key=env.get('RECON360_AZURE_API_KEY'))
        response = client.explain(json.dumps({'status_counts':dict(counts),'task':'Explain diagnostic gaps only. No inferred amounts or rules.'},sort_keys=True))
        if response.get('ai_generated') is not True or response.get('certified') is not False or response.get('operationally_authorized') is not False or not isinstance(response.get('analysis'),str) or not response['analysis'].strip():
            raise ValueError('Invalid model response')
        audit = response.get('audit')
        if not isinstance(audit,dict): raise ValueError('Missing audit')
        result.update(status='ANALISIS_NO_CERTIFICADO',analysis=response['analysis'],ai_generated=True,audit={k:audit.get(k) for k in ('deployment','purpose','input_tokens','output_tokens','estimated_usd','cost_status')})
    except (AIClientError,ValueError,TypeError,KeyError,AttributeError,OSError):
        result['status']='MODELO_NO_DISPONIBLE'
    return result
