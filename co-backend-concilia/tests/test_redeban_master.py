"""Hoja REDEBAN MASTER (Soportes Carga Masiva) para la vista Mastercard - Formato PMD."""
import json
from pathlib import Path

from app.core.cuadre_redeban_estructura import hoja_redeban_master
from test_cuadre_redeban_estructura import COLUMNAS, catalogo, fila_cat, pmd

CATALOGOS = Path(__file__).resolve().parents[1] / "src" / "app" / "catalogos"
ANOTACIONES = {"version": "REDEBAN-MASTER-ANOTACIONES-V1", "fuente": {"hoja": "REDEBAN MASTER"},
               "columnas": ["fila_catalogo", "validacion", "tipo_ajuste", "reporte", "grupo_movimiento", "dispositivo"],
               "filas": [[4, "OK - Cuadre Redeban", None, "RDBPOS", "MOV POS NACIONAL", "POS NACIONAL"]]}


def hoja(cat, pmd_filas, anotaciones=ANOTACIONES):
    return hoja_redeban_master(jornada={"id_jornada": 7, "fecha_contable": "2026-11-12"}, catalogo=cat,
                               pmd_filas=list(pmd_filas), anotaciones=anotaciones)


def test_cada_fila_replica_n_o_p_q_r_y_los_niveles_de_la_hoja():
    cat = catalogo(fila_cat(4, "196095001828", "A", "1.1.1.10.102"), fila_cat(5, "196095001828", "B", "1.1.1.10.102"))
    r = hoja(cat, [pmd("1.1.1.10.102", valor=(100, 20), interc=(10, 3), cant=(4, 9))])
    a, b = r["filas"]
    assert r["estado"] == "HOJA_CALCULADA"
    assert (a["debito"], a["credito"], a["neto"]) == ("100", "-20", "80")
    assert (a["cantidad_debito"], a["cantidad_credito"]) == ("4", "9")
    assert (a["nivel_1"], a["nivel_2"]) == ("1.1", "1.1.1")
    assert (a["centro"], a["cuenta"], a["movimiento"]) == ("17", "196095001828", "NAL")
    assert b["neto"] == "7"


def test_anotaciones_se_unen_por_fila_y_no_cambian_el_calculo():
    cat = catalogo(fila_cat(4, "111", "A", "1.1.1.10.102"), fila_cat(5, "111", "B", "1.1.1.10.102"))
    con = hoja(cat, [pmd("1.1.1.10.102", valor=(100, 20))])
    sin = hoja(cat, [pmd("1.1.1.10.102", valor=(100, 20))], anotaciones={"filas": []})
    assert con["filas"][0]["validacion"] == "OK - Cuadre Redeban"
    assert con["filas"][0]["dispositivo"] == "POS NACIONAL"
    assert con["filas"][1]["validacion"] is None
    assert [f["neto"] for f in con["filas"]] == [f["neto"] for f in sin["filas"]]


def test_totales_suman_p_y_cuentan_movimiento_y_manuales():
    cat = catalogo(fila_cat(4, "111", "A", "1.1.1.10.102"), fila_cat(5, "222", "A", "9.9.9.9.9"),
                   fila_cat(6, "333", "A", "N/A", manual=True))
    r = hoja(cat, [pmd("1.1.1.10.102", valor=(100, 20))])
    t = r["totales"]
    assert (t["debito"], t["credito"], t["neto"]) == ("100", "-20", "80")
    assert (t["filas"], t["con_movimiento"], t["captura_manual"], t["incompletas"]) == (3, 1, 1, 0)
    assert r["filas"][1]["estado"] == "SIN_MOVIMIENTO_PMD"
    manual = r["filas"][2]
    assert manual["estado"] == "CAPTURA_MANUAL" and manual["neto"] is None and manual["nivel_1"] is None


def test_codigo_duplicado_en_pmd_deja_totales_sin_cifra():
    cat = catalogo(fila_cat(4, "111", "A", "1.1.1.10.102"))
    r = hoja(cat, [pmd("1.1.1.10.102", valor=(100, 0)), pmd("1.1.1.10.102", valor=(5, 0))])
    assert r["filas"][0]["estado"] == "NIVEL_DUPLICADO"
    assert r["totales"]["incompletas"] == 1 and r["totales"]["neto"] is None


def test_sin_pmd_marca_insumo_faltante():
    r = hoja(catalogo(fila_cat(4, "111", "A", "1.1.1.10.102")), [])
    assert r["estado"] == "INSUMO_PMD_FALTANTE" and r["filas"] == []


def test_anotaciones_reales_apuntan_a_filas_del_catalogo():
    cat = json.loads((CATALOGOS / "estructura_redeban.json").read_text(encoding="utf-8"))
    anot = json.loads((CATALOGOS / "redeban_master_anotaciones.json").read_text(encoding="utf-8"))
    filas_cat = {f[COLUMNAS.index("fila")] for f in cat["filas"]}
    filas_anot = [a[0] for a in anot["filas"]]
    assert anot["version"] == "REDEBAN-MASTER-ANOTACIONES-V1"
    assert len(filas_anot) == len(set(filas_anot)) and set(filas_anot) <= filas_cat


def test_credito_cero_no_queda_como_cero_negativo():
    r = hoja(catalogo(fila_cat(4, "111", "A", "1.1.1.10.102")), [pmd("1.1.1.10.102", valor=(100, 0))])
    assert r["filas"][0]["credito"] == "0" and r["totales"]["credito"] == "0"
