"""Cobertura de carga: filas persistidas vs TOTAL_REGISTROS que declaro el parseo.

Compartido por los cierres Credibanco, Redeban y VISA. Cada insumo guarda una
fila de detalle por registro del parser (verificado contra la base local), asi
que COUNT(*) del detalle debe ser igual a CON_ARCHIVO_CARGA.TOTAL_REGISTROS.
Un archivo que no cuadra (carga a medias o reproceso duplicado) no se usa:
un total parcial se veria igual que uno completo.
"""
from __future__ import annotations

from app.core.rechazos_batch import controlar_cobertura

# Constantes del modulo, nunca entrada del usuario. VSS cuenta su detalle (hijo
# de CON_VSS_REPORTE): el parseo declara las filas de detalle.
SQL_CONTEO = {
    "CAET": "SELECT COUNT(*) FROM CON_CANJE_RESULTADO WHERE id_archivo=%s",
    "CANT": "SELECT COUNT(*) FROM CON_CANT_RESULTADO WHERE id_archivo=%s",
    "DEPO": "SELECT COUNT(*) FROM CON_DEPOSITO_RESULTADO WHERE id_archivo=%s",
    "CARTA_COMPENSACION": "SELECT COUNT(*) FROM CON_CARTA_COMP_RESULTADO WHERE id_archivo=%s",
    "HA22": "SELECT COUNT(*) FROM CON_HA22_RESULTADO WHERE id_archivo=%s",
    "HA26": "SELECT COUNT(*) FROM CON_HA26_RESULTADO WHERE id_archivo=%s",
    "HA32": "SELECT COUNT(*) FROM CON_HA32_RESULTADO WHERE id_archivo=%s",
    "PMPD1322": "SELECT COUNT(*) FROM CON_PMPD1322_OPERACION WHERE id_archivo=%s",
    "PMRD8000": "SELECT COUNT(*) FROM CON_PMRD8000_RESULTADO WHERE id_archivo=%s",
    "PMD": "SELECT COUNT(*) FROM CON_PMD_RESULTADO WHERE id_archivo=%s",
    "VSS": """SELECT COUNT(*) FROM CON_VSS_DETALLE d
              JOIN CON_VSS_REPORTE r ON r.id_vss_reporte = d.id_vss_reporte WHERE r.id_archivo=%s""",
    "ISS": "SELECT COUNT(*) FROM CON_ISS_RESULTADO WHERE id_archivo=%s",
}


def leer_cobertura(conn, archivos: dict[str, list[int]]) -> dict:
    """archivos: {tipo_insumo: [id_archivo, ...]} de cargas en estado Procesado."""
    ids = [i for tipo, lista in archivos.items() if tipo in SQL_CONTEO for i in lista]
    declarados = {}
    if ids:
        declarados = dict(conn.execute(
            "SELECT ID_ARCHIVO, TOTAL_REGISTROS FROM CON_ARCHIVO_CARGA WHERE ID_ARCHIVO = ANY(%s)", (ids,)
        ).fetchall())
    cargas = []
    for tipo, lista in sorted(archivos.items()):
        if tipo not in SQL_CONTEO:
            continue
        for id_archivo in lista:
            persistidos = conn.execute(SQL_CONTEO[tipo], (id_archivo,)).fetchone()[0]
            cargas.append({"insumo": tipo, "id_archivo": id_archivo,
                           "declarados": declarados.get(id_archivo), "persistidos": persistidos})
    return controlar_cobertura(cargas)


def quitar_incompletos(archivos: dict[str, list[int]], cobertura: dict) -> list[str]:
    """Saca de `archivos` los ids con carga incompleta; devuelve los insumos afectados."""
    malos = {a["id_archivo"] for a in cobertura["archivos"] if not a["completa"]}
    for tipo in list(archivos):
        archivos[tipo] = [i for i in archivos[tipo] if i not in malos]
        if not archivos[tipo]:
            del archivos[tipo]
    return cobertura["insumos_incompletos"]
