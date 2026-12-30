"""Deja el esquema de PostgreSQL al dia antes de que arranque el backend.

Corre como initContainer del deployment co-backend-concilia, con la misma
imagen, cada vez que se crea un pod (despliegue nuevo, cambio de version o
reinicio). Lee los .sql del ConfigMap concilia-postgres-initdb, que se genera
desde database/ con IaC/BD/postgresql/generar_configmap_initdb.py.

Pasos, todos bajo un candado de PostgreSQL para que dos pods no migren a la vez:
  1. Crea las tablas que falten (los CREATE TABLE del DDL consolidado).
  2. Si el catalogo de insumos o el de BINES esta vacio, carga su seed.
  3. Aplica en orden las migraciones VNN__*.sql que no esten registradas en
     CON_ESQUEMA_VERSION y registra cada una.
  4. Corre el DDL consolidado completo (indices incluidos).
  5. Si AGENTE_DB_USER esta definido, deja al usuario del agente con SELECT
     solo sobre app.agente.acceso_bd.TABLAS_LECTURA (hallazgo H-01). El usuario
     lo crea PostgreSQL al arrancar; si todavia no existe, solo se advierte.

Una base ya poblada sin CON_ESQUEMA_VERSION (creada a mano antes de este
mecanismo) recibe todas las migraciones: deben ser idempotentes.

Uso: python -m app.core.migraciones [carpeta_sql]   (por defecto /sql)
"""

import hashlib
import logging
import os
import re
import sys
import time
from pathlib import Path

import psycopg
from psycopg import sql

from app.agente.acceso_bd import TABLAS_LECTURA

DDL = "00_concilia_fase1_ddl_21_tablas.sql"
SEED_INSUMOS = "22_seed_insumos_esperados.sql"
SEED_BINES = "23_seed_bines_canje.sql"
CANDADO = 7420160001  # clave fija del pg_advisory_lock de las migraciones
PATRON_MIGRACION = re.compile(r"^V(\d+)__[\w.-]+\.sql$")
ESPERA_BASE_S = int(os.getenv("MIGRACION_ESPERA_BASE_S", "180"))

log = logging.getLogger("migraciones")

