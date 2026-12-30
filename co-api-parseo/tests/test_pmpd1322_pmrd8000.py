"""Parsers de los listados Host PMPD1322 (INCIDENCIAS / INCID-REDEBAN-2) y PMRD8000.

Las cabeceras replican byte a byte los archivos reales
COBD.MP.FISD1.MPD1322.MPLC5431/5432.D1261125.TXT (133 columnas, ASA en la
columna 1, CRLF). Las lineas de detalle del 5434 son las de Control-D del
13-11-2026 (incidencia LATAM); las del 5431/5432 son sinteticas, alineadas
bajo su encabezado, porque las muestras reales no traen incidencias.
"""
from decimal import Decimal

from app.parsers.pmpd1322 import PMPD1322Parser, PMPD1322RedebanParser, enmascarar_tarjeta
from app.parsers.pmrd8000 import PMRD8000Parser
from app.repositories.resultados.generic import ResultRepository

ANCHO = 133


class L:
    def __init__(self, asa=" "):
        self.buf = [" "] * ANCHO
        self.buf[0] = asa

    def en(self, col, texto):
        for i, ch in enumerate(texto):
            self.buf[col - 1 + i] = ch
        return self

    def fin(self, col, texto):
        return self.en(col - len(texto) + 1, texto)

    def __str__(self):
        return "".join(self.buf)


def cabecera(programa, titulo, col_titulo, columnas, pagina=1, fecha="13-11-2026"):
    return [
        L("1").en(3, "BBVA").en(49, "MEDIOS DE PAGO - CENTRO ADMINISTRADOR").en(115, "FECHA:").en(123, fecha),
        L(" ").en(3, programa).en(col_titulo, titulo).en(115, "PAGINA:").fin(132, str(pagina)),
        L("0").en(3, "OFICINA:").en(17, "0017"),
        L("0").en(2, "-" * (ANCHO - 1)),
        columnas,
        L(" ").en(2, "-" * (ANCHO - 1)),
    ]


COLS_5434 = (L(" ").en(2, "-").en(6, "NUMERO").en(17, "NUMERO REFERENCIA").en(41, "C. INC.").en(51, "RAZON")
             .en(62, "NUMERO DE TARJETA").en(88, "FECHA OPERACION").en(117, "IMPORTE").en(127, "COD M/O"))
COLS_5431 = (L(" ").en(2, "--- NUMERO").en(14, "---NUMERO REFERENCIA").en(41, "C. INC.").en(51, "RAZON")
             .en(61, "C. SOL.").en(71, "M. RAZON").en(81, "N. CHBK."))
COLS_5432 = (L(" ").en(2, "--- NUMERO").en(14, "---NUMERO REFERENCIA").en(41, "C. INC.").en(51, "RAZON")
             .en(61, "C. SOL.").en(71, "M. RAZON").en(81, "N. CHBK.").en(91, "IMPORTE ACTUAL")
             .en(115, "IMPORTE INCOMING"))


def escribir(tmp_path, lineas, nombre="listado.TXT"):
    p = tmp_path / nombre
    p.write_bytes("".join(str(x) + "\r\n" for x in lineas).encode("ascii"))
    return p


def listado_5434(tmp_path):
    return escribir(tmp_path, cabecera("MPLS5434", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5434) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(41, "05").en(51, "00").en(63, "4924894755793776")
        .en(91, "2026-10-11").fin(124, "397,125.00").en(128, "00"),
        L("0").en(17, "LATAM AIRLINES GROUP S A"),
    ])


