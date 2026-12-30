"""Pruebas sin base de datos del ejecutor de migraciones (app.core.migraciones)."""
from pathlib import Path

import pytest

from app.core import migraciones as m

DATABASE = Path(__file__).resolve().parents[2] / "database"


def test_ddl_consolidado_se_divide_en_sentencias_create():
    ddl = (DATABASE / m.DDL).read_text(encoding="utf-8")
    creates = m.creates_de_tabla(ddl)
    assert len(creates) == 27
    assert all(s.upper().startswith("CREATE TABLE IF NOT EXISTS") for s in creates)
    assert not any("--" in s for s in m.sentencias(ddl))


def test_migraciones_del_repositorio_en_orden_y_sin_repetidas():
    versiones = [v for v, _ in m.migraciones(DATABASE / "migrations")]
    assert versiones == sorted(versiones)
    assert versiones[0] == 54


def test_migraciones_ignora_otros_archivos_y_ordena_numericamente(tmp_path):
    for n in ["V9__a.sql", "V10__b.sql", "README.md", "v11__minuscula.sql", "V12_sin_doble_guion.sql"]:
        (tmp_path / n).write_text("SELECT 1;")
    assert [f.name for _, f in m.migraciones(tmp_path)] == ["V9__a.sql", "V10__b.sql"]


def test_migraciones_rechaza_versiones_repetidas(tmp_path):
    (tmp_path / "V5__a.sql").write_text("SELECT 1;")
    (tmp_path / "V05__b.sql").write_text("SELECT 1;")
    with pytest.raises(ValueError):
        m.migraciones(tmp_path)


def test_seeds_existen_con_los_nombres_esperados():
    for n in (m.DDL, m.SEED_INSUMOS, m.SEED_BINES):
        assert (DATABASE / n).is_file()
