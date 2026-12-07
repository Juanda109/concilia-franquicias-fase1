"""leer_cobertura / quitar_incompletos con una conexion simulada (sin BD)."""
from app.repositories.cobertura import SQL_CONTEO, leer_cobertura, quitar_incompletos


class _Cursor:
    def __init__(self, filas):
        self.filas = filas

    def fetchall(self):
        return self.filas

    def fetchone(self):
        return self.filas[0]


class ConexionFalsa:
    """TOTAL_REGISTROS por archivo y COUNT(*) por (sql, archivo)."""

    def __init__(self, declarados, persistidos):
        self.declarados, self.persistidos, self.consultas = declarados, persistidos, []

    def execute(self, sql, params):
        self.consultas.append(sql)
        if "TOTAL_REGISTROS" in sql:
            return _Cursor([(i, self.declarados.get(i)) for i in params[0]])
        return _Cursor([(self.persistidos[params[0]],)])


def test_pmd_vss_iss_completos_y_un_host_incompleto():
    conn = ConexionFalsa({10: 332, 11: 13, 12: 3, 20: 5}, {10: 332, 11: 13, 12: 3, 20: 4})
    archivos = {"PMD": [10], "VSS": [11], "ISS": [12], "HA22": [20]}
    cob = leer_cobertura(conn, archivos)
    assert cob["insumos_incompletos"] == ["HA22"]
    # VSS cuenta su detalle (hijo de CON_VSS_REPORTE), no los reportes padre.
    assert any("CON_VSS_DETALLE" in c for c in conn.consultas)
    assert quitar_incompletos(archivos, cob) == ["HA22"]
    assert archivos == {"PMD": [10], "VSS": [11], "ISS": [12]}


def test_tipo_sin_conteo_se_ignora_y_sin_archivos_es_completa():
    conn = ConexionFalsa({}, {})
    cob = leer_cobertura(conn, {"OTRO": [1]})
    assert cob["completa"] is True and cob["archivos"] == []
    assert leer_cobertura(conn, {})["completa"] is True


def test_reproceso_duplicado_tambien_es_incompleto():
    conn = ConexionFalsa({7: 10}, {7: 20})
    archivos = {"PMD": [7]}
    cob = leer_cobertura(conn, archivos)
    quitar_incompletos(archivos, cob)
    assert cob["completa"] is False and archivos == {}


def test_todos_los_insumos_de_los_tres_cierres_tienen_conteo():
    credibanco = {"CAET", "CANT", "DEPO", "CARTA_COMPENSACION", "HA22", "HA26", "HA32", "PMPD1322", "PMRD8000"}
    assert credibanco | {"PMD", "VSS", "ISS"} == set(SQL_CONTEO)
