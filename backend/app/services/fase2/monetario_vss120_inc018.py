"""VSS-120: medidas por pagina y control cruzado de interchange. Solo lectura."""
import re
from decimal import Decimal
from app.services.fase2.parser_vss_integral_inc018 import (
    importar_lineas, decimal_vss, ErrorVSSIntegral, MONTO_EXACTO,
)

COLUMNAS = (("clearing", 67, 98), ("interchange_credito", 98, 120),
            ("interchange_debito", 120, None))
CERO = Decimal("0.00")


def leer_importe(segmento):
    token = segmento.strip()
    if not token:
        return None
    if not MONTO_EXACTO.fullmatch(token):
        raise ErrorVSSIntegral("Columna monetaria VSS invalida")
    signo = token[-2:] if token.endswith(("CR", "DB")) else None
    numero = decimal_vss(token[:-2] if signo else token)
    return {"importe": str(numero), "signo": signo,
            "valor_firmado": str(-numero if signo == "DB" else numero)}


def extraer_vss120(texto):
    evidencias, cabeceras = [], set()
    secciones = {}
    for fila in importar_lineas(texto):
        if fila["reporte"] != "VSS-120":
            continue
        pagina, linea = fila["pagina"], fila["texto_original"]
        etiqueta = linea.strip()
        if all(s in linea for s in ("CLEARING", "INTERCHANGE", "RATE")):
            cabeceras.add(pagina)
        if pagina not in cabeceras:
            continue
        if etiqueta in ("PURCHASE", "MERCHANDISE CREDIT"):
            secciones[pagina] = etiqueta
        concepto = None
        for literal, nombre in (("TOTAL ORIGINAL SALE", "TOTAL_ORIGINAL_SALE"),
                                ("TOTAL ACQUIRER INTERCHANGE", "TOTAL_ACQUIRER_INTERCHANGE"),
                                ("NET   ACQUIRER INTERCHANGE", "NET_ACQUIRER_INTERCHANGE"),
                                ("TOTAL MERCHANDISE CREDIT", "TOTAL_MERCHANDISE_CREDIT"),
                                ("DISPUTE RESP FIN", "DISPUTE_RESP_FIN"),
                                ("DISPUTE FIN", "DISPUTE_FIN"),
                                ("ORIGINAL SALE", "ORIGINAL_SALE")):
            if etiqueta.startswith(literal):
                concepto = nombre; break
        if concepto is None and secciones.get(pagina) == "MERCHANDISE CREDIT" and re.match(r"^ORIGINAL\s+A\d{4}\s", etiqueta):
            concepto = "MERCHANDISE_CREDIT_ORIGINAL"
        if concepto is None and re.match(r"^A\d{4}\s", etiqueta):
            concepto = ("MERCHANDISE_CREDIT_CONTINUACION" if secciones.get(pagina) == "MERCHANDISE CREDIT"
                        else "ORIGINAL_SALE_CONTINUACION")
        if concepto is None:
            continue
        evidencias.append({"reporte": "VSS-120", "pagina": pagina,
            "linea_origen": fila["linea_origen"], "concepto": concepto,
            "moneda_clearing": fila["moneda_clearing"],
            "moneda_liquidacion": fila["moneda_liquidacion"], "texto_original": linea,
            **{k: leer_importe(linea[a:b]) for k,a,b in COLUMNAS}})
    return evidencias


def _magnitud(fila, campo):
    v = fila[campo]
    if v is None:
        return CERO
    if v["signo"] is not None:
        raise ErrorVSSIntegral("Signo explicito inesperado en columna CR/DB")
    return Decimal(v["importe"])


def _neto(fila):
    if fila["interchange_credito"] is None and fila["interchange_debito"] is None:
        raise ErrorVSSIntegral("Ambas columnas de interchange ausentes")
    return _magnitud(fila, "interchange_credito") - _magnitud(fila, "interchange_debito")


def _clearing(fila):
    v = fila["clearing"]
    if v is None or (v["signo"] is None and Decimal(v["importe"]) != 0):
        raise ErrorVSSIntegral("Clearing ausente o sin naturaleza")
    return Decimal(v["valor_firmado"])


