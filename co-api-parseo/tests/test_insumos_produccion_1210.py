"""Ajustes tomados de los insumos reales del 10-12-2026
(Docs/Insumos produccion/1210). Las lineas son sinteticas con el mismo layout:
las tarjetas de prueba no son reales."""
from openpyxl import Workbook

import app.parsers.cant as cant
from app.parsers._tarjeta import enmascarar_campo_tarjeta
from app.parsers.carta_compensacion import CartaCompensacionParser
from app.parsers.depo import DEPOParser

PAN_VISA = "4111111111111111"      # tarjeta de prueba estandar
PAN_AMEX = "378282246310005"       # tarjeta de prueba estandar


def test_enmascarar_campo_tarjeta_conserva_ceros_de_relleno_y_bin():
    assert enmascarar_campo_tarjeta("000" + PAN_VISA) == "000411111******1111"
    assert enmascarar_campo_tarjeta("0000" + PAN_AMEX) == "0000378282*****0005"


def test_enmascarar_campo_tarjeta_deja_valores_que_no_son_pan():
    assert enmascarar_campo_tarjeta("") == ""
    assert enmascarar_campo_tarjeta("0" * 19) == "0" * 19
    assert enmascarar_campo_tarjeta("0000000000000012345") == "0000000000000012345"


def _linea_canje(tx, tarjeta, cod_error="00", valor="000119900"):
    """Linea CANT de 280 posiciones (layout de GOF.MRD0001.RD002.F261210.CANT.TXT)."""
    b = [" "] * 280
    def put(pos, txt):
        b[pos - 1:pos - 1 + len(txt)] = list(txt)
    put(1, tx); put(9, "411111"); put(15, "261210"); put(56, tarjeta)
    put(123, valor); put(141, valor); put(198, cod_error)
    return "".join(b)


def test_cant_persiste_tarjeta_enmascarada_y_tipo_por_bin(tmp_path, monkeypatch):
    monkeypatch.setattr(cant, "_bines_cache", {411111: "CREDITO"})
    p = tmp_path / "GOF.MRD0001.RD002.F261210.CANT.TXT"
    p.write_text(_linea_canje("08", "000" + PAN_VISA) + "\r\n", encoding="ascii")
    r = cant.CANTParser().parse(p)
    assert r.errors == [] and len(r.records) == 1
    fila = r.records[0]
    assert fila["TIPO"] == "CREDITO" and fila["CUENTA"] == "017-ORIGINAL REEMBOLSOS CREDITO"
    assert fila["TARJETA"] == "000411111******1111"
    assert PAN_VISA not in str(r.records)


def test_depo_persiste_no_tarjeta_enmascarada_y_amex_por_bin(tmp_path):
    linea = ("06" + " " * 53 + "0000" + PAN_AMEX).ljust(280)
    p = tmp_path / "GOF.E0007.GRMRV05.F261210.RD001.DEPO.TXT"
    p.write_text(linea + "\r\n", encoding="ascii")
    r = DEPOParser().parse(p)
    assert len(r.records) == 1
    fila = r.records[0]
    assert fila["AMEX_NACIONAL"] == "AMEX INTERNACIONAL"  # 378282 no esta en la hoja "bines amex"
    assert fila["NO_TARJETA"] == "0000378282*****0005"
    assert PAN_AMEX not in str(r.records)


def _hoja_224(lineas):
    wb = Workbook()
    ws = wb.active
    for i, linea in enumerate(lineas, 1):
        ws.cell(i, 1, linea)
    return ws


def _parse_224(lineas):
    from app.ingestion.result import IngestionResult
    r = IngestionResult("CARTA_COMPENSACION")
    descartes, neta = {}, []
    CartaCompensacionParser()._parse_224(_hoja_224(lineas), r,
                                         lambda m: descartes.__setitem__(m, descartes.get(m, 0) + 1), neta)
    return r, descartes, neta


def test_carta_cargo_de_repetido_con_el_mismo_valor_es_una_sola_posicion_neta():
    # 101226.xlsx, hoja "carta compensacion 224A", filas 91 y 92.
    r, descartes, neta = _parse_224(["     CARGO DE $               46.521.125.405-",
                                     "     CARGO DE $               46.521.125.405-"])
    assert neta == [-46521125405]
    assert descartes == {"POSICION_NETA_REPETIDA": 1}
    assert [x["motivo_codigo"] for x in r.records] == ["POSICION_NETA"]


def test_carta_cargo_de_con_otro_valor_no_se_descarta():
    _, descartes, neta = _parse_224(["     CARGO DE $               46.521.125.405-",
                                     "     CARGO DE $               1.000-"])
    assert neta == [-46521125405, -1000]  # el cuadre 224A vs 228A lo marca DESCUADRE_POSICION_NETA
    assert descartes == {}
