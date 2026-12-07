from copy import deepcopy
import pytest
from recon360.catalog_homologation_inc030 import build_documentary_catalog, find_account


def catalog():
    result = {}
    for i in range(29):
        account = f'299000{i:03d}'
        result[account] = dict(cuenta_contable=account, centro='13', franquicia_relacionada='REDEBAN', proceso_cuadre='CUADRE', evidencia='Video 01:00', certeza='DOCUMENTADA', estado_homologacion='PENDIENTE_VALIDACION_MONETARIA')
    result['299000000']['franquicia_relacionada'] = 'VISA|REDEBAN'
    result['299000001']['franquicia_relacionada'] = 'CREDIBANCO|AMEX'
    return result


def test_29_cuentas():
    result = build_documentary_catalog(loader=catalog)
    assert result['total_accounts'] == 29
    assert result['certified'] is False


def test_relacion_multiple():
    result = find_account('299000000', 'VISA', loader=catalog)
    assert result['status'].startswith('RELACION_DOCUMENTADA')
    assert result['documentary_evidence']['functional_franchises'] == ['VISA', 'REDEBAN']


def test_amex_no_es_insumo():
    result = find_account('299000001', 'CREDIBANCO', loader=catalog)
    assert result['documentary_evidence']['functional_franchises'] == ['CREDIBANCO']
    assert 'AMEX' in result['documentary_evidence']['documentary_franchises']


def test_sin_importes_ni_autorizacion():
    result = find_account('299000000', 'REDEBAN', loader=catalog)
    assert result['monetary_difference'] is None
    assert result['certified'] is False
    assert result['operationally_authorized'] is False


def test_cuenta_ausente():
    assert find_account('999', 'VISA', loader=catalog)['status'] == 'CUENTA_NO_DOCUMENTADA'


def test_franquicia_no_relacionada():
    assert find_account('299000002', 'VISA', loader=catalog)['status'] == 'FRANQUICIA_NO_DOCUMENTADA_PARA_CUENTA'


def test_rechaza_cait():
    with pytest.raises(ValueError):
        find_account('299000000', 'CAIT', loader=catalog)


def test_rechaza_estado_aprobado():
    data = catalog()
    data['299000000']['estado_homologacion'] = 'APROBADA'
    with pytest.raises(PermissionError):
        build_documentary_catalog(loader=lambda: data)


def test_rechaza_inventario_incompleto():
    data = catalog()
    data.pop('299000000')
    with pytest.raises(ValueError):
        build_documentary_catalog(loader=lambda: data)


def test_rechaza_cuenta_inconsistente():
    data = catalog()
    data['299000000']['cuenta_contable'] = 'otra'
    with pytest.raises(ValueError):
        build_documentary_catalog(loader=lambda: data)


def test_rechaza_franquicia_duplicada():
    data = catalog()
    data['299000000']['franquicia_relacionada'] = 'VISA|VISA'
    with pytest.raises(ValueError):
        build_documentary_catalog(loader=lambda: data)


def test_rechaza_falta_evidencia():
    data = catalog()
    data['299000000']['evidencia'] = ''
    with pytest.raises(ValueError):
        build_documentary_catalog(loader=lambda: data)
