import pytest
from recon360.functional_link_inc029 import evaluate_functional_links, FunctionalLinkError


def diagnostic():
    def item(source, file_id):
        return {'certified': False, 'payload': {'journey_id': 6961, 'source_type': source,
            'file_id': file_id, 'file_version': 1, 'source_line': 1,
            'fields': {'cuenta': '259095341'}}}
    records = [item('HA22', 1), item('VSS', 2)]
    return {'journey_id': 6961, 'certified': False, 'operationally_authorized': False,
        'total_records': 2, 'diagnostic_report': {'certified': False,
        'total_records': 2, 'records': records}}


def rule(**changes):
    r = dict(rule_id='R1', franchise='VISA', account='259095341', host_source='HA22',
        host_account='259095341', status='PENDIENTE', provenance='CATALOGO_PRUEBA',
        verified_by_authority=False)
    r.update(changes)
    return r


def evaluate(rules=(), diag=None):
    return evaluate_functional_links(diag or diagnostic(), franchise='VISA', account='259095341', rules=rules)


def test_sin_regla():
    assert evaluate()['functional_status'] == 'SIN_REGLA_FUNCIONAL_ACREDITADA'


def test_pendiente():
    assert evaluate([rule()])['functional_status'] == 'HOMOLOGACION_PENDIENTE'


def test_aprobacion_no_verificada():
    assert evaluate([rule(status='APROBADA')])['functional_status'] == 'APROBACION_NO_VERIFICADA'


def test_aprobacion_declarada_no_autoriza():
    x = evaluate([rule(status='APROBADA', verified_by_authority=True)])
    assert x['functional_status'] == 'APROBACION_DECLARADA_NO_VERIFICABLE_EN_INC029'
    assert x['matching_authorized'] is False and x['certified'] is False


def test_rechazada():
    assert evaluate([rule(status='RECHAZADA')])['functional_status'] == 'REGLA_RECHAZADA'


def test_ambigua():
    assert evaluate([rule(), rule(rule_id='R2')])['functional_status'] == 'REGLAS_CONTRADICTORIAS_O_AMBIGUAS'


def test_duplicada():
    with pytest.raises(FunctionalLinkError, match='duplicada'):
        evaluate([rule(), rule()])


def test_fuente_invalida():
    with pytest.raises(FunctionalLinkError):
        evaluate([rule(host_source='HA99')])


def test_falta_procedencia():
    with pytest.raises(FunctionalLinkError):
        evaluate([rule(provenance='')])


def test_certificado_entrada():
    d = diagnostic(); d['certified'] = True
    with pytest.raises(PermissionError):
        evaluate(diag=d)


def test_no_calcula_diferencia():
    assert evaluate([rule()])['difference'] is None


def test_no_ia():
    assert evaluate()['ai_generated'] is False
