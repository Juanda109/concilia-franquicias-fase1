"""Usuario de base de datos de solo lectura del Agente IA (hallazgo H-01).

Las pruebas marcadas 'bd' necesitan PRUEBA_BD_SUPER_URL: un PostgreSQL temporal
y desechable con un usuario que pueda crear roles. Crean ahi el usuario del
backend y el del agente tal como quedan en OKD y comprueban que la base, no el
codigo, rechaza toda escritura del agente.
"""
import os
import secrets
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.agente import acceso_bd, herramientas
from app.core import migraciones

SUPER = os.environ.get("PRUEBA_BD_SUPER_URL")
bd = pytest.mark.skipif(not SUPER, reason="sin PRUEBA_BD_SUPER_URL")
SQL = Path(__file__).resolve().parents[2] / "database"


# ---------- Configuracion de la conexion ----------
def test_url_agente_usa_su_usuario_sobre_el_servidor_del_backend(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://backend:clave1@postgresql:5432/concilia")
    monkeypatch.setenv("AGENTE_DB_USER", "concilia_agente")
    monkeypatch.setenv("AGENTE_DB_PASSWORD", "clave2")
    monkeypatch.setenv("APP_ENV", "okd")
    d = conninfo_to_dict(acceso_bd.url_agente())
    assert (d["user"], d["password"], d["host"], d["port"], d["dbname"]) == \
           ("concilia_agente", "clave2", "postgresql", "5432", "concilia")


@pytest.mark.parametrize("faltante", ["AGENTE_DB_USER", "AGENTE_DB_PASSWORD"])
def test_fuera_de_local_sin_usuario_del_agente_no_se_usa_el_del_backend(monkeypatch, faltante):
    monkeypatch.setenv("DATABASE_URL", "postgresql://backend:clave1@postgresql:5432/concilia")
    monkeypatch.setenv("AGENTE_DB_USER", "concilia_agente")
    monkeypatch.setenv("AGENTE_DB_PASSWORD", "clave2")
    monkeypatch.delenv(faltante)
    monkeypatch.setenv("APP_ENV", "okd")
    with pytest.raises(acceso_bd.SinConexionAgente):
        acceso_bd.url_agente()


def test_en_local_sin_usuario_del_agente_usa_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://concilia:concilia@postgres:5432/concilia")
    monkeypatch.delenv("AGENTE_DB_USER", raising=False)
    monkeypatch.delenv("AGENTE_DB_PASSWORD", raising=False)
    monkeypatch.setenv("APP_ENV", "local")
    assert acceso_bd.url_agente() == "postgresql://concilia:concilia@postgres:5432/concilia"


def test_herramienta_sin_usuario_del_agente_responde_error_sin_consultar(monkeypatch):
    monkeypatch.setenv("APP_ENV", "okd")
    monkeypatch.delenv("AGENTE_DB_USER", raising=False)
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: pytest.fail("no debe conectarse"))
    texto, es_error = herramientas.ejecutar("listar_jornadas", {})
    assert es_error and "solo lectura" in texto


def test_lista_de_tablas_excluye_sesiones_consumo_y_version_del_esquema():
    assert len(set(acceso_bd.TABLAS_LECTURA)) == len(acceso_bd.TABLAS_LECTURA)
    assert not {"CON_SESION_ACTIVA", "CON_AGENTE_CONSUMO", "CON_ESQUEMA_VERSION"} & set(acceso_bd.TABLAS_LECTURA)


def test_tablas_de_la_lista_existen_en_el_ddl_consolidado():
    ddl = (SQL / migraciones.DDL).read_text(encoding="utf-8").upper()
    faltan = [t for t in acceso_bd.TABLAS_LECTURA if f"CREATE TABLE IF NOT EXISTS {t} (" not in ddl]
    assert faltan == []


# ---------- Contra PostgreSQL real ----------
@pytest.fixture(scope="module")
def entorno():
    """Base nueva con el usuario del backend (dueno de las tablas, como en OKD) y
    el del agente; el esquema y los permisos los deja el paso de migracion."""
    base = f"prueba_agente_{secrets.token_hex(4)}"
    backend, agente = f"backend_{secrets.token_hex(3)}", f"agente_{secrets.token_hex(3)}"
    clave_b, clave_a = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
    with psycopg.connect(SUPER, autocommit=True) as c:
        c.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(backend), sql.Literal(clave_b)))
        c.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(base), sql.Identifier(backend)))
        c.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(sql.Identifier(agente),
                                                                             sql.Literal(clave_a)))
        c.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(agente)))
    url_backend = make_conninfo(SUPER, user=backend, password=clave_b, dbname=base)
    with psycopg.connect(url_backend, autocommit=True) as c:
        c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        resumen = migraciones.migrar(c, SQL)
        assert "agente" not in resumen  # sin AGENTE_DB_USER no toca permisos
        aviso = migraciones.permisos_agente(c, agente)
        c.execute("INSERT INTO con_jornada (fecha_contable, estado) VALUES ('2026-12-01', 'Abierta')")
    yield {"backend": url_backend, "agente": make_conninfo(SUPER, user=agente, password=clave_a, dbname=base),
           "aviso": aviso, "rol": agente, "base": base}
    with psycopg.connect(SUPER, autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(base)))
        c.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(agente)))
        c.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(backend)))


