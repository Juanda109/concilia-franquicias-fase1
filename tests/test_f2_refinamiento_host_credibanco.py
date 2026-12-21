"""Pruebas del reporte F2, sin DB, sin Excel, sin datos reales embebidos."""
from decimal import Decimal
import pytest
from app.services.fase2 import reporte_credibanco_productivo as r

FECHA = "2026-11-30"
CUENTA = "299095302"


def grupo(**kw):
    return dict(dict(cuenta=CUENTA, centro="0017", fuente="HA22",
        cantidad=1, debe="100.00", haber="20.00", sinteticos=0,
        archivos=[1], fechas=[FECHA],
        estado="PENDIENTE_HOMOLOGACION_NATURALEZA_Y_FUENTE", certificado=False), **kw)


def informe(grupos):
    return dict(id_jornada=1, fecha_contable=FECHA, certificado=False,
        host_por_cuenta_y_fuente=grupos, insumos=[],
        cruces_host_credibanco_diagnosticos=[
            {"id_regla":"PENDIENTE", "estado":"PENDIENTE_APROBACION_REGLA"},
            {"id_regla":"APROBADA_DIAGNOSTICO", "estado":"COINCIDE_DIAGNOSTICO_NO_CERTIFICADO"}])


def reporte(grupos):
    return r.construir(informe(grupos))


def fila(rep, numero=58):
    return next(f for f in rep["filas"] if f["fila_plantilla"] == numero)


def control(rep, fuente="HA22", cuenta=CUENTA):
    return rep["host_control_por_cuenta"][cuenta][fuente]


def test_fuentes_separadas_y_no_homologadas():
    rep = reporte([grupo(), grupo(fuente="HA32", debe="200", haber="200", archivos=[3])])
    f = fila(rep)
    assert f["ha22_neto"] == "80.00" and f["ha32_neto"] == "0"
    assert f["ha26_neto"] is None
    assert f["total_host_homologado"] is None and f["diferencia_homologada"] is None
    assert f["certificable"] is False and rep["certificado"] is False
    assert control(rep)["debe"] == "100.00" and control(rep)["haber"] == "20.00"
    assert control(rep, "HA26")["estado"] == "SIN_GRUPO_HOST"


@pytest.mark.parametrize("debe,haber,esperado", [("0.00","0.00",Decimal(0)), ("0","20",Decimal(-20)), ("20","0",Decimal(20)), (None,"20",None), ("20",None,None), (None,None,None), ("NaN","1",None), ("1","Infinity",None), ("x","1",None), (True,"1",None), (1.5,"1",None)])
def test_neto_no_imputa_cero(debe, haber, esperado):
    assert r._host_neto(grupo(debe=debe, haber=haber)) == esperado


@pytest.mark.parametrize("orden", [False, True])
def test_centros_multiples_no_se_sobrescriben(orden):
    grupos = [grupo(), grupo(centro="0730", debe="900")]
    if orden: grupos.reverse()
    rep = reporte(grupos)
    assert fila(rep)["ha22_neto"] is None
    c = control(rep)
    assert c["estado"] == "MULTIPLES_CENTROS_NO_HOMOLOGADOS"
    assert c["centros"] == ["0017", "0730"] and c["cantidad_grupos"] == 2
    assert rep["fuentes_host"] == grupos


def test_duplicado_mismo_centro_no_suma():
    rep = reporte([grupo(), grupo()])
    assert fila(rep)["ha22_neto"] is None
    assert control(rep)["estado"] == "GRUPOS_HOST_DUPLICADOS"


@pytest.mark.parametrize("kw,estado", [
    ({"debe":None}, "IMPORTES_HOST_INCOMPLETOS_O_INVALIDOS"),
    ({"haber":None}, "IMPORTES_HOST_INCOMPLETOS_O_INVALIDOS"),
    ({"estado":"DATO_INCOMPLETO"}, "IMPORTES_HOST_INCOMPLETOS_O_INVALIDOS"),
    ({"estado":"BLOQUEADO_SINTETICO", "sinteticos":1}, "HOST_SINTETICO_O_NO_VALIDADO"),
    ({"sinteticos":1}, "HOST_SINTETICO_O_NO_VALIDADO"),
    ({"estado":None}, "ESTADO_HOST_NO_VALIDADO"),
    ({"centro":None}, "CENTRO_HOST_NO_IDENTIFICADO"),
    ({"fechas":["2026-11-29"]}, "FECHA_HOST_NO_VALIDADA"),
    ({"fechas":[FECHA,"2026-11-29"]}, "FECHA_HOST_NO_VALIDADA"),
    ({"archivos":[]}, "ARCHIVO_HOST_NO_VALIDADO"),
    ({"archivos":[1,2]}, "ARCHIVO_HOST_NO_VALIDADO"),
    ({"cantidad":0}, "CANTIDAD_HOST_NO_VALIDADA"),
])
def test_bloqueos_host(kw, estado):
    rep = reporte([grupo(**kw)])
    assert fila(rep)["ha22_neto"] is None
    assert control(rep)["estado"] == estado
    assert control(rep)["certificado"] is False


def test_cero_real_distinto_de_fuente_ausente():
    rep = reporte([grupo(debe="0.00", haber="0.00")])
    assert fila(rep)["ha22_neto"] == "0.00"
    assert fila(rep)["ha32_neto"] is None


def test_depo_comparte_control_host():
    rep = reporte([grupo(cuenta="196095001838", debe=None)])
    f = next(f for f in rep["filas"] if f["cuenta"] == "196095001838")
    assert f["ha22_neto"] is None
    assert control(rep, cuenta="196095001838")["estado"] == "IMPORTES_HOST_INCOMPLETOS_O_INVALIDOS"


def test_cuenta_no_objetivo_no_expande_control():
    g = grupo(cuenta="900000000999")
    rep = reporte([g])
    assert "900000000999" not in rep["host_control_por_cuenta"]
    assert rep["fuentes_host"] == [g]


def test_reglas_no_aprobadas_no_invertidas():
    assert reporte([])["reglas_no_aprobadas"] == ["PENDIENTE"]
