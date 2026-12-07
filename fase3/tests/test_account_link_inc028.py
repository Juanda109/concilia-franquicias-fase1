from copy import deepcopy
import pytest
from recon360.account_link_inc028 import link_account_evidence, AccountLinkError


def row(source, line, fields, *, file_id=10):
    return {'certified': False, 'payload': {'journey_id': 6961, 'source_type': source,
            'file_id': file_id, 'file_version': 1, 'source_line': line, 'fields': fields}}


def diagnostic(*rows):
    return {'journey_id': 6961, 'certified': False, 'operationally_authorized': False,
            'total_records': len(rows), 'diagnostic_report': {
                'certified': False, 'total_records': len(rows), 'records': list(rows)}}


def link(d, franchise='CREDIBANCO', account='123'):
    return link_account_evidence(d, franchise=franchise, account=account)


def test_cuenta_directa_no_aprueba():
    r = link(diagnostic(row('CAET', 1, {'cuenta': '123'}), row('HA22', 2, {'account': '123'})))
    assert r['status'] == 'CUENTAS_DIRECTAS_SIN_HOMOLOGACION'
    assert r['difference'] is None and r['certified'] is False and r['link_approved'] is False


def test_vss_sin_cuenta_no_se_infiere():
    r = link(diagnostic(row('VSS', 17, {'valores': ['1250000.00']}), row('HA22', 2, {'account': '259095341'})), 'VISA', '259095341')
    assert r['franchise_evidence_count'] == 0
    assert r['status'] == 'SIN_VINCULO_FRANQUICIA_ACREDITADO'


def test_host_ausente():
    assert link(diagnostic(row('PMD', 1, {'cuenta': '123'})), 'REDEBAN')['status'] == 'SIN_CONTRAPARTIDA_HOST_ACREDITADA'


def test_no_mezcla_franquicias():
    r = link(diagnostic(row('PMD', 1, {'cuenta': '123'}), row('CANT', 2, {'cuenta': '123'})))
    assert r['franchise_evidence_count'] == 1


def test_rechaza_cuenta_ambigua():
    with pytest.raises(AccountLinkError, match='contradictoria'):
        link(diagnostic(row('CAET', 1, {'account': '123', 'cuenta': '456'})))


def test_rechaza_duplicados():
    r = row('CAET', 1, {'cuenta': '123'})
    with pytest.raises(AccountLinkError, match='duplicado'):
        link(diagnostic(r, deepcopy(r)))


def test_rechaza_certificacion():
    d = diagnostic(row('CAET', 1, {'cuenta': '123'}))
    d['certified'] = True
    with pytest.raises(PermissionError):
        link(d)


def test_rechaza_registro_certificado():
    d = diagnostic(row('CAET', 1, {'cuenta': '123'}))
    d['diagnostic_report']['records'][0]['certified'] = True
    with pytest.raises(PermissionError):
        link(d)


def test_rechaza_jornada_ajena():
    d = diagnostic(row('CAET', 1, {'cuenta': '123'}))
    d['diagnostic_report']['records'][0]['payload']['journey_id'] = 99
    with pytest.raises(AccountLinkError, match='Jornada'):
        link(d)


def test_rechaza_conteos():
    d = diagnostic(row('CAET', 1, {'cuenta': '123'}))
    d['total_records'] = 2
    with pytest.raises(AccountLinkError, match='Conteo'):
        link(d)


def test_excluye_cait():
    assert link(diagnostic(row('CAIT', 1, {'cuenta': '123'})))['evidence'] == []


def test_carta_identidad_fisica():
    r = link(diagnostic(row('CARTA_COMPENSACION', 1, {'cuenta': '123', 'id_carta_detalle': 44})))
    assert r['evidence'][0]['physical_id'] == 44
