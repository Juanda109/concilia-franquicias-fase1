"""CAET: COD_ERROR (posiciones 198-199) "T " y " S" no son rechazo.

Verificado con el cuadre real del 10-12-2026: esas lineas se suman en el
canje recibido. Lineas sinteticas, tarjeta ficticia.
"""
from app.parsers import caet


def _linea(tx="06", cod="00", bin_tarjeta="491268", vl="0000150000"):
    l = [" "] * 280
    def put(pos, txt):
        l[pos - 1:pos - 1 + len(txt)] = list(txt)
    put(1, tx)
    put(9, "491268")
    put(15, "101226")
    put(56, "000" + bin_tarjeta + "0000001234")
    put(123, vl[-9:])
    put(141, vl[-9:])
    put(150, "01")
    put(152, "00")
    put(196, "11")
    put(198, cod)
    put(200, "00")
    put(266, "00")
    return "".join(l)


def _parse(tmp_path, monkeypatch, lineas):
    monkeypatch.setattr(caet, "_cargar_bines", lambda: {491268: "DEBITO"})
    f = tmp_path / "caet.txt"
    f.write_text("\n".join(lineas), encoding="utf-8")
    return caet.CAETParser().parse(f)


def test_indicadores_t_y_s_se_clasifican(tmp_path, monkeypatch):
    r = _parse(tmp_path, monkeypatch, [_linea(cod="00"), _linea(cod="T "), _linea(cod=" S")])
    assert not r.errors
    assert len(r.records) == 3
    assert {x["CUENTA"] for x in r.records} == {"017-CANJE RECIBIDO TARJETA DEBITO"}


def test_otro_codigo_sigue_descartandose(tmp_path, monkeypatch):
    r = _parse(tmp_path, monkeypatch, [_linea(cod="05")])
    assert r.records == []
    assert any(c["codigo"] == "DESCARTADOS_COD_ERROR_NO_APLICABLE" for c in r.controls)
