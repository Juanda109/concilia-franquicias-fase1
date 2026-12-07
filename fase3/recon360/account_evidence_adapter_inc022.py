"""F3-INC022: evidencias de cuenta desde diagnostico real."""

from decimal import Decimal, InvalidOperation

from .account_diagnostic_inc021 import (
    AccountEvidence,
    diagnose_account,
)


HOST = frozenset(("HA22", "HA26", "HA32"))


def _decimal(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (ValueError, InvalidOperation):
        raise ValueError("Importe invalido") from None
    if not result.is_finite():
        raise ValueError("Importe no finito")
    return result


def _identity(payload):
    return (
        payload["source_type"],
        payload["file_id"],
        payload["file_version"],
        payload["source_line"],
    )


def collect_account_evidence(
    diagnostic,
    *,
    franchise,
    account,
):
    """Recoge evidencias sin inferir homologaciones."""

    if diagnostic.get("certified") is not False:
        raise PermissionError("Diagnostico certificado")

    if diagnostic.get("operationally_authorized") is not False:
        raise PermissionError("Autorizacion inesperada")

    journey_id = diagnostic["journey_id"]
    report = diagnostic["diagnostic_report"]

    if report.get("certified") is not False:
        raise PermissionError("Informe certificado")

    if report["total_records"] != diagnostic["total_records"]:
        raise ValueError("Conteo inconsistente")

    if len(report["records"]) != diagnostic["total_records"]:
        raise ValueError("Registros incompletos")

    if not isinstance(franchise, str) or not franchise.strip():
        raise ValueError("Franquicia invalida")

    if not isinstance(account, str) or not account.strip():
        raise ValueError("Cuenta invalida")

    franchise = franchise.strip().upper()
    account = account.strip()

    matches = []
    seen = set()

    for item in report["records"]:
        payload = item["payload"]
        fields = payload["fields"]

        if payload["source_type"] in HOST:
            continue

        if str(fields.get("cuenta", "")).strip() != account:
            continue

        if item.get("certified") is not False:
            raise PermissionError("Registro certificado")

        if payload.get("journey_id") != journey_id:
            raise ValueError("Jornada inconsistente")

        identity = _identity(payload)

        if identity in seen:
            raise ValueError("Evidencia duplicada")

        seen.add(identity)

        matches.append({
            "source_type": payload["source_type"],
            "file_id": payload["file_id"],
            "file_version": payload["file_version"],
            "source_line": payload["source_line"],
            "account": account,
            "fields": dict(fields),
        })

    # No se selecciona automaticamente una columna monetaria:
    # vl_total, vl_interc y otros campos no son equivalentes
    # sin regla funcional acreditada.

    evidence = AccountEvidence(
        journey_id=journey_id,
        franchise=franchise,
        account=account,
        franchise_value=None,
        host_source=None,
        host_value=None,
        host_mapping_authorized=False,
        reconciliation_rule_authorized=False,
        conditions_verified=False,
        source_reference=None,
    )

    result = diagnose_account(evidence)

    # La certificacion operativa nunca se emite aqui.
    result["certified"] = False
    result["operationally_authorized"] = False
    result["evidence_records"] = matches
    result["evidence_count"] = len(matches)
    result["data_origin"] = "RECON360_DIAGNOSTICO_REAL"
    result["ai_generated"] = False

    return result


# F3-INC022: contraste documental VISA-Host, nunca matching autorizado.
from decimal import Decimal as _Decimal
from app.services.fase2.homologacion_visa_inc021 import estado_inc021


def diagnose_visa_host_observation(diagnostic, *, account, host_source='HA22'):
    if diagnostic.get('certified') is not False or diagnostic.get('operationally_authorized') is not False:
        raise PermissionError('Diagnostico de origen no autorizado')
    if account != '259095341' or host_source != 'HA22':
        raise ValueError('Correspondencia no documentada para esta consulta')
    report = diagnostic['diagnostic_report']
    if report.get('certified') is not False:
        raise PermissionError('Informe certificado')
    records = report['records']
    if len(records) != diagnostic['total_records'] or report['total_records'] != len(records):
        raise ValueError('Inventario de registros inconsistente')
    visa = []
    host = []
    for item in records:
        if item.get('certified') is not False:
            raise PermissionError('Registro certificado')
        p = item['payload']
        if p['journey_id'] != diagnostic['journey_id']:
            raise ValueError('Jornada inconsistente')
        f = p['fields']
        if (p['source_type'] == 'VSS' and p['file_id'] == 6180
                and p['source_line'] == 17 and f.get('reporte') == 'VSS-120'
                and f.get('concepto') == 'TOTAL ORIGINAL SALE'
                and f.get('moneda_compensacion') == 'COP'):
            valores = f.get('valores')
            signos = f.get('signos')
            if not isinstance(valores, list) or not valores or not isinstance(signos, list) or not signos:
                raise ValueError('Operandos VISA ausentes')
            valor = _decimal(valores[0])
            if valor is None or signos[0] not in ('CR', 'DB'):
                raise ValueError('Valor o signo VISA invalido')
            visa.append((p, f, valor, signos[0]))
        if (p['source_type'] == 'HA22' and p['file_id'] == 6174
                and p['source_line'] == 2 and str(f.get('account')) == account):
            valor = _decimal(f.get('normalized_value'))
            if valor is None:
                raise ValueError('Valor Host ausente')
            host.append((p, f, valor))
    if len(visa) > 1 or len(host) > 1:
        raise ValueError('Evidencia ambigua')
    homologacion = estado_inc021()
    if homologacion['certificado'] is not False or homologacion['homologado_contablemente'] is not False:
        raise PermissionError('Homologacion no esperada')
    fecha_visa = visa[0][1].get('fecha_contable') if visa else None
    fecha_host = host[0][1].get('accounting_date') if host else None
    fechas_coinciden = bool(fecha_visa and fecha_host and str(fecha_visa) == str(fecha_host))
    # Solo resta diagnostica, no equivalencia contable ni signo homologado.
    diferencia = str(visa[0][2] - host[0][2]) if visa and host and fechas_coinciden else None
    def referencia(item):
        return {'source_type': item[0]['source_type'], 'file_id': item[0]['file_id'],
                'file_version': item[0]['file_version'], 'source_line': item[0]['source_line']}
    return {
        'journey_id': diagnostic['journey_id'], 'franchise': 'VISA', 'account': account,
        'host_source_observed': host_source,
        'visa': ({**referencia(visa[0]), 'report': 'VSS-120',
                  'concept': 'TOTAL ORIGINAL SALE', 'currency': 'COP',
                  'first_value': str(visa[0][2]), 'sign': visa[0][3]}
                 if visa else None),
        'host': ({**referencia(host[0]), 'account': account,
                  'normalized_value': str(host[0][2])} if host else None),
        'accounting_dates_equal': fechas_coinciden,
        'observed_arithmetic_difference': diferencia,
        'difference': None,
        'status': ('COINCIDENCIA_MONETARIA_OBSERVADA_SIN_HOMOLOGACION'
                   if diferencia == '0.00' or diferencia == '0' else
                   'DIFERENCIA_ARITMETICA_OBSERVADA_SIN_HOMOLOGACION'
                   if diferencia is not None else 'EVIDENCIA_INCOMPLETA'),
        'homologation_status': homologacion['estado'],
        'host_mapping_authorized': False, 'eligible_for_matching': False,
        'certified': False, 'operationally_authorized': False, 'ai_generated': False,
        'warning': 'Comparacion documental; no constituye conciliacion contable.'
    }
