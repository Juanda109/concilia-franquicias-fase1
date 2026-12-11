"""Aceptaciones reales de solo lectura. No se crean ni modifican jornadas."""
import os
import pytest

from app.services.fase2.visa_host_inc020 import consultar_contexto, consultar_host_detalle, construir_diagnostico
from app.services.fase2.parser_vss_integral_inc018 import extraer_resumen, ErrorVSSIntegral


def _qa():
    if os.environ.get('CONCILIA_VISA_HOST_QA')!='1':pytest.skip('Activar CONCILIA_VISA_HOST_QA=1')
    assert os.environ.get('DB_NAME')=='concilia_test'
    from app.repositories.database import connection
    with connection() as conn,conn.cursor() as cur:
        cur.execute('SET TRANSACTION READ ONLY')
        cur.execute("SELECT current_database(),current_setting('transaction_read_only')")
        assert tuple(cur.fetchone())==('concilia_test','on')


def _cliente():
    from app.main import app
    from fastapi.testclient import TestClient
    return TestClient(app,client=('127.0.0.1',50000))


def test_qa_3836_vss_detalle_host_historico():
    _qa();ctx=consultar_contexto(3836);v=ctx['control_vss'];h=ctx['host']
    assert ctx['fecha_contable']=='2026-10-26'
    assert v['id_archivo']==3460 and v['filas_coincidentes']==46
    assert v['checksum_sha256']=='f014611c474beac5e49ebef0ea90b4d3a3c90a04bce4fcb62e8a4568d91c9f64'
    s=extraer_resumen(ctx['contenido'])
    assert s['paridad_110_115'] is True and s['liquidacion_unica_usd']=='529630.06'
    assert h['estado_host']=='HOST_SIN_DETALLE_HISTORICO' and ctx['trm_confirmada'] is None
    assert not h['cobertura_host_completa'] and all(not x['cuentas'] for x in h['host'].values())
    assert len(h['cuentas_candidatas'])==8 and sum(x['compartida'] for x in h['cuentas_candidatas'])==7
    print('3836: 46 filas VSS, 110/115=529630.06 USD; Host historico; sin TRM')


def test_qa_5160_trm_host_vss_bloqueado():
    _qa();ctx=consultar_contexto(5160);v=ctx['control_vss'];h=ctx['host'];t=ctx['trm_confirmada']
    assert ctx['fecha_contable']=='2026-11-30' and v['id_archivo']==4586 and v['filas_coincidentes']==4
    assert v['checksum_sha256']=='59f54abc7e1ec05edd3638e6ecb079895a43892491213f5c51d06596f971a750'
    assert h['estado_host']=='HOST_DISPONIBLE' and h['cobertura_host_completa'] is True
    assert {k:x['filas_coincidentes'] for k,x in h['trazabilidad_host'].items()}=={'HA22':12,'HA26':1,'HA32':2257}
    assert t['id_jornada']==5160 and t['version']==1 and t['trm_aplicada']=='3326.9600'
    with pytest.raises(ErrorVSSIntegral,match='Identidad documental incompleta'):
        construir_diagnostico(ctx)
    with _cliente() as c:
        r=c.get('/api/v1/jornadas/5160/visa/diagnostico-host')
    assert r.status_code==409 and 'resumen_monetario' not in r.json()
    print('5160: Host 2270 filas, TRM 3326.9600 v1; VSS bloqueado por identidad documental')


def test_qa_3836_api_respeta_motor_documental():
    """Acepta solo el resultado del motor real; no certifica VSS-120 si lo rechaza."""
    _qa();ctx=consultar_contexto(3836)
    try:
        esperado=construir_diagnostico(ctx)
    except ErrorVSSIntegral as exc:
        with _cliente() as c:r=c.get('/api/v1/jornadas/3836/visa/diagnostico-host')
        assert r.status_code==409 and 'resumen_monetario' not in r.json()
        print('3836: VSS-120 NO ACEPTADO por motor documental:',str(exc))
    else:
        with _cliente() as c:r=c.get('/api/v1/jornadas/3836/visa/diagnostico-host')
        assert r.status_code==200,r.status_code
        assert r.json()==esperado
        assert esperado['visa']['resumen_monetario']['liquidacion_neta_usd']=='529630.06'
        assert esperado['visa']['resumen_monetario']['liquidacion_neta_cop'] is None
        assert esperado['estado_host']=='HOST_SIN_DETALLE_HISTORICO'
        assert esperado['diferencia_contable'] is None and esperado['certificado'] is False
        print('3836: API documental disponible; Host historico y sin TRM; no conciliado')


def test_qa_5061_sin_archivos():
    _qa();h=consultar_host_detalle(5061)
    assert h['estado_host']=='HOST_PENDIENTE' and not h['cobertura_host_completa']
    with _cliente() as c:r=c.get('/api/v1/jornadas/5061/visa/diagnostico-host')
    assert r.status_code==409 and 'resumen_monetario' not in r.json()
