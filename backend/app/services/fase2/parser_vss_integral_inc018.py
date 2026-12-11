"""RECON_F2_018: lectura documental integral VSS.

No convierte monedas, no homologa cuentas y no escribe en BD.
"""
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from collections import Counter
from datetime import date

CABECERA = re.compile(r"REPORT ID:\s*(VSS-\d+)")
PAGINA = re.compile(r"PAGE:\s*(\d+)")
MONEDA = re.compile(r"SETTLEMENT CURRENCY:\s*([A-Z]{3})")
CLEARING = re.compile(r"CLEARING CURRENCY:\s*([A-Z]{3})")
ENTIDAD = re.compile(r"FUNDS XFER ENTITY:\s*(\d+)")
IMPORTE = re.compile(r"(\d[\d,]*\.\d{2})(CR|DB)?")

REPORTES = {"VSS-110", "VSS-115", "VSS-120"}


class ErrorVSSIntegral(ValueError):
    pass


def decimal_vss(texto):
    try:
        valor = Decimal(texto.replace(",", ""))
    except (InvalidOperation, AttributeError) as exc:
        raise ErrorVSSIntegral("Importe VSS invalido") from exc
    if not valor.is_finite():
        raise ErrorVSSIntegral("Importe VSS no finito")
    return valor


def importar_lineas(texto):
    if not isinstance(texto, str):
        raise ErrorVSSIntegral("Contenido invalido")

    registros = []
    contexto = None

    for numero, linea in enumerate(texto.splitlines(), 1):
        cabecera = CABECERA.search(linea)

        if cabecera:
            reporte = cabecera.group(1)
            pagina = PAGINA.search(linea)
            contexto = {
                "reporte": reporte,
                "pagina": int(pagina.group(1)) if pagina else None,
                "moneda_liquidacion": None,
                "moneda_clearing": None,
                "entidad": None,
            }

        if contexto is None:
            continue

        liquidacion = MONEDA.search(linea)
        clearing = CLEARING.search(linea)
        entidad = ENTIDAD.search(linea)

        if liquidacion:
            contexto["moneda_liquidacion"] = liquidacion.group(1)
        if clearing:
            contexto["moneda_clearing"] = clearing.group(1)
        if entidad:
            contexto["entidad"] = entidad.group(1)

        registros.append({
            **contexto,
            "linea_origen": numero,
            "texto_original": linea,
        })

    return registros


def ultimo_importe(linea):
    valores = list(IMPORTE.finditer(linea))
    if not valores:
        raise ErrorVSSIntegral("Linea sin importe")
    ultimo = valores[-1]
    valor = decimal_vss(ultimo.group(1))
    signo = ultimo.group(2) or None
    return {
        "importe": str(valor),
        "signo": signo,
        "valor_firmado": str(-valor if signo == "DB" else valor),
    }


def extraer_resumen(texto):
    registros = importar_lineas(texto)
    reportes = {}
    evidencias = []

    for fila in registros:
        reporte = fila["reporte"]
        if reporte not in REPORTES:
            continue

        grupo = reportes.setdefault(reporte, {
            "paginas": set(),
            "monedas_liquidacion": set(),
            "monedas_clearing": set(),
            "entidades": set(),
        })

        if fila["pagina"] is not None:
            grupo["paginas"].add(fila["pagina"])
        if fila["moneda_liquidacion"]:
            grupo["monedas_liquidacion"].add(
                fila["moneda_liquidacion"]
            )
        if fila["moneda_clearing"]:
            grupo["monedas_clearing"].add(
                fila["moneda_clearing"]
            )
        if fila["entidad"]:
            grupo["entidades"].add(fila["entidad"])

        linea = fila["texto_original"].strip()
        concepto = None

        if reporte == "VSS-110" and linea.startswith(
            "NET SETTLEMENT AMOUNT"
        ):
            concepto = "LIQUIDACION_NETA"

        elif reporte == "VSS-115" and linea.startswith(
            "FINAL SETTLEMENT NET AMOUNT"
        ):
            concepto = "LIQUIDACION_NETA_CONTROL"

        elif reporte == "VSS-120":
            if linea.startswith("TOTAL ORIGINAL SALE"):
                concepto = "CLEARING_VENTAS"
            elif linea.startswith("TOTAL ACQUIRER INTERCHANGE"):
                concepto = "INTERCHANGE_DETALLE"

        if concepto:
            importe = ultimo_importe(linea)
            evidencias.append({
                "reporte": reporte,
                "pagina": fila["pagina"],
                "linea_origen": fila["linea_origen"],
                "concepto": concepto,
                "moneda_liquidacion": fila["moneda_liquidacion"],
                "moneda_clearing": fila["moneda_clearing"],
                "entidad": fila["entidad"],
                "texto_original": fila["texto_original"],
                **importe,
            })

    salida_reportes = {
        nombre: {
            "paginas": sorted(grupo["paginas"]),
            "monedas_liquidacion": sorted(
                grupo["monedas_liquidacion"]
            ),
            "monedas_clearing": sorted(
                grupo["monedas_clearing"]
            ),
            "entidades": sorted(grupo["entidades"]),
        }
        for nombre, grupo in reportes.items()
    }

    netos = {}
    for e in evidencias:
        if e["concepto"] in ("LIQUIDACION_NETA", "LIQUIDACION_NETA_CONTROL"):
            netos.setdefault(e["reporte"], []).append(Decimal(e["valor_firmado"]))

    paridad = (
        netos["VSS-110"][0] == netos["VSS-115"][0]
        if all(len(netos.get(r, [])) == 1 for r in ("VSS-110", "VSS-115"))
        else None
    )

    return {
        "reportes": salida_reportes,
        "evidencias": evidencias,
        "paridad_110_115": paridad,
        "liquidacion_unica_usd": (
            str(netos["VSS-110"][0])
            if paridad is True else None
        ),
        "certificado": False,
        "conciliado_host": False,
    }