def test_5434_incidencia_latam(tmp_path):
    r = PMPD1322Parser().parse(listado_5434(tmp_path))
    assert r.errors == [] and r.diagnosticos == []
    assert len(r.reportes) == 1 and len(r.records) == 1
    inc, op = r.reportes[0], r.records[0]
    assert inc["numero"] == "1" and inc["numero_referencia"] == "4559861110261175432423"
    assert inc["codigo_incidencia"] == "05" and inc["razon"] == "00" and inc["oficina"] == "0017"
    assert inc["descripcion"] == "LATAM AIRLINES GROUP S A"
    assert op["_report_key"] == inc["_key"]
    assert op["fecha_operacion"] == "2026-10-11" and op["importe"] == Decimal("397125.00")
    assert op["codigo_mo"] == "00" and op["numero_pagina"] == 1


def test_5434_enmascara_la_tarjeta(tmp_path):
    r = PMPD1322Parser().parse(listado_5434(tmp_path))
    assert r.reportes[0]["numero_tarjeta"] == "492489******3776"
    assert "4924894755793776" not in str(r.reportes) + str(r.records)


def test_enmascarar_tarjeta():
    assert enmascarar_tarjeta("4924894755793776") == "492489******3776"
    assert enmascarar_tarjeta("") == "" and enmascarar_tarjeta("1234") == "1234"


