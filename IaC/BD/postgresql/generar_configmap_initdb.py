"""Genera 00-configmap-initdb.yaml desde database/ (DDL consolidado, seeds y migraciones).

El initContainer migrar-esquema de co-backend-concilia monta este ConfigMap en
/sql y deja la base al dia en cada despliegue (ver co-backend-concilia/src/app/core/migraciones.py).

Uso, desde la raiz del repositorio:
  python IaC/BD/postgresql/generar_configmap_initdb.py          # regenera el archivo
  python IaC/BD/postgresql/generar_configmap_initdb.py --check  # falla si esta desactualizado
"""

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
DATABASE = RAIZ / "database"
SALIDA = Path(__file__).resolve().parent / "00-configmap-initdb.yaml"
FIJOS = ["00_concilia_fase1_ddl_21_tablas.sql", "22_seed_insumos_esperados.sql", "23_seed_bines_canje.sql"]
PATRON_MIGRACION = re.compile(r"^V(\d+)__[\w.-]+\.sql$")


def archivos() -> list[tuple[str, Path]]:
    migraciones = sorted((int(m.group(1)), f) for f in (DATABASE / "migrations").iterdir()
                         if (m := PATRON_MIGRACION.match(f.name)))
    return [(n, DATABASE / n) for n in FIJOS] + [(f.name, f) for _, f in migraciones]


def bloque(texto: str) -> str:
    lineas = texto.replace("\r\n", "\n").rstrip("\n").split("\n")
    return "\n".join(("    " + l).rstrip() if l.strip() else "" for l in lineas)


def generar() -> str:
    partes = [
        "# GENERADO por IaC/BD/postgresql/generar_configmap_initdb.py desde database/. No editar a mano.",
        "apiVersion: v1",
        "kind: ConfigMap",
        "metadata:",
        "  name: concilia-postgres-initdb",
        "  labels:",
        "    app.kubernetes.io/part-of: database",
        "  annotations:",
        "    concilia.io/source: generado desde database/ con generar_configmap_initdb.py (ver IaC/README.md)",
        "data:",
    ]
    for nombre, ruta in archivos():
        partes.append(f"  {nombre}: |")
        partes.append(bloque(ruta.read_text(encoding="utf-8")))
    return "\n".join(partes) + "\n"


def main() -> int:
    contenido = generar()
    if "--check" in sys.argv:
        actual = SALIDA.read_text(encoding="utf-8") if SALIDA.exists() else ""
        if actual.replace("\r\n", "\n") != contenido:
            print(f"{SALIDA.relative_to(RAIZ)} no coincide con database/. "
                  "Regeneralo con: python IaC/BD/postgresql/generar_configmap_initdb.py", file=sys.stderr)
            return 1
        print("ConfigMap concilia-postgres-initdb sincronizado con database/.")
        return 0
    SALIDA.write_text(contenido, encoding="utf-8", newline="\n")
    print(f"Generado {SALIDA.relative_to(RAIZ)} con {len(archivos())} archivos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