def analizar_archivo(ruta):
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(ruta)

    contenido = ruta.read_bytes()

    # Los reportes VSS de texto pueden contener saltos de pagina.
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("cp1252")

    return extraer_resumen(texto)


# Contrato documental estricto de F2. No modifica el parser ni la persistencia F1.
# La fecha de reporte se conserva independiente de la fecha contable.
FECHA_REPORTE = re.compile(r"\bREPORT DATE:\s*(\d{2}[A-Z]{3}\d{2})\b")
IDENTIDADES = {
    "reporting_for": re.compile(r"^\s*REPORTING FOR:\s*(.*?)\s{2,}\S"),
    "rollup_to": re.compile(r"^\s*ROLLUP TO:\s*(.*?)\s{2,}\S"),
    "funds": re.compile(r"^\s*FUNDS XFER ENTITY:\s*(\S.*?)\s*$"),
}
MONTO_EXACTO = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?:CR|DB)?")
MESES = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def validar_identidad_documental(texto):
    paginas = {}
    actual = None
    netos = {"VSS-110": [], "VSS-115": []}
    etiquetas = {"VSS-110": "NET SETTLEMENT AMOUNT", "VSS-115": "FINAL SETTLEMENT NET AMOUNT"}
    for linea in texto.splitlines():
        if linea.lstrip().startswith("REPORT ID:"):
            r, n = CABECERA.search(linea), PAGINA.search(linea)
            if not r or not n or int(n[1]) <= 0:
                raise ErrorVSSIntegral("Cabecera VSS invalida")
            clave = (r[1], int(n[1]))
            if clave in paginas:
                raise ErrorVSSIntegral("Pagina VSS duplicada")
            actual = paginas[clave] = {"reporte": r[1], "pagina": int(n[1])}
            continue
        if actual is None:
            continue
        patrones = {**IDENTIDADES, "fecha_reporte": FECHA_REPORTE,
                    "moneda_liquidacion": MONEDA, "moneda_clearing": CLEARING}
        for campo, patron in patrones.items():
            m = patron.search(linea)
            if m:
                v = " ".join(m[1].split())
                if campo in actual and actual[campo] != v:
                    raise ErrorVSSIntegral("Cabecera VSS contradictoria")
                actual[campo] = v
        r = actual["reporte"]
        if r in etiquetas and linea.strip().startswith(etiquetas[r]):
            token = linea.split()[-1]
            if not MONTO_EXACTO.fullmatch(token):
                raise ErrorVSSIntegral("Neto VSS invalido")
            v = ultimo_importe(token)
            if v["signo"] is None and Decimal(v["importe"]) != 0:
                raise ErrorVSSIntegral("Neto VSS sin naturaleza")
            netos[r].append((Decimal(v["valor_firmado"]), v["signo"]))
    if not REPORTES.issubset({r for r, _ in paginas}):
        raise ErrorVSSIntegral("Reportes requeridos incompletos")
    campos = ("reporting_for", "rollup_to", "funds", "fecha_reporte", "moneda_liquidacion")
    relevantes = [p for p in paginas.values() if p["reporte"] in REPORTES]
    if any(not all(p.get(c) for c in campos) for p in relevantes):
        raise ErrorVSSIntegral("Identidad documental incompleta")
    if len({tuple(p[c] for c in campos) for p in relevantes}) != 1:
        raise ErrorVSSIntegral("Identidad, fecha o moneda documental distinta")
    if relevantes[0]["moneda_liquidacion"] != "USD":
        raise ErrorVSSIntegral("Liquidacion distinta de USD")
    fecha = relevantes[0]["fecha_reporte"]
    try:
        date(2000 + int(fecha[5:]), MESES[fecha[2:5]], int(fecha[:2]))
    except (KeyError, ValueError) as exc:
        raise ErrorVSSIntegral("Fecha de reporte invalida") from exc
    if any(len(v) != 1 for v in netos.values()) or netos["VSS-110"] != netos["VSS-115"]:
        raise ErrorVSSIntegral("Netos VSS-110/115 ambiguos o distintos")
    # Formato acreditado: una pagina de resumen, una de recap y dos de clearing.
    if set(k for k in paginas if k[0] in REPORTES) != {("VSS-110",1),("VSS-115",1),("VSS-120",1),("VSS-120",2)}:
        raise ErrorVSSIntegral("Paginacion fuera del formato validado")
    if [paginas[("VSS-120", n)].get("moneda_clearing") for n in (1,2)] != ["COP","USD"]:
        raise ErrorVSSIntegral("Monedas de clearing fuera del formato validado")
    return fecha