def test_5434_solo_cabecera_no_trae_incidencias(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5434", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5434))
    r = PMPD1322Parser().parse(p)
    assert r.errors == [] and r.records == [] and r.reportes == []


def test_pmpd1322_rechaza_listado_de_consistencia(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5431", "CONSISTENCIA: RECIBIDAS NO ENCONTRADAS", 44, COLS_5431))
    r = PMPD1322Parser().parse(p)
    assert [e.codigo for e in r.errors] == ["HEADER_INVALIDO"]
    assert "MPLS5434" in r.errors[0].mensaje and "MPLS5431" in r.errors[0].mensaje
    assert r.records == []


def test_redeban_rechaza_mep_incidencias(tmp_path):
    r = PMPD1322RedebanParser().parse(listado_5434(tmp_path))
    assert [e.codigo for e in r.errors] == ["HEADER_INVALIDO"]


def test_archivo_sin_cabecera(tmp_path):
    p = escribir(tmp_path, ["cualquier cosa"])
    r = PMPD1322RedebanParser().parse(p)
    assert [e.codigo for e in r.errors] == ["HEADER_INVALIDO"]


def test_5432_con_monto_diferente_varias_paginas(tmp_path):
    p = escribir(tmp_path,
                 cabecera("MPLS5432", "CONSISTENCIA: ENCONTRADAS CON MONTO DIFERENTE", 43, COLS_5432, pagina=1) + [
                     L("0").fin(11, "1").en(17, "7451234567890123456789").en(43, "05").en(53, "12").en(63, "01")
                     .en(73, "4837").en(83, "123456").fin(104, "150,000.00").fin(130, "145,500.00"),
                     L(" ").en(17, "COMERCIO UNO SAS"),
                 ] + cabecera("MPLS5432", "CONSISTENCIA: ENCONTRADAS CON MONTO DIFERENTE", 43, COLS_5432, pagina=2) + [
                     L("0").fin(11, "2").en(17, "7451234567890123456790").en(43, "05").en(53, "12")
                     .fin(104, "1,234,567,890.50").fin(130, "20.00-"),
                 ])
    r = PMPD1322RedebanParser().parse(p)
    assert r.errors == [] and r.diagnosticos == []
    a, b = r.records
    assert a["programa"] == "MPLS5432" and a["titulo_listado"] == "CONSISTENCIA: ENCONTRADAS CON MONTO DIFERENTE"
    assert a["fecha_listado"] == "2026-11-13" and a["numero_pagina"] == 1 and b["numero_pagina"] == 2
    assert (a["numero"], a["codigo_incidencia"], a["razon"]) == ("1", "05", "12")
    assert (a["codigo_solicitud"], a["motivo_razon"], a["numero_chargeback"]) == ("01", "4837", "123456")
    assert a["importe_actual"] == Decimal("150000.00") and a["importe_incoming"] == Decimal("145500.00")
    assert a["descripcion"] == "COMERCIO UNO SAS"
    assert b["importe_actual"] == Decimal("1234567890.50") and b["importe_incoming"] == Decimal("-20.00")
    assert b["descripcion"] is None and b["codigo_solicitud"] is None
    assert len(a["linea_original"]) <= 200


def test_5431_con_una_incidencia(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5431", "CONSISTENCIA: RECIBIDAS NO ENCONTRADAS", 44, COLS_5431) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(43, "05").en(53, "00"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    assert r.errors == [] and len(r.records) == 1
    assert r.records[0]["programa"] == "MPLS5431" and r.records[0]["numero_referencia"] == "4559861110261175432423"


def test_linea_original_enmascara_pan(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5431", "CONSISTENCIA: RECIBIDAS NO ENCONTRADAS", 44, COLS_5431) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(43, "05").en(90, "4924894755793776"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    linea = r.records[0]["linea_original"]
    assert "4924894755793776" not in linea and "492489******3776" in linea
    # la referencia (23 digitos, no es tarjeta) se conserva
    assert "4559861110261175432423" in linea


def test_importe_invalido_es_error(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5432", "CONSISTENCIA: ENCONTRADAS CON MONTO DIFERENTE", 43, COLS_5432) + [
        L("0").fin(11, "1").en(17, "7451234567890123456789").en(43, "05").fin(104, "1X0.00"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    assert [e.codigo for e in r.errors] == ["IMPORTE_INVALIDO"] and r.records == []


# ---------------------------------------------------------------- PMRD8000

def cab_pmrd(pagina):
    return [
        L("1").en(2, "0013 BBV - BANCO GANADERO").en(64, "MRLS7801").en(116, "PAGINA:").fin(133, str(pagina)),
        L(" ").en(3, "0017 DEPARTAMENTO DE TARJETAS").en(117, "FECHA: 12-11-2026"),
        L(" ").en(47, "GENERACION ARCHIVO OUTGOING - ASCREDIBANCO"),
        L(" ").en(54, "CANJE ENVIADO DEL 12-11-2026"),
        L("0").en(2, "DETALLE").en(33, "N.REG.").en(43, "VLR.OPERACIONES").en(65, "VLR.PROPINAS")
        .en(87, "VLR.TOTAL").en(102, "VLR.DESCUENTO").en(119, "VLR.INTERCAMBIO"),
        L("0").en(70, "VLR.IVA"),
        L("-"),
    ]


def valores(asa, etiqueta, nreg, oper, total, interc, iva="0.00"):
    l = L(asa)
    if etiqueta:
        l.en(2, etiqueta)
    if nreg:
        l.fin(38, nreg)
    return [l.fin(57, oper).fin(76, "0.00").fin(95, total).fin(114, "0.00").fin(133, interc), L(" ").fin(76, iva)]


def test_pmrd8000_secciones_conceptos_y_totales(tmp_path):
    p = escribir(tmp_path, cab_pmrd(1) + [
        L("0").en(2, "A D Q U I R I E N T E   A M E R I C A N"),
        *valores("0", "T O T A L", "", "0.00", "0.00", "0.00"),
    ] + cab_pmrd(2) + [
        L("0").en(2, "A D Q U I R I E N T E   V I S A"),
        L("0").en(3, "ORIGINAL PAGOS"),
        *valores(" ", "", "128", "265,290,228.00", "265,290,228.00", "265,290,228.00", iva="1,500.00"),
        *valores("0", "T O T A L", "", "-265,290,228.00", "-265,290,228.00", "-265,290,228.00"),
        L("0").en(2, "E M I S O R   T D"),
        *valores("0", "T O T A L", "", "0.00", "0.00", "0.00"),
    ])
    r = PMRD8000Parser().parse(p)
    assert r.errors == []
    filas = [(x["seccion"], x["detalle"]) for x in r.records]
    assert filas == [("ADQUIRIENTE AMERICAN", "TOTAL"), ("ADQUIRIENTE VISA", "ORIGINAL PAGOS"),
                     ("ADQUIRIENTE VISA", "TOTAL"), ("EMISOR TD", "TOTAL")]
    visa = r.records[1]
    assert visa["numero_registros"] == 128 and visa["valor_operaciones"] == Decimal("265290228.00")
    assert visa["valor_total"] == Decimal("265290228.00") and visa["valor_intercambio"] == Decimal("265290228.00")
    assert visa["valor_iva"] == Decimal("1500.00") and visa["valor_propinas"] == Decimal("0.00")
    assert r.records[2]["valor_operaciones"] == Decimal("-265290228.00")
    assert {"codigo": "PROGRAMA", "obtenido": "MRLS7801"} in r.controls


def test_pmrd8000_sin_encabezado_es_error(tmp_path):
    p = escribir(tmp_path, ["0A D Q U I R I E N T E   V I S A"])
    r = PMRD8000Parser().parse(p)
    assert "HEADER_INVALIDO" in [e.codigo for e in r.errors] and r.records == []


# ---------------------------------------------- persistencia padre + detalle

class FakeConn:
    def __init__(self):
        self.sql = []
        self.next_id = 100

    def execute(self, sql, params=()):
        self.sql.append((sql, list(params)))
        conn = self

        class Cur:
            def fetchone(self_inner):
                conn.next_id += 1
                return (conn.next_id,)
        return Cur()


def _sql_texto(q):
    """Texto del SQL compuesto con psycopg.sql (sin conexion): identificadores
    sin comillas y en mayuscula, para comparar con el SQL esperado."""
    from psycopg import sql
    if isinstance(q, str):
        return q
    if isinstance(q, sql.Composed):
        return "".join(_sql_texto(parte) for parte in q)
    if isinstance(q, sql.Identifier):
        return ".".join(q._obj).upper()
    if isinstance(q, sql.SQL):
        return q._obj
    return "%s"


def test_pmpd1322_persiste_incidencia_y_operacion_con_fk(tmp_path):
    r = PMPD1322Parser().parse(listado_5434(tmp_path))
    conn = FakeConn()
    n = ResultRepository(conn).insert_records("PMPD1322", 7, r.records, reportes=r.reportes)
    assert n == 1
    sqls = [_sql_texto(s) for s, _ in conn.sql]
    assert "DELETE FROM CON_PMPD1322_OPERACION WHERE ID_INCIDENCIA IN (SELECT ID_PMPD1322_INCIDENCIA" in sqls[0]
    assert sqls[2].startswith("INSERT INTO CON_PMPD1322_INCIDENCIA") and "RETURNING ID_PMPD1322_INCIDENCIA" in sqls[2]
    assert sqls[3].startswith("INSERT INTO CON_PMPD1322_OPERACION (ID_ARCHIVO,ID_INCIDENCIA,NUMERO_LINEA,")
    assert conn.sql[3][1][:2] == [7, 101]


# ------------------------------------- mismas validaciones que los demas parsers

import pytest
from app.repositories.error_registro import ErrorRegistroRepository

XLSX = b"PK\x03\x04" + b"\x00" * 40 + b"xl/workbook.xml"


@pytest.mark.parametrize("parser", [PMPD1322Parser(), PMPD1322RedebanParser(), PMRD8000Parser()],
                         ids=lambda p: p.tipo_insumo)
def test_excel_cargado_por_error_es_header_invalido(tmp_path, parser):
    p = tmp_path / "101126.xlsx"
    p.write_bytes(XLSX)
    r = parser.parse(p)
    assert [e.codigo for e in r.errors] == ["HEADER_INVALIDO"] and r.records == []
    assert "Excel" in r.errors[0].mensaje and f"Encabezado {parser.tipo_insumo} no coincide" in r.errors[0].mensaje
    assert "\x00" not in str(r.errors)


def test_pmrd8000_archivo_vacio(tmp_path):
    p = tmp_path / "vacio.TXT"
    p.write_bytes(b"\r\n  \r\n")
    assert [e.codigo for e in PMRD8000Parser().parse(p).errors] == ["ARCHIVO_VACIO"]


@pytest.mark.parametrize("contenido", [b"", b"\r\n  \r\n", b"\x00" * 50 + b"\r\n" + b" \x00" * 10],
                         ids=["0_bytes", "espacios", "solo_nul"])
@pytest.mark.parametrize("parser", [PMPD1322Parser(), PMPD1322RedebanParser()], ids=lambda p: p.tipo_insumo)
def test_listado_de_incidencias_vacio_es_dia_sin_incidencias(tmp_path, parser, contenido):
    """Produccion: COBP...MPLC5435.D1261210.TXT llega en 0 bytes (no hubo
    incidencias Redeban ese dia). No bloquea la jornada."""
    p = tmp_path / "COBP.MP.FISD1.MPD1322.MPLC5435.D1261210.TXT"
    p.write_bytes(contenido)
    r = parser.parse(p)
    assert r.errors == [] and r.records == [] and r.reportes == []
    assert [d.codigo for d in r.diagnosticos] == ["LISTADO_SIN_INCIDENCIAS"]
    assert {"codigo": "TOTAL_INCIDENCIAS", "obtenido": 0} in r.controls


@pytest.mark.parametrize("parser", [PMPD1322Parser(), PMPD1322RedebanParser(), PMRD8000Parser()],
                         ids=lambda p: p.tipo_insumo)
def test_binario_con_nul_es_header_invalido(tmp_path, parser):
    p = tmp_path / "x.TXT"
    p.write_bytes(b"abc\x00def")
    errores = parser.parse(p).errors
    assert [e.codigo for e in errores] == ["HEADER_INVALIDO"]
    assert "\x00" not in errores[0].mensaje + (errores[0].valor_origen or "")


def test_pmrd8000_archivo_solo_nul_es_vacio(tmp_path):
    p = tmp_path / "x.TXT"
    p.write_bytes(b"\x00" * 50 + b"\r\n" + b" \x00" * 10)
    assert [e.codigo for e in PMRD8000Parser().parse(p).errors] == ["ARCHIVO_VACIO"]


def test_texto_de_otro_insumo_es_un_solo_header_invalido(tmp_path):
    p = tmp_path / "DESCARHA22_F261113.TXT"
    p.write_text("TX_ORIGEN|TABLA_ORIGEN|EMPRESA\nHA22|INTERFAZ|0013\n", encoding="ascii")
    for parser in (PMPD1322Parser(), PMPD1322RedebanParser(), PMRD8000Parser()):
        r = parser.parse(p)
        assert [e.codigo for e in r.errors] == ["HEADER_INVALIDO"], parser.tipo_insumo


def test_error_registro_quita_nul_antes_de_guardar():
    from app.ingestion.result import RecordError
    conn = FakeConn()
    ErrorRegistroRepository(conn).save_many(1, "PMRD8000", "PROCESAMIENTO", "c",
                                            [RecordError(1, "C\x00", "HEADER_INVALIDO", "m\x00", "v\x00")])
    params = conn.sql[1][1]
    assert all("\x00" not in str(x) for x in params)


# ------------------------- validaciones fusionadas desde "Host batch"

def _codigos(lista):
    return [e.codigo for e in lista]


def test_5434_incidencia_sin_referencia_es_incompleta(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5434", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5434) + [
        L("0").fin(11, "1").en(41, "05").en(91, "2026-10-11").fin(124, "397,125.00"),
        L("0").en(17, "LATAM AIRLINES GROUP S A"),
    ])
    r = PMPD1322Parser().parse(p)
    assert _codigos(r.errors) == ["INCIDENCIA_INCOMPLETA"] and r.records == []
    assert "NUMERO_REFERENCIA" in r.errors[0].mensaje


def test_5434_sin_importe_es_incompleta(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5434", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5434) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(41, "05").en(91, "2026-10-11"),
        L("0").en(17, "LATAM AIRLINES GROUP S A"),
    ])
    r = PMPD1322Parser().parse(p)
    assert _codigos(r.errors) == ["INCIDENCIA_INCOMPLETA"] and "IMPORTE" in r.errors[0].mensaje


def test_5434_sin_comercio_es_diagnostico(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5434", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5434) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(41, "05").en(91, "2026-10-11")
        .fin(124, "397,125.00"),
    ])
    r = PMPD1322Parser().parse(p)
    assert r.errors == [] and len(r.records) == 1
    assert _codigos(r.diagnosticos) == ["INCIDENCIA_SIN_COMERCIO"]


def test_redeban_sin_codigo_incidencia_es_incompleta(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5431", "CONSISTENCIA: RECIBIDAS NO ENCONTRADAS", 44, COLS_5431) + [
        L("0").fin(11, "1").en(17, "4559861110261175432423"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    assert _codigos(r.errors) == ["INCIDENCIA_INCOMPLETA"] and "CODIGO_INCIDENCIA" in r.errors[0].mensaje


def test_fecha_de_listado_nula_no_bloquea(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5431", "CONSISTENCIA: RECIBIDAS NO ENCONTRADAS", 44, COLS_5431,
                                    fecha="00-00-0000") + [
        L("0").fin(11, "1").en(17, "4559861110261175432423").en(43, "05").en(53, "00"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    assert r.errors == [] and r.records[0]["fecha_listado"] is None
    assert _codigos(r.diagnosticos) == ["FECHA_LISTADO_NULA"]


def test_controles_fecha_listado(tmp_path):
    r = PMPD1322Parser().parse(listado_5434(tmp_path))
    assert {"codigo": "FECHA_LISTADO", "obtenido": "2026-11-13"} in r.controls


def _pmrd(tmp_path, cuerpo, cab=None):
    return escribir(tmp_path, (cab or cab_pmrd(1)) + cuerpo)


def test_pmrd8000_devuelve_fecha_de_canje(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"), *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")])
    r = PMRD8000Parser().parse(p)
    assert r.errors == [] and {"codigo": "FECHA_CONTENIDO", "obtenido": "2026-11-12"} in r.controls


def test_pmrd8000_sin_fecha_de_canje_es_header_invalido(tmp_path):
    cab = [l for l in cab_pmrd(1) if "CANJE ENVIADO" not in str(l)]
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"), *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")],
              cab)
    r = PMRD8000Parser().parse(p)
    assert _codigos(r.errors) == ["HEADER_INVALIDO"] and "CANJE ENVIADO DEL" in r.errors[0].mensaje


def test_pmrd8000_dos_fechas_de_canje_es_header_invalido(tmp_path):
    cab2 = [L(" ").en(54, "CANJE ENVIADO DEL 13-11-2026") if "CANJE ENVIADO" in str(l) else l for l in cab_pmrd(2)]
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"), *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")]
              + cab2 + [L("0").en(2, "E M I S O R   T C"), *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")])
    r = PMRD8000Parser().parse(p)
    assert _codigos(r.errors) == ["HEADER_INVALIDO"] and r.errors[0].valor_origen == "12-11-2026, 13-11-2026"


def test_pmrd8000_total_repetido_es_error(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"),
                         *valores("0", "T O T A L", "", "0.00", "0.00", "0.00"),
                         *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")])
    r = PMRD8000Parser().parse(p)
    assert _codigos(r.errors) == ["TOTAL_REPETIDO"] and r.records == []


def test_pmrd8000_cuadre_concepto_vs_total(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "A D Q U I R I E N T E   V I S A"), L("0").en(3, "ORIGINAL PAGOS"),
                         *valores(" ", "", "128", "100.00", "100.00", "100.00"),
                         *valores("0", "T O T A L", "", "-100.00", "-90.00", "-100.00")])
    r = PMRD8000Parser().parse(p)
    assert r.errors == [] and len(r.records) == 2
    assert _codigos(r.diagnosticos) == ["CUADRE_SECCION_DIFERENTE"]
    assert r.diagnosticos[0].campo == "VALOR_TOTAL"


