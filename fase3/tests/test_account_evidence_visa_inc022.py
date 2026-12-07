import pytest
from recon360.account_evidence_adapter_inc022 import diagnose_visa_host_observation


def fixture(visa='1250000.00', host='1250000.00'):
    def item(source, file_id, line, fields):
        return {'certified': False, 'payload': {
            'journey_id': 6961, 'source_type': source, 'file_id': file_id,
            'file_version': 1, 'source_line': line, 'fields': fields}}
    rows = [
        item('VSS', 6180, 17, {'reporte':'VSS-120', 'concepto':'TOTAL ORIGINAL SALE',
             'moneda_compensacion':'COP', 'fecha_contable':'2026-11-19',
             'valores':[visa], 'signos':['CR']}),
        item('HA22', 6174, 2, {'account':'259095341',
             'accounting_date':'2026-11-19', 'normalized_value':host})]
    return {'journey_id':6961, 'certified':False, 'operationally_authorized':False,
            'total_records':2, 'diagnostic_report':{'certified':False,
            'total_records':2, 'records':rows}}


def test_coincidencia_no_certificada():
    r = diagnose_visa_host_observation(fixture(), account='259095341')
    assert r['observed_arithmetic_difference'] == '0.00'
    assert r['difference'] is None
    assert r['certified'] is False and r['ai_generated'] is False
    assert r['visa']['source_line'] == 17 and r['host']['source_line'] == 2


def test_diferencia_observada():
    r = diagnose_visa_host_observation(fixture(host='1200000.00'), account='259095341')
    assert r['observed_arithmetic_difference'] == '50000.00'
    assert r['difference'] is None


def test_rechaza_otras_cuentas():
    with pytest.raises(ValueError):
        diagnose_visa_host_observation(fixture(), account='299095303')


def test_rechaza_certificado():
    d = fixture()
    d['certified'] = True
    with pytest.raises(PermissionError):
        diagnose_visa_host_observation(d, account='259095341')


def test_rechaza_duplicados():
    d = fixture()
    d['diagnostic_report']['records'].append(d['diagnostic_report']['records'][0])
    d['total_records'] = 3
    d['diagnostic_report']['total_records'] = 3
    with pytest.raises(ValueError, match='ambigua'):
        diagnose_visa_host_observation(d, account='259095341')


def test_fecha_distinta_no_compara():
    d = fixture()
    d['diagnostic_report']['records'][1]['payload']['fields']['accounting_date'] = '2026-11-18'
    r = diagnose_visa_host_observation(d, account='259095341')
    assert r['observed_arithmetic_difference'] is None
    assert r['status'] == 'EVIDENCIA_INCOMPLETA'