def validar_muestra_vss120(evidencias):
    def unico(concepto, pagina):
        ff = [e for e in evidencias if e["concepto"] == concepto and e["pagina"] == pagina]
        if len(ff) != 1:
            raise ErrorVSSIntegral(f"Evidencia ambigua o ausente: {concepto}, pagina {pagina}")
        return ff[0]
    if {e["pagina"] for e in evidencias} != {1,2}:
        raise ErrorVSSIntegral("Paginas VSS-120 fuera del formato validado")
    creditos, debitos = CERO, CERO
    paginas = []
    for pagina, moneda in ((1,"COP"),(2,"USD")):
        total = unico("TOTAL_ACQUIRER_INTERCHANGE", pagina)
        control = unico("NET_ACQUIRER_INTERCHANGE", pagina)
        if any(e["moneda_clearing"] != moneda or e["moneda_liquidacion"] != "USD"
               for e in evidencias if e["pagina"] == pagina):
            raise ErrorVSSIntegral("Moneda VSS-120 inconsistente")
        neto = _neto(total)
        if (control["clearing"] is not None or
                sum(control[k] is not None for k in ("interchange_credito", "interchange_debito")) != 1
                or _neto(control) != neto):
            raise ErrorVSSIntegral("Neto de pagina VSS-120 no coincide")
        cr, db = _magnitud(total,"interchange_credito"), _magnitud(total,"interchange_debito")
        creditos += cr; debitos += db
        paginas.append({"pagina":pagina,"moneda_clearing":moneda,
            "clearing_neto":str(_clearing(total)),"credito_usd":str(cr),"debito_usd":str(db),
            "neto_usd":str(neto),"linea_total":total["linea_origen"],"linea_control":control["linea_origen"]})
    ventas = unico("TOTAL_ORIGINAL_SALE", 1)
    if _clearing(ventas) < 0 or _magnitud(ventas,"interchange_debito") != 0 or ventas["interchange_credito"] is None:
        raise ErrorVSSIntegral("Ventas COP inconsistentes")
    return {"clearing_ventas_cop":str(_clearing(ventas)),
        "clearing_neto_cop":paginas[0]["clearing_neto"],
        "interchange_credito_usd":str(creditos),"interchange_debito_usd":str(debitos),
        "interchange_neto_usd":str(creditos-debitos),"paginas":paginas,
        "certificado":False,"conciliado_host":False}


def contrastar_interchange(texto, monetario):
    """Acredita blancos de un lado solo por controles de pagina y ambos reportes."""
    controles = {"VSS-110": [], "VSS-115": []}
    seccion = None
    pagina_actual = None
    for f in importar_lineas(texto):
        r, l = f["reporte"], f["texto_original"].strip()
        clave = (r, f["pagina"])
        if clave != pagina_actual:
            seccion = None
            pagina_actual = clave
        if l in ("ACQUIRER TRANSACTIONS", "ISSUER TRANSACTIONS", "OTHER TRANSACTIONS"):
            seccion = l
        if (r == "VSS-110" and l.startswith("TOTAL INTERCHANGE VALUE") or
            r == "VSS-115" and seccion == "ACQUIRER TRANSACTIONS" and l.startswith("TOTAL INTERCHANGE ")):
            tokens = [t for t in l.split() if "." in t]
            if len(tokens) != 3:
                raise ErrorVSSIntegral("Control interchange sin tres importes")
            cr, db, neto = [leer_importe(t) for t in tokens]
            if cr["signo"] or db["signo"] or (not neto["signo"] and Decimal(neto["importe"]) != 0):
                raise ErrorVSSIntegral("Naturaleza de control interchange invalida")
            controles[r].append((Decimal(cr["importe"]),Decimal(db["importe"]),Decimal(neto["valor_firmado"])))
    esperado = tuple(Decimal(monetario[k]) for k in ("interchange_credito_usd","interchange_debito_usd","interchange_neto_usd"))
    if any(v != [esperado] for v in controles.values()):
        raise ErrorVSSIntegral("Interchange VSS-110/115/120 no coincide")