def test_pmrd8000_concepto_sin_importes_y_seccion_sin_total(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "A D Q U I R I E N T E   V I S A"), L("0").en(3, "ORIGINAL PAGOS"),
                         L("0").en(3, "REVERSOS"),
                         *valores(" ", "", "2", "10.00", "10.00", "10.00")])
    r = PMRD8000Parser().parse(p)
    assert r.errors == []
    assert _codigos(r.diagnosticos) == ["CONCEPTO_SIN_IMPORTES", "SECCION_SIN_TOTAL"]
    assert r.diagnosticos[0].valor_origen == "ORIGINAL PAGOS" and r.records[0]["detalle"] == "REVERSOS"


def test_pmrd8000_fila_sin_iva_es_diagnostico(tmp_path):
    fila, _ = valores("0", "T O T A L", "", "0.00", "0.00", "0.00")
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"), fila])
    r = PMRD8000Parser().parse(p)
    assert r.errors == [] and _codigos(r.diagnosticos) == ["IVA_FALTANTE"]


# --------------------------------------------- huella y fecha del contenido

from app.ingestion.huella import (diagnostico_duplicado, fecha_jornada, sha256_archivo,  # noqa: E402
                                  validar_fecha_contenido, version_parser)


def _pmrd_ok(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"), *valores("0", "T O T A L", "", "0.00", "0.00", "0.00")])
    return PMRD8000Parser().parse(p)


def test_fecha_contenido_coincide_con_jornada_menos_desfase(tmp_path):
    r = _pmrd_ok(tmp_path)
    validar_fecha_contenido(PMRD8000Parser(), r, "2026-11-12/PMRD8000/128_x.TXT")
    assert r.errors == [] and len(r.records) == 1


def test_fecha_contenido_de_otra_jornada_es_error(tmp_path):
    r = _pmrd_ok(tmp_path)
    validar_fecha_contenido(PMRD8000Parser(), r, "2026-11-13/PMRD8000/128_x.TXT")
    assert _codigos(r.errors) == ["FECHA_NO_COINCIDE_CON_ARCHIVO"] and r.records == []
    assert "corresponde a 2026-11-12, no a 2026-11-13" in r.errors[0].mensaje


def test_fecha_contenido_no_aplica_a_parsers_sin_desfase(tmp_path):
    r = PMPD1322Parser().parse(listado_5434(tmp_path))
    r.controls.append({"codigo": "FECHA_CONTENIDO", "obtenido": "2000-01-01"})
    validar_fecha_contenido(PMPD1322Parser(), r, "2026-11-13/PMPD1322/1_x.TXT")
    assert r.errors == []


def test_huella(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"abc")
    assert sha256_archivo(p) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert version_parser(PMRD8000Parser()) == "PMRD8000:3"
    assert fecha_jornada("2026-11-13/PMRD8000/1_x.TXT") == "2026-11-13" and fecha_jornada("x/y") is None
    assert diagnostico_duplicado(None) is None
    d = diagnostico_duplicado((128, "2026-11-13"))
    assert d.codigo == "ARCHIVO_DUPLICADO" and "2026-11-13" in d.mensaje


# ------------------------------- formato de produccion (carpeta 1130, COBP...)

COLS_5435 = COLS_5434


def test_5435_incidencias_redeban(tmp_path):
    """MPLS5435: mismo layout que el 5434, FECHA 00-00-0000, sin oficina y el
    NUMERO como "0000001" desde la columna 2 (bajo el guion del encabezado)."""
    cab = cabecera("MPLS5435", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5435, fecha="00-00-0000")
    cab[2] = L("0").en(3, "OFICINA:")
    p = escribir(tmp_path, cab + [
        L("0").en(2, "0000001").en(17, "175334985803").en(44, "05").en(51, "DE BAJA").en(63, "4924894755793776")
        .en(91, "2026-11-27").fin(124, "12,900.00").en(128, "00"),
        L("0").en(17, "DLO*GOOGLE GOOGLEONE 2"),
    ])
    r = PMPD1322RedebanParser().parse(p)
    assert r.errors == [] and _codigos(r.diagnosticos) == ["FECHA_LISTADO_NULA"]
    (x,) = r.records
    assert (x["programa"], x["numero"], x["numero_referencia"]) == ("MPLS5435", "0000001", "175334985803")
    assert (x["codigo_incidencia"], x["razon"], x["oficina"], x["fecha_listado"]) == ("05", "DE BAJA", None, None)
    assert x["numero_tarjeta"] == "492489******3776" and x["fecha_operacion"] == "2026-11-27"
    assert x["importe"] == Decimal("12900.00") and x["codigo_mo"] == "00"
    assert x["descripcion"] == "DLO*GOOGLE GOOGLEONE 2"
    assert "4924894755793776" not in str(r.records)


def test_5435_no_es_insumo_incidencias(tmp_path):
    p = escribir(tmp_path, cabecera("MPLS5435", "LISTADO DE TODAS LAS INCIDENCIAS RECIBIDAS", 46, COLS_5435))
    assert _codigos(PMPD1322Parser().parse(p).errors) == ["HEADER_INVALIDO"]


def test_pmrd8000_produccion_con_nul_e_iva_sueltos(tmp_path):
    """Spool de produccion: renglones del formulario rellenos con NUL y un
    VLR.IVA 0.00 suelto en cada renglon libre despues de la fila."""
    nul = L(" ").en(2, "#" * 56).fin(76, "0.00").en(77, "#" * 57)
    iva = L(" ").fin(76, "0.00")
    p = _pmrd(tmp_path, [L("0").en(2, "A D Q U I R I E N T E   V I S A"), L(" "), nul,
                         L(" ").en(3, "ORIGINAL PAGOS"),
                         *valores(" ", "", "529", "989,142,139.00", "989,142,139.00", "989,142,139.00"),
                         iva, iva, iva,
                         *valores("0", " T O T A L", "", "-989,142,139.00", "-989,142,139.00", "-989,142,139.00"),
                         L("0").en(2, "E M I S O R  T C"), L(" ").en(3, "DEVOLUCION VENTAS"),
                         *valores(" ", "", "7", "4,698,079.00", "4,698,079.00", "4,674,970.00"), iva,
                         *valores("0", " T O T A L", "", "-4,698,079.00", "-4,698,079.00", "-4,674,970.00")])
    p.write_bytes(p.read_bytes().replace(b"#", b"\x00"))
    assert b"\x00" in p.read_bytes()
    r = PMRD8000Parser().parse(p)
    assert r.errors == [] and r.diagnosticos == []
    assert [(x["seccion"], x["detalle"]) for x in r.records] == [
        ("ADQUIRIENTE VISA", "ORIGINAL PAGOS"), ("ADQUIRIENTE VISA", "TOTAL"),
        ("EMISOR TC", "DEVOLUCION VENTAS"), ("EMISOR TC", "TOTAL")]
    assert r.records[0]["numero_registros"] == 529


def test_pmrd8000_iva_suelto_distinto_de_cero_es_error(tmp_path):
    p = _pmrd(tmp_path, [L("0").en(2, "E M I S O R   T D"),
                         *valores("0", "T O T A L", "", "0.00", "0.00", "0.00"), L(" ").fin(76, "15.00")])
    r = PMRD8000Parser().parse(p)
    assert _codigos(r.errors) == ["IVA_SIN_FILA"] and r.records == []
