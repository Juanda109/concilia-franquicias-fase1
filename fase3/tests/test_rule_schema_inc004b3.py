"""F3-INC004B.3: verificaciones estaticas, sin PostgreSQL."""

from pathlib import Path
import re

SQL = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "001_reglas_autorizacion.sql"
)


def ddl():
    return SQL.read_text(encoding="utf-8-sig")


def test_tolerancia_sin_escala_fija():
    content = ddl()
    assert re.search(
        r"tolerancia\s+NUMERIC\s+NOT\s+NULL",
        content,
        re.IGNORECASE,
    )
    assert not re.search(
        r"tolerancia\s+NUMERIC\s*\(\s*20\s*,\s*2\s*\)",
        content,
        re.IGNORECASE,
    )


def test_tolerancia_no_negativa():
    content = ddl()
    assert "tolerancia >= 0" in content


def test_tolerancia_no_finita_rechazada():
    content = ddl()
    assert "'NaN'::numeric" in content
    assert "'Infinity'::numeric" in content
    assert "'-Infinity'::numeric" in content


def test_trigger_autorizacion_declarado():
    content = ddl()
    assert "CREATE FUNCTION public.recon_validar_autorizacion_f3()" in content
    assert "CREATE TRIGGER trg_recon_validar_autorizacion_f3" in content
    assert "BEFORE INSERT OR UPDATE" in content


def test_decision_aprobatoria_exigida():
    content = ddl()
    assert "v_decision <> 'APROBADA'" in content
    assert "Autorizacion sin decision aprobatoria valida" in content


def test_segregacion_declarada():
    content = ddl()
    assert "v_aprobador = v_creador" in content
    assert "Segregacion de funciones incumplida" in content


def test_autorizacion_operativa_bloqueada():
    content = ddl()
    assert "Autorizacion operativa F3 aun no habilitada" in content


def test_historial_conservado():
    content = ddl()
    for trigger in (
        "trg_recon_version_inmutable",
        "trg_recon_aprobacion_inmutable",
        "trg_recon_auditoria_inmutable",
    ):
        assert trigger in content
