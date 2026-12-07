import copy
import pytest
from recon360.real_evidence_inc026 import build_real_evidence_context, FUNCTIONAL_SOURCES


def sample(source='HA22', fields=None):
    return {'journey_id': 6961, 'certified': False, 'operationally_authorized': False,
            'total_records': 1, 'diagnostic_report': {'certified': False, 'total_records': 1,
            'records': [{'certified': False, 'payload': {'journey_id': 6961,
            'source_type': source, 'file_id': 1, 'file_version': 1,
            'source_line': 2, 'fields': fields or {'account': '259095341', 'debit': '1250000'}}}]}}


def run(data, source='HA22'):
    return build_real_evidence_context(6961, [(source, 1)], integrate=lambda *a, **kw: data)


def test_evidence_only():
    result = run(sample())
    assert result['total_records'] == 1
    assert result['certified'] is False
    assert result['monetary_difference'] is None
    assert result['matching_authorized'] is False
    assert 'debit' not in str(result)
    assert '259095341' not in str(result)


def test_carta_physical_id():
    result = run(sample('CARTA_COMPENSACION', {'id_carta_detalle': 99}), 'CARTA_COMPENSACION')
    assert result['evidence'][0]['physical_ids']['id_carta_detalle'] == 99


def test_carta_requires_physical_id():
    with pytest.raises(ValueError, match='fisica'):
        run(sample('CARTA_COMPENSACION'), 'CARTA_COMPENSACION')


def test_rejects_certified():
    d = sample(); d['certified'] = True
    with pytest.raises(PermissionError): run(d)


def test_rejects_wrong_journey():
    d = sample(); d['diagnostic_report']['records'][0]['payload']['journey_id'] = 2
    with pytest.raises(ValueError): run(d)


def test_rejects_wrong_counts():
    d = sample(); d['total_records'] = 2
    with pytest.raises(ValueError): run(d)


def test_rejects_unrequested_source():
    d = sample('PMD')
    with pytest.raises(ValueError): run(d)


def test_rejects_duplicates():
    d = sample(); d['diagnostic_report']['records'].append(copy.deepcopy(d['diagnostic_report']['records'][0])); d['total_records'] = 2; d['diagnostic_report']['total_records'] = 2
    with pytest.raises(ValueError, match='duplicado'): run(d)


def test_rejects_cait():
    with pytest.raises(ValueError): build_real_evidence_context(6961, [('CAIT', 1)], integrate=lambda *a, **kw: sample())


def test_nine_functional_inputs():
    assert len(FUNCTIONAL_SOURCES) == 9


def test_rejects_repeated_file():
    with pytest.raises(ValueError, match='duplicada'):
        build_real_evidence_context(6961, [('HA22', 1), ('HA22', 1)], integrate=lambda *a, **kw: sample())


def test_rejects_missing_source():
    with pytest.raises(ValueError): build_real_evidence_context(6961, [], integrate=lambda *a, **kw: sample())
