import pytest
from recon360.agent_evidence_bridge_inc027 import integrate_agent_evidence


def fake_integrate(journey_id, sources, *, page_size):
    records = []
    for source, file_id in sources:
        fields = {'id_carta_detalle': 42} if source == 'CARTA_COMPENSACION' else {}
        records.append({'certified': False, 'payload': {
            'journey_id': journey_id, 'source_type': source, 'file_id': file_id,
            'file_version': 1, 'source_line': 2, 'fields': fields,
        }})
    return {'journey_id': journey_id, 'certified': False, 'operationally_authorized': False,
            'total_records': len(records), 'diagnostic_report': {
                'certified': False, 'total_records': len(records), 'records': records}}


def call(franchise='VISA', sources=(('VSS', 10), ('HA22', 11)), refs=()):
    return integrate_agent_evidence(6961, sources, franchise=franchise, account='259095341',
                                    verified_references=refs, integrate=fake_integrate)


@pytest.mark.parametrize('franchise,source', [('VISA','VSS'), ('REDEBAN','PMD'), ('CREDIBANCO','CANT')])
def test_no_linkage_does_not_invent(franchise, source):
    result = call(franchise, ((source, 10), ('HA22', 11)))
    assert result['agent_status'] == 'VINCULACION_CUENTA_NO_ACREDITADA'
    assert result['analysis'] is None and result['difference'] is None
    assert result['certified'] is False


@pytest.mark.parametrize('franchise,source', [('VISA','VSS'), ('REDEBAN','PMD'), ('CREDIBANCO','CAET')])
def test_selected_references_no_ai(franchise, source):
    result = call(franchise, ((source, 10), ('HA22', 11)), ((source, 10, 1, 2), ('HA22', 11, 1, 2)))
    assert result['selected_evidence_count'] == 2
    assert result['agent_status'] == 'EVIDENCIA_SELECCIONADA_SIN_HOMOLOGACION'
    assert result['analysis'] is None and result['certified'] is False


def test_rejects_unrelated_reference():
    with pytest.raises(ValueError, match='ajena'):
        call(refs=(('VSS', 99, 1, 2),))


def test_rejects_incompatible_franchise_source():
    with pytest.raises(ValueError, match='incompatible'):
        call(refs=(('HA22', 11, 1, 2), ('PMD', 12, 1, 2)), sources=(('VSS', 10), ('HA22', 11), ('PMD', 12)))


def test_rejects_duplicate_reference():
    with pytest.raises(ValueError, match='duplicada'):
        call(refs=(('VSS', 10, 1, 2), ('VSS', 10, 1, 2)))


def test_rejects_ai_activation():
    with pytest.raises(PermissionError):
        integrate_agent_evidence(6961, [('VSS', 10)], franchise='VISA', account='259095341',
                                 integrate=fake_integrate, allow_ai=True)


def test_rejects_cait():
    with pytest.raises(ValueError):
        call(sources=(('CAIT', 10),))


def test_rejects_certified_input():
    def certified(*args, **kwargs):
        data = fake_integrate(*args, **kwargs)
        data['certified'] = True
        return data
    with pytest.raises(PermissionError):
        integrate_agent_evidence(6961, [('VSS', 10)], franchise='VISA', account='259095341', integrate=certified)
