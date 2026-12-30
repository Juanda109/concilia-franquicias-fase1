"""Conexion de base de datos propia del agente (hallazgo H-01).

Las herramientas del agente no usan el usuario del backend, que puede escribir:
usan un usuario de PostgreSQL que solo tiene SELECT sobre TABLAS_LECTURA, y
ademas default_transaction_read_only. Asi la proteccion la impone la base y no
depende de que el codigo de las herramientas este bien escrito.

- El usuario lo crea PostgreSQL al arrancar (ConfigMap concilia-postgres-start).
- Los permisos los otorga el paso de migracion (app.core.migraciones) en cada
  despliegue, a partir de TABLAS_LECTURA.
- El backend arma la conexion con AGENTE_DB_USER y AGENTE_DB_PASSWORD sobre el
  mismo servidor y base de DATABASE_URL.

Sin esas variables el agente no consulta nada, salvo con APP_ENV=local, donde
usa DATABASE_URL para no exigir el usuario en el docker-compose de desarrollo.
"""
from __future__ import annotations

import logging
import os

from psycopg.conninfo import make_conninfo

log = logging.getLogger(__name__)

# Tablas que leen las herramientas del agente (consultas.py, herramientas.py y
# los repositorios de cierre Credibanco, Redeban y conciliacion VISA). Una
# herramienta que necesite otra tabla falla con permiso denegado hasta que se
# agregue aqui. Quedan fuera a proposito las sesiones (CON_SESION_ACTIVA), el
# consumo del agente y el control de versiones del esquema.
TABLAS_LECTURA = (
    "CON_ARCHIVO_CARGA",
    "CON_CANJE_RESULTADO",
    "CON_CANT_RESULTADO",
    "CON_CARTA_COMP_RESULTADO",
    "CON_DEPOSITO_RESULTADO",
    "CON_ERROR_REGISTRO",
    "CON_HA22_RESULTADO",
    "CON_HA26_RESULTADO",
    "CON_HA32_RESULTADO",
    "CON_INSUMO_ESPERADO",
    "CON_ISS_RESULTADO",
    "CON_JORNADA",
    "CON_PMD_RESULTADO",
    "CON_PMPD1322_CONSISTENCIA",
    "CON_PMPD1322_INCIDENCIA",
    "CON_PMPD1322_OPERACION",
    "CON_PMRD8000_RESULTADO",
    "CON_TRAZABILIDAD",
    "CON_VISA_CAPTURA_MANUAL",
    "CON_VSS_DETALLE",
    "CON_VSS_REPORTE",
)


class SinConexionAgente(RuntimeError):
    """Falta la configuracion del usuario de solo lectura del agente."""


_aviso_local = False


def url_agente() -> str:
    usuario = os.getenv("AGENTE_DB_USER", "").strip()
    clave = os.getenv("AGENTE_DB_PASSWORD", "")
    if usuario and clave:
        return make_conninfo(os.environ["DATABASE_URL"], user=usuario, password=clave)
    if os.getenv("APP_ENV") == "local":
        global _aviso_local
        if not _aviso_local:
            log.warning("Agente sin AGENTE_DB_USER/AGENTE_DB_PASSWORD: con APP_ENV=local usa DATABASE_URL")
            _aviso_local = True
        return os.environ["DATABASE_URL"]
    raise SinConexionAgente("Falta AGENTE_DB_USER o AGENTE_DB_PASSWORD")
