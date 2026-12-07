"""Regresiones de estado documental INC031, sin atribucion de movimientos."""
from test_account_diagnosis_inc031 import run, integrate, loader, SOURCES
from recon360.account_diagnosis_inc031 import diagnose_account_journey


def test_documental_no_es_evidencia_transaccional():
    result = run()
    assert result['agent_status'] == 'EVIDENCIA_DOCUMENTAL_DISPONIBLE_VINCULACION_PENDIENTE'
    assert result['evidence_count'] == 1  # HA22; VSS sin cuenta explicita
    assert {x['source_type'] for x in result['evidence']} == {'HA22'}
    assert result['analysis'] is None
    assert result['difference'] is None
    assert result['certified'] is False
    assert result['operationally_authorized'] is False
    assert result['ai_generated'] is False


def test_cuenta_no_documentada_sin_agente():
    result = diagnose_account_journey(
        6961, 'VISA', '999999999', SOURCES,
        integrate=integrate, catalog_loader=loader,
    )
    assert result['agent_status'] == 'SIN_EVIDENCIA_FRANQUICIA_PARA_AGENTE'
    assert result['certified'] is False


def test_evidencia_directa_conserva_estado_del_orquestador():
    def with_direct(j, sources, *, page_size):
        data = integrate(j, sources, page_size=page_size)
        data['diagnostic_report']['records'][0]['payload']['fields']['cuenta'] = '259095341'
        return data
    result = run(integrate=with_direct)
    assert result['agent_status'] == 'MODELO_NO_HABILITADO'
    assert result['ai_generated'] is False
