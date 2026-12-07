"""Integracion documental Visa por archivo asociado a jornada.

No consulta archivos arbitrarios, no escribe en PostgreSQL,
no convierte USD sin TRM confirmada y no homologa cuentas.
"""

from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from app.services.fase2.trm_visa_inc017 import decimal_seguro, validar_trm

from app.services.fase2.parser_vss_integral_inc018 import (
    extraer_resumen,
    validar_identidad_documental,
    ErrorVSSIntegral,
)
from app.services.fase2.monetario_vss120_inc018 import (
    extraer_vss120,
    validar_muestra_vss120,
    contrastar_interchange,
)


def convertir_cop(importe, trm):
    # No convertir float por str, ni aceptar fracciones de centavo o TRM
    # fuera del contrato. Redondear una sola vez sobre el producto exacto.
    try:
        with localcontext() as ctx:
            ctx.prec = 50
            valor = decimal_seguro(importe, decimales=2)
            tasa = validar_trm(trm)
            return str((valor * tasa).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except DecimalException as exc:
        raise ValueError("Precision monetaria VSS fuera de rango") from exc


def integrar_vss(
    *,
    id_jornada,
    id_archivo,
    fecha_contable,
    contenido,
    trm_confirmada=None,
):
    if type(id_jornada) is not int or id_jornada <= 0:
        raise ValueError("Jornada invalida")

    if type(id_archivo) is not int or id_archivo <= 0:
        raise ValueError("Archivo invalido")

    if not isinstance(contenido, str) or not contenido.strip():
        raise ValueError("Contenido VSS vacio")

    fecha_reporte = validar_identidad_documental(contenido)
    documental = extraer_resumen(contenido)
    evidencias = extraer_vss120(contenido)

    requeridos = {"VSS-110", "VSS-115", "VSS-120"}

    if not requeridos.issubset(documental["reportes"]):
        raise ErrorVSSIntegral(
            "Faltan reportes requeridos en esta integracion"
        )

    if documental["paridad_110_115"] is not True:
        raise ErrorVSSIntegral(
            "Liquidacion VSS-110/VSS-115 inconsistente"
        )

    monetario = validar_muestra_vss120(evidencias)
    contrastar_interchange(contenido, monetario)

    neto = Decimal(documental["liquidacion_unica_usd"])
    interchange = Decimal(
        monetario["interchange_neto_usd"]
    )

    if not neto.is_finite() or not interchange.is_finite():
        raise ErrorVSSIntegral("Importes invalidos")

    resumen = {
        "liquidacion_neta_usd": str(neto),
        "interchange_neto_usd": str(interchange),
        "clearing_ventas_cop": monetario[
            "clearing_ventas_cop"
        ],
        "clearing_neto_cop": monetario["clearing_neto_cop"],
        "interchange_credito_usd": monetario["interchange_credito_usd"],
        "interchange_debito_usd": monetario["interchange_debito_usd"],
        "liquidacion_neta_cop": None,
        "trm_aplicada": None,
        "trm_version": None,
        "estado_conversion": "PENDIENTE_TRM_CONFIRMADA",
    }

    if trm_confirmada is not None:
        if (
            trm_confirmada.get("estado") != "TRM_CONFIRMADA"
            or trm_confirmada.get("confirmada") is not True
            or type(trm_confirmada.get("id_jornada")) is not int
            or trm_confirmada.get("id_jornada") != id_jornada
            or str(trm_confirmada.get("fecha_referencia"))
                != str(fecha_contable)
            or type(trm_confirmada.get("version")) is not int
            or trm_confirmada["version"] <= 0
        ):
            raise ValueError("TRM no confirmada para la jornada")

        tasa = validar_trm(trm_confirmada["trm_aplicada"])

        resumen["liquidacion_neta_cop"] = convertir_cop(
            neto, tasa
        )
        resumen["trm_aplicada"] = str(tasa)
        resumen["trm_version"] = trm_confirmada["version"]
        resumen["estado_conversion"] = "CONVERSION_DOCUMENTAL"

    return {
        "id_jornada": id_jornada,
        "id_archivo": id_archivo,
        "fecha_contable": str(fecha_contable),
        "fecha_reporte": fecha_reporte,
        "reportes": documental["reportes"],
        "controles_vss120": monetario["paginas"],
        "resumen_monetario": resumen,
        "detalle_vss120": evidencias,
        "paridad_110_115": True,
        "certificado": False,
        "conciliado_host": False,
        "homologado_contablemente": False,
    }
