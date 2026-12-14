"""Hoja CAI 160 A de la Carta de Compensacion (listado sumario por codigo y BIN).

Las lineas siguen el formato real (Carta del 10-12-2026): tres grupos
RECIBIDO, ENVIADO y CONSOLIDADO; con NRO 0 la hoja deja en blanco compras y
valor total del grupo.
"""
from openpyxl import Workbook

from app.ingestion.result import IngestionResult
from app.parsers.carta_compensacion import CartaCompensacionParser, _grupos_cai160


def _pagina(bin_, nombre, lineas):
    return [
        " CAI0160A    LISTADO SUMARIO DEL INTERCAMBIO CLASIFICADO POR CODIGO DE TRANSACCION",
        "0             ENTIDAD FINANCIERA: BBVA",
        f"              {bin_}    {nombre}",
        " CD   ---DESCRIPCION----",
        *lineas,
    ]


def _hoja(lineas):
    wb = Workbook()
    ws = wb.active
    ws.title = "CAI 160 A"
    for i, linea in enumerate(lineas, 1):
        ws.cell(i, 1, linea)
    return ws


def _parse(lineas):
    r = IngestionResult("CARTA_COMPENSACION")
    descartes = {}
    CartaCompensacionParser()._parse_cai160(_hoja(lineas), r, lambda m: descartes.__setitem__(m, descartes.get(m, 0) + 1))
    return r, descartes


SIN_MOVIMIENTO = "002  ORIGINAL AVANCES        0                        0           0                     0                        0           0                    0                        0          0           0   "
PAGINA_RECIBIDO = _pagina("404280", "PLATINUM BBVA", [
    SIN_MOVIMIENTO,
    " 04  ORIGINAL PAGOS          9    40,073,665          0           0    40,073,665       0                        0           0                    9    40,073,665          0          0  40.073.665   ",
    " 08  ORIGINAL REEMBOLSO     11     6,705,416          0      72.780-    6,632,636       0                        0           0                   11     6,705,416          0     72.780   6.632.636   ",
    " 36  REPRESENT VENTAS        2     1,594,400          0           0     1,594,400       0                        0           0                    2     1,594,400          0          0   1.594.400-",
    " 99  TOTALES                22    48,373,481          0      72.780-   48,300,701       0                        0           0                   22    48,373,481          0     72.780  45.111.901   ",
])
PAGINA_ENVIADO = _pagina("454100", "VISA CLASICA BBVA", [
    " 04  ORIGINAL PAGOS          0                        0           0                   342   655,818,543          0           0  655,818,543     342   655,818,543          0          0 655.818.543-",
    " 08  ORIGINAL REEMBOLSO      0                        0           0                     2       154,369          0          62-     154,307       2       154,369          0         62-    154.307-",
    " 16  DEVOLUCION VENTAS       0                        0           0                     2     1,594,400          0           0    1,594,400       2     1,594,400          0          0   1.594.400 ",
    " 99  TOTALES                 0                        0           0                   346   657,567,312          0          62-  657,567,250     346   657,567,312          0         62- 654.378.450-",
])


def test_grupos_recibido_enviado_consolidado():
    assert _grupos_cai160("0  0  0   342   655,818,543  0  0  655,818,543   342   655,818,543  0  0 655.818.543-") == (0, 655818543, -655818543)
    assert _grupos_cai160("11  6,705,416  0  72.780-  6,632,636  0  0  0  11  6,705,416  0  72.780  6.632.636") == (6632636, 0, 6632636)
    assert _grupos_cai160("0  0  0  0  0  0  0  0  0") == (0, 0, 0)
    # Columnas pegadas en la Carta real: comision "62-" y total "655.972.850-".
    assert _grupos_cai160("0  0  0   344   655,972,912  0  62- 655,972,850   344   655,972,912  0  62-655.972.850-") == (0, 655972850, -655972850)
    assert _grupos_cai160("17  114,681,486  0  0  114,681,486") is None


def test_lee_recibido_enviado_y_consolidado_por_bin_y_codigo():
    r, descartes = _parse(PAGINA_RECIBIDO + PAGINA_ENVIADO)
    datos = {(x["motivo_codigo"], x["concepto"].split(" - BIN ")[1][:6]): (x["valor_incoming"], x["valor_outgoing"], x["valor_total"])
             for x in r.records if not x["es_control"]}
    assert datos == {
        ("CAI160_04", "404280"): (40073665, 0, 40073665),
        ("CAI160_08", "404280"): (6632636, 0, 6632636),
        ("CAI160_36", "404280"): (1594400, 0, -1594400),
        ("CAI160_04", "454100"): (0, 655818543, -655818543),
        ("CAI160_08", "454100"): (0, 154307, -154307),
        ("CAI160_16", "454100"): (0, 1594400, 1594400),
    }
    assert descartes == {"CAI160_SIN_MOVIMIENTO": 1}
    assert not r.errors
    estados = {c["codigo"]: c.get("estado") for c in r.controls}
    assert estados["CUADRE_CAI160_POR_BIN"] == "OK"
    assert estados["CUADRE_CAI160_RECIBIDO_ENVIADO"] == "OK"


def test_descuadre_contra_99_totales_es_error():
    pagina = PAGINA_ENVIADO[:-1] + [PAGINA_ENVIADO[-1].replace("654.378.450-", "654.378.451-")]
    r, _ = _parse(pagina)
    assert [e.codigo for e in r.errors] == ["DESCUADRE_CAI160"]


def test_consolidado_distinto_de_recibido_menos_enviado_es_error():
    pagina = list(PAGINA_ENVIADO)
    pagina[6] = pagina[6].replace("1.594.400 ", "1.594.401 ")
    r, _ = _parse(pagina)
    assert "DESCUADRE_CAI160_RECIBIDO_ENVIADO" in [e.codigo for e in r.errors]


def test_linea_con_grupos_incompletos_es_error():
    r, _ = _parse(_pagina("404280", "PLATINUM BBVA", [" 04  ORIGINAL PAGOS   17   114,681,486   0   0   114,681,486"]))
    assert [e.codigo for e in r.errors] == ["LINEA_CAI160_INVALIDA"]