def jornadas(e) -> int:
    with psycopg.connect(e["backend"]) as c:
        return c.execute("SELECT count(*) FROM con_jornada").fetchone()[0]


@bd
def test_migracion_da_select_solo_sobre_la_lista(entorno):
    assert entorno["aviso"] == f"Usuario del agente: SELECT sobre {len(acceso_bd.TABLAS_LECTURA)} tablas"
    with psycopg.connect(entorno["backend"]) as c:
        filas = c.execute("""SELECT upper(table_name), string_agg(privilege_type, ',' ORDER BY privilege_type)
                               FROM information_schema.role_table_grants WHERE grantee = %s
                              GROUP BY table_name""", (entorno["rol"],)).fetchall()
    assert dict(filas) == {t: "SELECT" for t in acceso_bd.TABLAS_LECTURA}


@bd
@pytest.mark.parametrize("sentencia", [
    "INSERT INTO con_jornada (fecha_contable, estado) VALUES ('2026-12-31', 'Abierta')",
    "UPDATE con_jornada SET fecha_contable = '2020-01-01'",
    "DELETE FROM con_jornada",
    "TRUNCATE con_jornada",
    "DROP TABLE con_jornada",
    "CREATE TABLE intruso (x int)",
    "SELECT setval(pg_get_serial_sequence('con_jornada', 'id_jornada'), 999)",
])
def test_D01_agente_no_escribe_aunque_revierta_el_solo_lectura(entorno, monkeypatch, sentencia):
    """El caso de H-01: SET TRANSACTION READ WRITE ya no abre la puerta."""
    monkeypatch.setattr(herramientas, "url_agente", lambda: entorno["agente"])
    antes = jornadas(entorno)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with psycopg.connect(entorno["agente"]) as c:
            c.execute("SET TRANSACTION READ WRITE")
            c.execute(sentencia)
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        with herramientas.conexion_lectura() as c:
            c.execute(sentencia)
    assert jornadas(entorno) == antes


@bd
def test_agente_no_lee_sesiones_ni_consumo(entorno):
    for tabla in ("con_sesion_activa", "con_agente_consumo", "con_esquema_version"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with psycopg.connect(entorno["agente"]) as c:
                c.execute(sql.SQL("SELECT * FROM {}").format(sql.Identifier(tabla)))


@bd
@pytest.mark.parametrize("nombre,entrada", [
    ("listar_jornadas", {}),
    ("estado_insumos", {"fecha": "2026-12-01"}),
    ("historial_insumo", {"fecha": "2026-12-01", "insumo": "HA22"}),
    ("resumen_conciliacion", {"fecha": "2026-12-01"}),
    ("detalle_conciliacion", {"fecha": "2026-12-01", "franquicia": "credibanco"}),
    ("detalle_conciliacion", {"fecha": "2026-12-01", "franquicia": "redeban"}),
    ("detalle_conciliacion", {"fecha": "2026-12-01", "franquicia": "visa"}),
    ("consultar_insumo", {"insumo": "HA22", "fecha_desde": "2026-12-01", "columnas": ["nucta"]}),
])
def test_cada_herramienta_funciona_con_el_usuario_del_agente(entorno, monkeypatch, nombre, entrada):
    monkeypatch.setattr(herramientas, "url_agente", lambda: entorno["agente"])
    texto, es_error = herramientas.ejecutar(nombre, entrada)
    assert not texto.startswith("Parametros invalidos"), texto
    assert "InsufficientPrivilege" not in texto, texto


@bd
def test_permisos_se_recalculan_y_no_se_otorgan_al_usuario_del_backend(entorno):
    with psycopg.connect(entorno["backend"], autocommit=True) as c:
        c.execute(sql.SQL("GRANT SELECT ON con_esquema_version TO {}").format(sql.Identifier(entorno["rol"])))
        migraciones.permisos_agente(c, entorno["rol"])
        assert not c.execute("SELECT has_table_privilege(%s, 'con_esquema_version', 'SELECT')",
                             (entorno["rol"],)).fetchone()[0]
        with pytest.raises(ValueError):
            migraciones.permisos_agente(c, c.info.user)
        assert "no existe" in migraciones.permisos_agente(c, "rol_que_no_existe")
