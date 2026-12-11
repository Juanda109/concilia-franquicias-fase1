"""INC021-01B.4: diagnostico G65 sin homologacion contable."""

from app.services.fase2.batch_monetario_v8 import evaluar, money

CUENTA = "196095001830"
REPORTE = "MPLS5434"


def resolver_g65(rows):
    salida = {
        "celda": "G65",
        "cuenta": CUENTA,
        "proceso": "PMPD1322",
        "reporte": REPORTE,
        "candidato_batch": None,
        "valor_contable": None,
        "id_evidencia": None,
        "version_parser": None,
        "lineas_origen": [],
        "homologado": False,
        "ajuste": None,
        "certificado": False,
        "estado": "SIN_EVIDENCIA"
    }

    coincidencias = [
        r for r in rows if r[1] == REPORTE
    ]

    if not coincidencias:
        return salida

    if len(coincidencias) != 1:
        salida["estado"] = "EVIDENCIA_AMBIGUA"
        return salida

    identificador, reporte, version, estado, datos = (
        coincidencias[0]
    )

    salida["id_evidencia"] = identificador
    salida["version_parser"] = version

    if estado != "PROCESADO" or datos is None:
        salida["estado"] = "SIN_RESULTADO_VIGENTE"
        return salida

    if not identificador or not version:
        salida["estado"] = "TRAZABILIDAD_INCOMPLETA"
        return salida

    control = evaluar(reporte, datos, estado)

    candidato = control.get("neto_candidato_830")

    if candidato is None:
        salida["estado"] = "SIN_CANDIDATO_MONETARIO"
        return salida

    detalles = datos["detalles"]
    lineas = [
        r.get("linea_origen") for r in detalles
    ]

    if any(type(n) is not int or n <= 0 for n in lineas):
        salida["estado"] = "TRAZABILIDAD_INCOMPLETA"
        return salida

    if len(lineas) != len(set(lineas)):
        salida["estado"] = "LINEAS_DUPLICADAS"
        return salida

    salida["lineas_origen"] = lineas
    salida["candidato_batch"] = format(
        money(candidato), "f"
    )
    salida["estado"] = "PENDIENTE_HOMOLOGACION"

    return salida


def proteger_referencias_f57(referencias, diagnostico):
    """INC021-01B.7: impedir propagacion Batch no homologada.

    Conserva las referencias ajenas a G65.
    No modifica el diccionario recibido.
    No convierte ausencia en cero.
    Este incremento no autoriza ningun importe contable G65.
    """
    if referencias is None:
        referencias = {}

    if not isinstance(referencias, dict):
        raise ValueError("Referencias invalidas")

    if not isinstance(diagnostico, dict):
        raise ValueError("Diagnostico G65 invalido")

    if diagnostico.get("celda") != "G65":
        raise ValueError("Celda diagnostica incorrecta")

    if diagnostico.get("cuenta") != CUENTA:
        raise ValueError("Cuenta diagnostica incorrecta")

    if diagnostico.get("certificado") is not False:
        raise ValueError("Certificacion no autorizada")

    if diagnostico.get("homologado") is not False:
        raise ValueError("Homologacion no autorizada")

    if diagnostico.get("valor_contable") is not None:
        raise ValueError("Valor contable no autorizado")

    if diagnostico.get("ajuste") is not None:
        raise ValueError("Ajuste no autorizado")

    resultado = {
        k: v for k, v in referencias.items()
        if str(k).strip().upper().replace("$", "") != "G65"
    }

    return resultado