TABLA_VERSION = """
CREATE TABLE IF NOT EXISTS CON_ESQUEMA_VERSION (
 VERSION INTEGER PRIMARY KEY,
 ARCHIVO VARCHAR(200) NOT NULL,
 SHA256 CHAR(64) NOT NULL,
 MODO VARCHAR(20) NOT NULL,
 FECHA_APLICACION TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""


def sentencias(sql: str) -> list[str]:
    """Divide un script DDL simple (sin funciones ni $$) en sentencias sin comentarios."""
    sin_comentarios = "\n".join(l for l in sql.splitlines() if not l.lstrip().startswith("--"))
    return [s.strip() for s in sin_comentarios.split(";") if s.strip()]


def creates_de_tabla(sql: str) -> list[str]:
    return [s for s in sentencias(sql) if re.match(r"CREATE\s+TABLE\b", s, re.I)]


def migraciones(carpeta: Path) -> list[tuple[int, Path]]:
    encontradas = []
    for f in carpeta.iterdir():
        m = PATRON_MIGRACION.match(f.name)
        if m:
            encontradas.append((int(m.group(1)), f))
    encontradas.sort()
    versiones = [v for v, _ in encontradas]
    if len(versiones) != len(set(versiones)):
        raise ValueError(f"Versiones de migracion repetidas: {versiones}")
    return encontradas


def sha256(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()


def conectar(url: str) -> psycopg.Connection:
    limite = time.monotonic() + ESPERA_BASE_S
    while True:
        try:
            return psycopg.connect(url, autocommit=True, connect_timeout=5)
        except psycopg.OperationalError as e:
            if time.monotonic() > limite:
                raise
            log.info("Base de datos no disponible todavia (%s); reintento en 3 s", type(e).__name__)
            time.sleep(3)


def ejecutar(conn: psycopg.Connection, sql: str) -> None:
    # Sin parametros psycopg usa el protocolo simple: un script de varias
    # sentencias corre como una sola transaccion implicita (todo o nada), y los
    # scripts con BEGIN/COMMIT propios (V58) tambien funcionan.
    conn.execute(sql)


def existe_tabla(conn: psycopg.Connection, tabla: str) -> bool:
    return conn.execute("SELECT to_regclass(%s) IS NOT NULL", (tabla,)).fetchone()[0]


def permisos_agente(conn: psycopg.Connection, rol: str) -> str:
    """Quita al rol todo permiso sobre tablas y secuencias del esquema public y
    le da SELECT solo sobre TABLAS_LECTURA. Idempotente: corre en cada despliegue,
    asi una tabla quitada de la lista pierde el permiso."""
    if rol == conn.info.user:
        raise ValueError("AGENTE_DB_USER no puede ser el mismo usuario del backend")
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (rol,)).fetchone():
        return f"El usuario del agente {rol!r} no existe todavia; no se otorgan permisos"
    r = sql.Identifier(rol)
    with conn.transaction():
        conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(r))
        conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(r))
        conn.execute(sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(r))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r))
        tablas = [t for t in TABLAS_LECTURA if existe_tabla(conn, t.lower())]
        if tablas:
            conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(
                sql.SQL(", ").join(sql.Identifier(t.lower()) for t in tablas), r))
    faltan = sorted(set(TABLAS_LECTURA) - set(tablas))
    return f"Usuario del agente: SELECT sobre {len(tablas)} tablas" + (f"; no existen: {faltan}" if faltan else "")


def migrar(conn: psycopg.Connection, carpeta: Path) -> dict:
    ddl = (carpeta / DDL).read_text(encoding="utf-8")
    resumen = {"aplicadas": [], "base": [], "seeds": [], "advertencias": []}
    conn.execute("SELECT pg_advisory_lock(%s)", (CANDADO,))
    try:
        base_nueva = not existe_tabla(conn, "con_jornada")
        ejecutar(conn, TABLA_VERSION)
        for s in creates_de_tabla(ddl):
            ejecutar(conn, s)

        if conn.execute("SELECT count(*) FROM CON_INSUMO_ESPERADO").fetchone()[0] == 0:
            ejecutar(conn, (carpeta / SEED_INSUMOS).read_text(encoding="utf-8"))
            resumen["seeds"].append(SEED_INSUMOS)
        if conn.execute("SELECT count(*) FROM CON_PARAMETRO_BIN_RED WHERE TIPO_CATALOGO='BINES_CANJE'").fetchone()[0] == 0:
            ejecutar(conn, (carpeta / SEED_BINES).read_text(encoding="utf-8"))
            resumen["seeds"].append(SEED_BINES)

        registradas = dict(conn.execute("SELECT VERSION, SHA256 FROM CON_ESQUEMA_VERSION").fetchall())
        for version, f in migraciones(carpeta):
            huella = sha256(f)
            if version in registradas:
                if registradas[version].strip() != huella:
                    resumen["advertencias"].append(f"{f.name} cambio despues de aplicada; no se vuelve a correr")
                continue
            if base_nueva:
                # El DDL consolidado y los seeds ya traen el efecto de esta migracion.
                modo = "BASE"
            else:
                log.info("Aplicando %s", f.name)
                ejecutar(conn, f.read_text(encoding="utf-8"))
                modo = "APLICADA"
            conn.execute("INSERT INTO CON_ESQUEMA_VERSION (VERSION, ARCHIVO, SHA256, MODO) VALUES (%s, %s, %s, %s)",
                         (version, f.name, huella, modo))
            resumen["base" if base_nueva else "aplicadas"].append(f.name)

        ejecutar(conn, ddl)

        rol = os.getenv("AGENTE_DB_USER", "").strip()
        if rol:
            resumen["agente"] = permisos_agente(conn, rol)
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    return resumen


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    carpeta = Path(sys.argv[1] if len(sys.argv) > 1 else "/sql")
    try:
        with conectar(os.environ["DATABASE_URL"]) as conn:
            r = migrar(conn, carpeta)
    except Exception as e:  # el initContainer debe fallar y dejar el motivo en el log
        log.error("Migracion fallida: %s: %s", type(e).__name__, e)
        return 1
    for a in r["advertencias"]:
        log.warning(a)
    if "agente" in r:
        (log.warning if "no existe" in r["agente"] else log.info)(r["agente"])
    log.info("Esquema al dia. Seeds: %s. Migraciones aplicadas: %s. Registradas como base: %s.",
             r["seeds"] or "ninguno", r["aplicadas"] or "ninguna", len(r["base"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
