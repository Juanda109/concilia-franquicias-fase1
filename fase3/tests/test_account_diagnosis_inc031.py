from copy import deepcopy
import pytest
from recon360.account_diagnosis_inc031 import diagnose_account_journey

SOURCES = [('VSS', 6180), ('HA22', 6174)]

def loader():
    rows = {}
    for i in range(29):
        account = '259095341' if i == 0 else f'2990{i:05d}'
        rows[account] = {
            'cuenta_contable': account,
            'centro': '001', 'franquicia_relacionada': 'VISA|REDEBAN' if i == 0 else 'CREDIBANCO',
            'proceso_cuadre': 'CUADRE', 'evidencia': 'DOCUMENTO',
            'certeza': 'DOCUMENTADA', 'estado_homologacion': 'PENDIENTE_VALIDACION_MONETARIA',
        }
    return rows

def rec(source, fid, line, fields):
    return {'certified': False, 'payload': {
        'journey_id': 6961, 'source_type': source, 'file_id': fid,
        'file_version': 1, 'source_line': line, 'fields': fields}}

def integrate(j, sources, *, page_size):
    assert j == 6961
    records = [rec('VSS', 6180, 17, {'concepto': 'TOTAL ORIGINAL SALE', 'valores': ['1250000.00']}),
               rec('HA22', 6174, 2, {'account': '259095341'})]
    return {'journey_id': j, 'certified': False, 'operationally_authorized': False,
            'total_records': len(records), 'diagnostic_report': {
                'certified': False, 'total_records': len(records), 'records': records}}

def run(**kwargs):
    return diagnose_account_journey(6961, 'VISA', '259095341', SOURCES,
                                    integrate=kwargs.get('integrate', integrate),
                                    catalog_loader=kwargs.get('catalog_loader', loader))

def test_vss_no_asociado_por_importe():
    result = run()
    assert result['evidence_count'] == 1
    assert result['evidence'][0]['source_type'] == 'HA22'
    assert result['direct_link_status'] == 'SIN_VINCULO_FRANQUICIA_ACREDITADO'

def test_catalogo_real_documental():
    result = run()
    assert result['catalog_status'] == 'RELACION_DOCUMENTADA_PENDIENTE_VALIDACION_MONETARIA'
    assert result['documentary_evidence']['functional_franchises'] == ['VISA', 'REDEBAN']

def test_sin_agente_sin_vss_directo():
    assert run()['agent_status'] == 'EVIDENCIA_DOCUMENTAL_DISPONIBLE_VINCULACION_PENDIENTE'

def test_sin_certificacion():
    result = run()
    assert result['certified'] is False and result['operationally_authorized'] is False
    assert result['difference'] is None and result['analysis'] is None

def test_evidencia_directa_franquicia():
    def with_direct(j, sources, *, page_size):
        data = integrate(j, sources, page_size=page_size)
        data['diagnostic_report']['records'][0]['payload']['fields']['cuenta'] = '259095341'
        return data
    result = run(integrate=with_direct)
    assert result['evidence_count'] == 2
    assert result['agent_status'] == 'MODELO_NO_HABILITADO'
    assert result['ai_generated'] is False

def test_no_inventa_reglas():
    assert run()['functional_status'] == 'SIN_REGLA_FUNCIONAL_ACREDITADA'

def test_cuenta_inexistente():
    result = diagnose_account_journey(6961, 'VISA', '999999999', SOURCES,
                                     integrate=integrate, catalog_loader=loader)
    assert result['catalog_status'] == 'CUENTA_NO_DOCUMENTADA'

def test_rechaza_certificacion():
    def certified(j, sources, *, page_size):
        data = integrate(j, sources, page_size=page_size)
        data['certified'] = True
        return data
    with pytest.raises(PermissionError):
        run(integrate=certified)

def test_rechaza_duplicado():
    def duplicated(j, sources, *, page_size):
        data = integrate(j, sources, page_size=page_size)
        data['diagnostic_report']['records'].append(deepcopy(data['diagnostic_report']['records'][0]))
        data['diagnostic_report']['total_records'] += 1
        data['total_records'] += 1
        return data
    with pytest.raises(ValueError, match='duplicado'):
        run(integrate=duplicated)

def test_rechaza_fuente_cait():
    with pytest.raises(ValueError, match='Fuente'):
        diagnose_account_journey(6961, 'VISA', '259095341', [('CAIT', 1)],
                                 integrate=integrate, catalog_loader=loader)

def test_rechaza_jornada_invalida():
    with pytest.raises(ValueError):
        diagnose_account_journey(0, 'VISA', '259095341', SOURCES,
                                 integrate=integrate, catalog_loader=loader)

def test_no_consulta_dos_veces():
    calls = []
    def counted(j, sources, *, page_size):
        calls.append(j)
        return integrate(j, sources, page_size=page_size)
    run(integrate=counted)
    assert calls == [6961]
