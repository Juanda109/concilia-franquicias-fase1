"""Pruebas ESTATICAS del DDL propuesto. No conectan a PostgreSQL."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql" / "001_reglas_autorizacion.sql"
DOCS = ROOT / "docs"
TABLES = (
    "recon_regla", "recon_regla_version", "recon_regla_aprobacion",
    "recon_regla_autorizacion", "recon_regla_auditoria",
)


def text():
    return SQL.read_text(encoding="utf-8-sig")


def test_archivos_presentes():
    assert SQL.is_file()
    for name in ("erd_reglas.md", "diccionario_reglas.md", "trazabilidad_reglas.md"):
        assert (DOCS / name).is_file()


def test_cinco_tablas_declaradas():
    ddl = text().lower()
    found = re.findall(r"create\s+table\s+public\.(recon_\w+)\s*\(", ddl)
    assert sorted(found) == sorted(TABLES)


def test_integridad_versiones():
    ddl = text().lower()
    assert "uq_recon_regla_version unique(id_regla, numero_version)" in ddl
    assert "factor_signo in (-1,1)" in ddl
    assert "tolerancia >= 0" in ddl
    assert "ck_recon_vigencia" in ddl


def test_aprobacion_y_autorizacion_relacionadas():
    ddl = text().lower()
    assert "foreign key (id_aprobacion,id_version)" in ddl
    assert "references public.recon_regla_aprobacion(id_aprobacion,id_version)" in ddl
    assert "uq_recon_autorizacion_activa_version" in ddl
    assert "where estado='activa'" in ddl


def test_proteccion_historial_declarada():
    ddl = text().lower()
    for name in ("trg_recon_version_inmutable", "trg_recon_aprobacion_inmutable", "trg_recon_auditoria_inmutable"):
        assert name in ddl
    assert "before update or delete" in ddl


def test_erd_y_diccionario_contienen_entidades():
    erd = (DOCS / "erd_reglas.md").read_text(encoding="utf-8").upper()
    dictionary = (DOCS / "diccionario_reglas.md").read_text(encoding="utf-8").lower()
    for table in TABLES:
        assert table.upper() in erd
        assert table in dictionary


def test_trazabilidad_controles():
    matrix = (DOCS / "trazabilidad_reglas.md").read_text(encoding="utf-8")
    for n in range(1, 11):
        assert f"RC-F3-{n:03d}" in matrix


def test_no_ejecucion_automatica():
    # El paquete no incluye runners ni comandos psql; la prueba no ejecuta SQL.
    assert "NO EJECUTAR" in text()
