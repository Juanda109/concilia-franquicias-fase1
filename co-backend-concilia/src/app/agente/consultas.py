"""Consulta parametrizada y de solo lectura sobre las tablas de insumos.

El modelo nunca escribe SQL: elige conjunto, columnas, filtros y agregados de
una lista blanca, y los valores viajan siempre como parametros. Una columna
nueva no queda expuesta hasta agregarla aqui a proposito: las de tarjeta, cuenta
del cliente, autorizacion y linea original quedan fuera (PCI DSS).
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from psycopg import sql
from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_DIAS = 31
MAX_FILAS = 200

_HOST = ("numero_linea", "tx_origen", "empresa", "nucta", "ceorigen", "cedestin", "fecon", "feproc", "numas",
         "numap", "debe", "haber", "clacon", "descon", "tipapun", "observ", "observ2")
_CANJE = ("numero_linea", "tx", "bin_dest", "tipo", "fecha_canje", "ofi", "vl_total", "vl_descue", "vl_interc",
          "plaz", "mot_cob", "iden_red", "cod_error", "mo_to", "ind_cash", "comision_op_exitosas", "cuenta",
          "cuentas_comisiones", "tii_recibida_emisor_visa_op_rever_ventas", "cuenta_880")

# insumo -> (tabla, columnas consultables)
CONJUNTOS: dict[str, tuple[str, tuple[str, ...]]] = {
    "HA22": ("con_ha22_resultado", _HOST),
    "HA26": ("con_ha26_resultado", _HOST),
    "HA32": ("con_ha32_resultado", ("numero_linea", "tx_origen", "empresa", "nucta", "cedestin", "fecont",
                                    "debe", "haber", "saldo_inicial")),
    "CAET": ("con_canje_resultado", _CANJE),
    "CANT": ("con_cant_resultado", _CANJE),
    "DEPO": ("con_deposito_resultado", (
        "numero_linea", "tipo_movimiento", "bin_fuente", "bin_destino", "bin_receptor", "fecha_del_canje",
        "fecha_contabilizacion", "cod_oficina", "fecha_comprobante", "cod_comercio", "valor_compra",
        "valor_propina", "valor_total", "valor_descuento", "valor_intercambio", "valor_intercambio_2",
        "valor_deposito_neto", "valor_ica", "plazo", "motivo_cobro", "tipo_de_red", "cod_de_error",
        "indicador_cash_back", "tasa_de_intercambio", "amex_nacional", "cuenta", "tii")),
    "CARTA_COMPENSACION": ("con_carta_comp_resultado", (
        "numero_linea", "seccion", "motivo_codigo", "es_control", "lado", "concepto", "valor_principal",
        "valor_proceso", "valor_financiacion", "valor_fotocopias", "valor_red", "valor_depositos_electronicos",
        "valor_total", "valor_outgoing", "valor_incoming", "factor_compra", "factor_venta", "fecha_cinta")),
    "PMD": ("con_pmd_resultado", (
        "numero_linea", "producto_servicio", "nivel", "debito_cantidad", "debito_valor",
        "debito_comision_intercambio", "debito_comision_admin", "debito_neto", "credito_cantidad",
        "credito_valor", "credito_comision_intercambio", "credito_comision_admin", "credito_neto", "total")),
    "VSS": ("con_vss_detalle", ("numero_linea", "clearing_currency", "seccion", "concepto", "subtipo", "count",
                                "clearing_amount", "credit_amount", "debit_amount", "total_amount",
                                "naturaleza")),
    "ISS": ("con_iss_resultado", ("numero_linea", "entidad_codigo", "entidad_nombre", "ftsre", "nombre", "moneda",
                                  "monto_neto", "naturaleza", "fecha_valor", "fecha_procesamiento")),
    "PMPD1322": ("con_pmpd1322_operacion", ("numero_linea", "fecha_operacion", "importe", "codigo_mo")),
    "PMPD1322_REDEBAN": ("con_pmpd1322_consistencia", (
        "numero_linea", "programa", "titulo_listado", "fecha_listado", "oficina", "codigo_incidencia", "razon",
        "motivo_razon", "importe_actual", "importe_incoming", "fecha_operacion", "importe", "codigo_mo")),
    "PMRD8000": ("con_pmrd8000_resultado", (
        "numero_linea", "seccion", "detalle", "numero_registros", "valor_operaciones", "valor_propinas",
        "valor_iva", "valor_total", "valor_descuento", "valor_intercambio")),
}
# Columnas que viven en la tabla padre: (tabla, union, columnas).
_DE_PADRE = {
    "VSS": ("con_vss_reporte", "r.id_vss_reporte = t.id_vss_reporte",
            ("report_id", "reporting_for", "funds_xfer_entity", "proc_date", "settlement_currency")),
    "PMPD1322": ("con_pmpd1322_incidencia", "r.id_pmpd1322_incidencia = t.id_incidencia",
                 ("oficina", "codigo_incidencia", "razon")),
}

Insumo = Literal["HA22", "HA26", "HA32", "CAET", "CANT", "DEPO", "CARTA_COMPENSACION", "PMD", "VSS", "ISS",
                 "PMPD1322", "PMPD1322_REDEBAN", "PMRD8000"]
_OPERADORES = {"igual": "=", "distinto": "<>", "mayor": ">", "mayor_igual": ">=", "menor": "<", "menor_igual": "<="}
_FUNCIONES = {"contar": "COUNT", "suma": "SUM", "promedio": "AVG", "minimo": "MIN", "maximo": "MAX"}


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filtro(Entrada):
    columna: str
    operador: Literal["igual", "distinto", "mayor", "mayor_igual", "menor", "menor_igual", "contiene", "en",
                      "es_nulo", "no_nulo"]
    valores: list[str] = Field(default_factory=list, max_length=50,
                               description="Un valor; varios solo con 'en'; vacio con es_nulo/no_nulo.")


class Agregado(Entrada):
    funcion: Literal["contar", "suma", "promedio", "minimo", "maximo"]
    columna: str | None = Field(default=None, description="Obligatoria salvo en 'contar'.")


class ConsultaInsumo(Entrada):
    insumo: Insumo
    fecha_desde: date = Field(description="Fecha contable de la jornada, AAAA-MM-DD.")
    fecha_hasta: date | None = Field(default=None, description="Por defecto, la misma fecha_desde.")
    columnas: list[str] = Field(default_factory=list, max_length=30,
                                description="Columnas a mostrar; con agregados, son las de agrupacion. "
                                            "'fecha_contable' separa por jornada.")
    filtros: list[Filtro] = Field(default_factory=list, max_length=12)
    agregados: list[Agregado] = Field(default_factory=list, max_length=8)
    ordenar_por: str | None = Field(default=None, description="Una columna pedida o un agregado, ej. 'suma_debe'.")
    descendente: bool = True
    limite: int = Field(default=50, ge=1, le=MAX_FILAS)

    @model_validator(mode="after")
    def _validar(self):
        if not self.columnas and not self.agregados:
            raise ValueError("Pida al menos una columna o un agregado.")
        dias = ((self.fecha_hasta or self.fecha_desde) - self.fecha_desde).days
        if dias < 0 or dias >= MAX_DIAS:
            raise ValueError(f"El rango de fechas debe tener entre 1 y {MAX_DIAS} dias.")
        return self


def columnas_disponibles(insumo: str) -> list[str]:
    return ["fecha_contable", *CONJUNTOS[insumo][1], *(_DE_PADRE[insumo][2] if insumo in _DE_PADRE else ())]


def _columna(insumo: str, nombre: str) -> sql.Composable:
    nombre = nombre.strip().lower()
    if nombre == "fecha_contable":
        return sql.SQL("j.fecha_contable")
    if nombre in CONJUNTOS[insumo][1]:
        return sql.SQL("t.{}").format(sql.Identifier(nombre))
    if insumo in _DE_PADRE and nombre in _DE_PADRE[insumo][2]:
        return sql.SQL("r.{}").format(sql.Identifier(nombre))
    raise ValueError(f"La columna '{nombre}' no esta disponible en {insumo}. "
                     f"Disponibles: {', '.join(columnas_disponibles(insumo))}.")


def _condicion(insumo: str, f: Filtro) -> tuple[sql.Composable, list]:
    col = _columna(insumo, f.columna)
    if f.operador == "es_nulo":
        return sql.SQL("{} IS NULL").format(col), []
    if f.operador == "no_nulo":
        return sql.SQL("{} IS NOT NULL").format(col), []
    if not f.valores or (len(f.valores) > 1 and f.operador != "en"):
        raise ValueError(f"El filtro '{f.operador}' sobre '{f.columna}' necesita "
                         f"{'al menos un valor' if f.operador == 'en' else 'un solo valor'}.")
    if f.operador == "contiene":
        return sql.SQL("{}::text ILIKE %s").format(col), [f"%{f.valores[0]}%"]
    if f.operador == "en":
        marcas = sql.SQL(", ").join([sql.Placeholder()] * len(f.valores))
        return sql.SQL("{} IN ({})").format(col, marcas), list(f.valores)
    return sql.SQL("{} {} %s").format(col, sql.SQL(_OPERADORES[f.operador])), [f.valores[0]]


def construir_sql(c: ConsultaInsumo) -> tuple[sql.Composable, list]:
    """SELECT con un renglon extra (limite + 1) para saber si el resultado se corto."""
    salida: dict[str, sql.Composable] = {}
    grupo: list[sql.Composable] = []
    for nombre in c.columnas:
        col = _columna(c.insumo, nombre)
        salida[nombre.strip().lower()] = col
        grupo.append(col)
    for a in c.agregados:
        if a.columna is None:
            if a.funcion != "contar":
                raise ValueError(f"El agregado '{a.funcion}' necesita una columna.")
            salida["contar"] = sql.SQL("COUNT(*)")
        else:
            salida[f"{a.funcion}_{a.columna.strip().lower()}"] = sql.SQL("{}({})").format(
                sql.SQL(_FUNCIONES[a.funcion]), _columna(c.insumo, a.columna))

    desde = sql.SQL("FROM {} t").format(sql.Identifier(CONJUNTOS[c.insumo][0]))
    if c.insumo in _DE_PADRE:
        tabla, union, _ = _DE_PADRE[c.insumo]
        desde += sql.SQL(" JOIN {} r ON {}").format(sql.Identifier(tabla), sql.SQL(union))
    # CON_VSS_DETALLE no tiene ID_ARCHIVO: el del padre sirve para los dos casos.
    desde += sql.SQL(" JOIN con_archivo_carga a ON a.id_archivo = {}.id_archivo"
                     " JOIN con_jornada j ON j.id_jornada = a.id_jornada").format(
        sql.Identifier("r" if c.insumo in _DE_PADRE else "t"))

    # Un archivo en Error o a medio cargar daria totales parciales.
    condiciones = [sql.SQL("a.estado_procesamiento = 'Procesado'"),
                   sql.SQL("j.fecha_contable BETWEEN %s AND %s")]
    parametros: list = [c.fecha_desde, c.fecha_hasta or c.fecha_desde]
    for f in c.filtros:
        cond, valores = _condicion(c.insumo, f)
        condiciones.append(cond)
        parametros += valores

    q = sql.SQL("SELECT {} ").format(sql.SQL(", ").join(
        sql.SQL("{} AS {}").format(col, sql.Identifier(nombre)) for nombre, col in salida.items())) + desde
    q += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condiciones)
    if c.agregados and grupo:
        q += sql.SQL(" GROUP BY ") + sql.SQL(", ").join(grupo)
    if c.ordenar_por:
        clave = c.ordenar_por.strip().lower()
        if clave not in salida:
            raise ValueError(f"Solo se puede ordenar por lo pedido: {', '.join(salida)}.")
        q += sql.SQL(" ORDER BY {} {} NULLS LAST").format(
            sql.Identifier(clave), sql.SQL("DESC" if c.descendente else "ASC"))
    q += sql.SQL(" LIMIT %s")
    parametros.append(c.limite + 1)
    return q, parametros


def ejecutar(conn, c: ConsultaInsumo) -> dict:
    q, parametros = construir_sql(c)
    cur = conn.execute(q, parametros)
    nombres = [d.name for d in cur.description]
    filas = cur.fetchall()
    hasta = c.fecha_hasta or c.fecha_desde
    resultado = {"insumo": c.insumo, "fecha_desde": c.fecha_desde, "fecha_hasta": hasta,
                 "filas": [dict(zip(nombres, f)) for f in filas[:c.limite]]}
    if len(filas) > c.limite:
        resultado["aviso"] = f"Hay mas de {c.limite} filas; solo se muestran {c.limite}. Agregue o filtre."
    # Un SUM o COUNT sin filas devuelve NULL o 0: se aclara para que no parezca un saldo real.
    if not any(v not in (None, 0) for f in filas for v in f):
        procesado = conn.execute(
            """SELECT 1 FROM con_archivo_carga a
               JOIN con_jornada j ON j.id_jornada = a.id_jornada
               JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
               WHERE i.tipo_insumo = %s AND a.estado_procesamiento = 'Procesado'
                 AND j.fecha_contable BETWEEN %s AND %s LIMIT 1""",
            (c.insumo, c.fecha_desde, hasta)).fetchone()
        resultado["aviso"] = (f"{c.insumo} esta procesado, pero ninguna fila cumple los filtros o el total es cero."
                              if procesado else f"{c.insumo} no tiene archivo procesado en esas fechas: no hay "
                                                "dato, no es un cero.")
    return resultado
