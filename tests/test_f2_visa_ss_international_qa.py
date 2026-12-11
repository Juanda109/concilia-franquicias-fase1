"""Aceptaciones reales: no reprocesan ni modifican jornadas."""
from decimal import Decimal
import os
import pytest
from app.services.fase2.visa_ss_international_f2 import consultar_ss
from app.services.fase2.visa_host_inc020 import consultar_contexto, construir_diagnostico
from app.services.fase2.parser_vss_integral_inc018 import ErrorVSSIntegral
from app.services.fase2.integracion_vss_inc018 import convertir_cop

REFERENCIAS = [(5160, 4585, 1, '99e4d8258e3204a85dbbf488147aaed9b01a99567d24185e787dcf307a4656f9'), (5159, 4573, 3, '0e090a330477152b8bd0891a2e930882a2a26febaca63e3d44aa17aef71e14b2'), (5066, 4481, 3, '8ade23a1feaee817bc4a0177ce9929f6720ac1d4831359c0ba1c49979671e568'), (5065, 4472, 3, '0edcb7e611c43445c9ddbd816542b6bb0059d4793c395bb7542f08b6d387b2ce'), (5064, 4462, 1, '364fd049890345c14d1e9fd172b5d78e9b3a35133204ed2ec4fc0a3f01f68c76'), (5063, 4444, 1, '3b9e9a010563beee8aa643b65f7231c1cb8b8d4de5feac73d0af11783c861851'), (3836, 3459, 2, 'd1b27d37b03ac8822c06aa675f644c080c7389f10ef9988393656c2ead633bcb'), (2590, 2214, 2, 'c5dcd72f8b307077325fc0815a7d288c2f3e22e3af8d0ba7eb42c43823d4582c'), (2060, 1745, 3, 'fe0901767731189ea2db4513fbc2c52cc293c60c8d3017261a3650e7d8fae2f9'), (1377, 1145, 3, '40c35551c68b812ac4847e73b5aab6df13e14c059c84bd2e8c62c888b42b4e01'), (2637, 2267, 2, 'a1e4226a54b5728b10a4904e8847f5fc3bd4cd65528f9cd1e5c0eaae90f45e0b'), (2638, 2278, 2, '5945dfd7e33c5e163655c0fdc86749921b2fcbc00f8f6c48d08ebf65d7e48a45'), (2639, 2289, 2, '28950ebcdcc0211d01ada5cc8b076b6d906a1d9d781ee75004b8876429c08990'), (3975, 3483, 2, '49d1ecf353657fc17d08584bc783b4ef1cdbf249f6ef56bad84f2aca94eda553')]


def _qa():
    if os.environ.get('CONCILIA_VISA_SS_QA')!='1':
        pytest.skip('Activar CONCILIA_VISA_SS_QA=1')
    assert os.environ.get('DB_NAME')=='concilia_test'
    from app.repositories.database import connection
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SELECT current_database(),current_setting('transaction_read_only')")
        assert tuple(cur.fetchone())==('concilia_test','on')


@pytest.mark.parametrize('j,archivo,n,huella',REFERENCIAS,ids=[str(x[0]) for x in REFERENCIAS])
def test_qa_ss_original_postgresql(j,archivo,n,huella):
    _qa()
    r=consultar_ss(j)
    assert r['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA',r
    assert r['id_archivo']==archivo and r['checksum_sha256']==huella and r['filas_coincidentes']==n
    assert r['certificado'] is False and r['homologado_contablemente'] is False
    from app.repositories.database import connection
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("""SELECT COUNT(*),COALESCE(SUM(importe_neto) FILTER (WHERE tipo_movimiento='CR'),0),
                       COALESCE(SUM(importe_neto) FILTER (WHERE tipo_movimiento='DB'),0)
                       FROM public.con_visa_ss_international_detalle WHERE id_archivo=%s""",(archivo,))
        cantidad,cr,db=cur.fetchone()
    m=r['total_documental']
    assert cantidad==n and Decimal(m['credito_usd'])==cr and Decimal(m['debito_usd'])==db
    assert Decimal(m['bruto_usd'])==cr+db and Decimal(m['neto_usd'])==cr-db
    print('SS:',j,archivo,n,'CR:',cr,'DB:',db,'NETO:',m['neto_usd'])


def test_qa_ss_5160_trm_y_vss_bloqueado():
    _qa();ctx=consultar_contexto(5160);r=ctx['international_ss']
    assert r['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA' and r['id_archivo']==4585
    assert r['trm_aplicada']=='3326.9600' and r['trm_version']==1
    m=r['total_documental']
    for k in ('credito','debito','bruto','neto'):
        assert m[k+'_cop']==convertir_cop(m[k+'_usd'],'3326.9600')
    with pytest.raises(ErrorVSSIntegral,match='Identidad documental incompleta'):
        construir_diagnostico(ctx)


def test_qa_ss_3836_sin_trm_y_vss_bloqueado():
    _qa();ctx=consultar_contexto(3836);r=ctx['international_ss']
    assert r['estado']=='PARIDAD_INTERNA_F1_NO_HOMOLOGADA' and r['id_archivo']==3459
    assert r['trm_aplicada'] is None and r['total_documental']['neto_cop'] is None
    # Se conserva el rechazo observado en la aceptacion INC020.
    with pytest.raises(ErrorVSSIntegral,match='Neto de pagina VSS-120 no coincide'):
        construir_diagnostico(ctx)


def test_qa_ss_5061_ausente():
    _qa();r=consultar_ss(5061)
    assert r['estado']=='SS_PENDIENTE' and r['total_documental'] is None and not r['filas']
