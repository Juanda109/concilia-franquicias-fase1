"""INC59: integra diagnostico PMD sin homologacion contable."""

from app.services.fase2.reporte_api_credibanco_inc47 import (
    consultar as consultar_base,
)
from app.services.fase2.repositorio_pmd_inc58 import leer_jornada
from app.services.fase2.trazabilidad_pmd_fix07 import cobertura, trazar
from app.services.fase2.conceptos_redeban import conceptos_pmd
from app.services.fase2.motor_pmd_inc58 import (
    diagnosticar,
    diagnosticar_validador,
    calcular_neto_estructura,
)


def enriquecer(reporte, filas):
    if reporte.get("certificado") is not False:
        raise ValueError("Reporte certificado no permitido")

    if len(reporte.get("columnas", [])) != 11:
        raise ValueError("Contrato maestro invalido")

    jornada = reporte["id_jornada"]
    diagnostico = diagnosticar(filas, jornada)

    niveles = sorted({
        str(f["NIVEL"])
        for f in filas
        if not f.get("ES_CONTROL")
    })

    detalles = []

    for nivel in niveles:
        registros = [
            f for f in filas
            if not f.get("ES_CONTROL")
            and str(f["NIVEL"]) == nivel
        ]

        detalles.append({
            "nivel": nivel,
            "archivos_origen": sorted({
                f["id_archivo"] for f in registros
            }),
            "lineas_origen": [
                {
                    "id_archivo": f["id_archivo"],
                    "linea": f["numero_linea"],
                }
                for f in registros
            ],
            "medidas_validador": diagnosticar_validador(
                filas, nivel
            ),
            "neto_pmd_diagnostico": calcular_neto_estructura(
                filas, nivel
            ),
            "certificado": False,
        })

    respuesta = dict(reporte)

    respuesta["diagnostico_pmd_inc59"] = {
        **diagnostico,
        "archivos_origen": sorted({
            f["id_archivo"] for f in filas
        }),
        "detalle_niveles": detalles,
        # Proyección de lectura para presentar la hoja PMD sin recalcular
        # ni alterar sus medidas originales.
        "filas_pmd": [
            {
                "producto_servicio": f["PRODUCTO_SERVICIO"],
                "nivel": f["NIVEL"],
                "debito_cantidad": f["DEBITO_CANTIDAD"],
                "debito_valor": f["DEBITO_VALOR"],
                "debito_comision_intercambio": f["DEBITO_COMISION_INTERCAMBIO"],
                "debito_comision_administrativa": f["DEBITO_COMISION_ADMINISTRATIVA"],
                "debito_neto": f["DEBITO_NETO"],
                "credito_cantidad": f["CREDITO_CANTIDAD"],
                "credito_valor": f["CREDITO_VALOR"],
                "credito_comision_intercambio": f["CREDITO_COMISION_INTERCAMBIO"],
                "credito_comision_administrativa": f["CREDITO_COMISION_ADMINISTRATIVA"],
                "credito_neto": f["CREDITO_NETO"],
                "total": f["TOTAL"],
                "info": "CONTROL" if f["ES_CONTROL"] else "",
                "id_archivo": f["id_archivo"],
                "linea_origen": f["numero_linea"],
            }
            for f in filas
        ],
        "estado": "DIAGNOSTICO_NO_HOMOLOGADO",
        "advertencia": (
            "PMD diagnostico. No constituye "
            "conciliacion Redeban-Host."
        ),
    }

    respuesta["diagnostico_pmd_fix07"] = dict(cobertura=cobertura(filas, jornada),
                                              trazabilidad=None, certificado=False)
    # INC003B es detalle diagnostico, sin imputar PMD sin cobertura.
    filas_concepto = filas if respuesta["diagnostico_pmd_fix07"]["cobertura"]["completa"] else []
    respuesta["conceptos_detalle"], respuesta["conceptos_sin_asignacion"] = (
        conceptos_pmd(filas_concepto) if filas_concepto else ([], [])
    )
    respuesta["certificado"] = False

    return respuesta


def consultar(id_jornada, *, local_integrado=False):
    reporte = consultar_base(id_jornada)
    filas = leer_jornada(id_jornada)
    respuesta = enriquecer(reporte, filas)

    # Sin configuracion INC64 se conserva exactamente el reporte INC59.
    import os
    if not (local_integrado or os.getenv("INC64_REGISTRO_CATALOGOS") or os.getenv("INC64_PLANTILLA_REGLAS")):
        return respuesta

    from app.services.fase2.vinculo_catalogo_inc64 import consultar_fecha_jornada
    from app.services.fase2.catalogo_redeban_versionado import resolver_catalogo
    fecha = consultar_fecha_jornada(id_jornada)
    catalogo = (resolver_catalogo(id_jornada, fecha, local_integrado=True)
                if local_integrado else resolver_catalogo(id_jornada, fecha))
    if catalogo is None:
        return respuesta

    from app.services.fase2.proyeccion_estructura_inc60 import proyectar_estructura
    from app.services.fase2.integracion_redeban_inc64 import adjuntar_diagnostico

    proyeccion = proyectar_estructura(catalogo, filas, id_jornada)
    from app.services.fase2.integracion_excepcionales_inc65 import aplicar_excepcionales
    proyeccion = aplicar_excepcionales(proyeccion, filas)
    reporte_final = adjuntar_diagnostico(respuesta, proyeccion)

    from app.services.fase2.alcance_manuales_inc66 import (
        clasificar_partidas_manuales,
    )

    # Compatibilidad con respuestas simuladas de INC64.
    # INC66 solo clasifica cuando existe diagnostico Redeban.
    if "diagnostico_redeban_inc64" not in reporte_final:
        return reporte_final

    diagnostico = reporte_final["diagnostico_redeban_inc64"]
    if "diagnostico_pmd_fix07" in reporte_final:
        reporte_final["diagnostico_pmd_fix07"]["trazabilidad"] = trazar(catalogo, proyeccion, filas)

    proyeccion_alcance = {
        "id_jornada": id_jornada,
        "version_catalogo": diagnostico["version_catalogo"],
        "filas": diagnostico["detalle"],
        "cantidad_filas": diagnostico["cantidad_filas"],
        "certificado": False,
    }

    clasificada = clasificar_partidas_manuales(proyeccion_alcance)

    reporte_final["diagnostico_redeban_inc64"]["detalle"] = (
        clasificada["filas"]
    )
    reporte_final["diagnostico_alcance_inc66"] = (
        clasificada["diagnostico_alcance_inc66"]
    )
    control = reporte_final.get("diagnostico_pmd_fix07", {}).get("cobertura", {})
    filas_concepto = filas if control.get("completa") is True else []
    reporte_final["conceptos_detalle"], reporte_final["conceptos_sin_asignacion"] = (
        conceptos_pmd(filas_concepto, catalogo["registros"]) if filas_concepto else ([], [])
    )
    reporte_final["certificado"] = False

    return reporte_final
