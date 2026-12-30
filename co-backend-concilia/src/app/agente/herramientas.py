"""Herramientas del agente: todas de solo lectura.

Cada llamada se conecta con el usuario de base de datos del agente, que solo
tiene SELECT sobre las tablas de acceso_bd.TABLAS_LECTURA (hallazgo H-01): la
base rechaza cualquier escritura aunque una herramienta tuviera un error de
programacion. Ademas la transaccion es READ ONLY y tiene tiempo maximo, pero
eso solo es una segunda barrera: SET TRANSACTION READ WRITE la revierte.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date
from typing import Literal

import psycopg
from psycopg import Error as ErrorBD
from pydantic import Field, ValidationError

from app.agente import consultas, resumen
from app.agente.acceso_bd import SinConexionAgente, url_agente
from app.agente.consultas import ConsultaInsumo, Entrada, Insumo
from app.agente.enmascarar import limpiar
from app.core.nombres_archivo import fecha_esperada_archivo, formato_esperado
from app.repositories.cierre_credibanco import CierreCredibancoRepository, _cargar_catalogo
from app.repositories.cierre_redeban import CierreRedebanRepository
from app.repositories.conciliacion_visa import ConciliacionVisaRepository

MAX_CARACTERES = 40_000
LIMITE_LISTA = 60


@contextmanager
def conexion_lectura():
    with psycopg.connect(url_agente()) as c:
        c.read_only = True
        c.execute("SET LOCAL statement_timeout = '25s'")
        yield c


class Jornadas(Entrada):
    fecha_desde: date | None = Field(default=None, description="AAAA-MM-DD. Sin fechas: las 30 mas recientes.")
    fecha_hasta: date | None = None


class Fecha(Entrada):
    fecha: date = Field(description="Fecha contable de la jornada, AAAA-MM-DD.")


class Detalle(Entrada):
    fecha: date = Field(description="Fecha contable de la jornada, AAAA-MM-DD.")
    franquicia: Literal["credibanco", "redeban", "visa"]
    seccion: str | None = Field(default=None, description="Ruta de la seccion, ej. 'plantilla_maestra.bloques.0' o "
                                                          "'liquidacion'. Sin seccion devuelve el indice.")
    cuenta: str | None = Field(default=None, description="Deja solo los elementos de esa cuenta contable.")


class Historial(Entrada):
    fecha: date = Field(description="Fecha contable de la jornada, AAAA-MM-DD.")
    insumo: Insumo


def _id_jornada(c, fecha: date) -> int:
    fila = c.execute("SELECT id_jornada FROM con_jornada WHERE fecha_contable = %s", (fecha,)).fetchone()
    if fila is None:
        raise ValueError(f"No existe jornada para {fecha}. Use listar_jornadas para ver las que hay.")
    return fila[0]


def _dicts(cur) -> list[dict]:
    nombres = [d.name for d in cur.description]
    return [dict(zip(nombres, f)) for f in cur.fetchall()]


def listar_jornadas(c, e: Jornadas) -> dict:
    cur = c.execute(
        """SELECT j.fecha_contable,
                  COUNT(*) FILTER (WHERE i.activo) AS insumos_esperados,
                  COUNT(*) FILTER (WHERE a.estado_recepcion = 'Recibido') AS recibidos,
                  COUNT(*) FILTER (WHERE a.estado_procesamiento = 'Procesado') AS procesados,
                  COUNT(*) FILTER (WHERE a.estado_procesamiento = 'Error') AS con_error
           FROM con_jornada j
           JOIN con_archivo_carga a ON a.id_jornada = j.id_jornada
           JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
           WHERE j.fecha_contable >= COALESCE(%s::date, '-infinity'::date)
             AND j.fecha_contable <= COALESCE(%s::date, 'infinity'::date)
           GROUP BY j.fecha_contable
           -- Abrir el calendario crea jornadas vacias: no aportan nada.
           HAVING COUNT(*) FILTER (WHERE a.estado_recepcion <> 'No recibido') > 0
           ORDER BY j.fecha_contable DESC LIMIT 30""", (e.fecha_desde, e.fecha_hasta))
    return {"jornadas": _dicts(cur), "nota": "Solo jornadas con algun archivo; maximo 30, de la mas reciente."}


def estado_insumos(c, e: Fecha) -> dict:
    id_jornada = _id_jornada(c, e.fecha)
    insumos = _dicts(c.execute(
        """SELECT i.fuente, i.tipo_insumo, a.nombre_archivo, a.total_registros, a.estado_recepcion,
                  a.estado_procesamiento, a.motivo_estado, a.fecha_cambio_estado
           FROM con_archivo_carga a JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
           WHERE a.id_jornada = %s AND i.activo ORDER BY i.orden_visual""", (id_jornada,)))
    for i in insumos:
        i["formato_nombre"] = formato_esperado(i["tipo_insumo"])
        i["fecha_que_debe_traer_el_nombre"] = fecha_esperada_archivo(i["tipo_insumo"], e.fecha.isoformat())
    return {"fecha_contable": e.fecha, "insumos": insumos}


def historial_insumo(c, e: Historial) -> dict:
    parametros = (_id_jornada(c, e.fecha), e.insumo)
    # El detalle de la traza guarda nombre de archivo y motivo; nunca se expone quien lo hizo.
    eventos = _dicts(c.execute(
        """SELECT t.fecha_evento, t.etapa, t.evento, t.estado_anterior, t.estado_nuevo, t.detalle
           FROM con_trazabilidad t JOIN con_archivo_carga a ON a.id_archivo = t.id_archivo
           JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
           WHERE a.id_jornada = %s AND i.tipo_insumo = %s ORDER BY t.fecha_evento DESC LIMIT 50""", parametros))
    # VALOR_ORIGEN y DETALLE del error traen la linea cruda del archivo: no se exponen.
    errores = _dicts(c.execute(
        """SELECT r.numero_linea, r.etapa, r.campo, r.codigo_error, r.mensaje, r.fecha_error
           FROM con_error_registro r JOIN con_archivo_carga a ON a.id_archivo = r.id_archivo
           JOIN con_insumo_esperado i ON i.id_insumo = a.id_insumo
           WHERE a.id_jornada = %s AND i.tipo_insumo = %s ORDER BY r.fecha_error DESC LIMIT 50""", parametros))
    return {"fecha_contable": e.fecha, "insumo": e.insumo, "eventos": eventos, "errores": errores}


def resumen_conciliacion(c, e: Fecha) -> dict:
    id_jornada = _id_jornada(c, e.fecha)
    conceptos = {r["id_regla"]: r.get("concepto") for r in _cargar_catalogo().get("reglas_cruce", ())}
    return resumen.resumir(e.fecha.isoformat(), CierreCredibancoRepository(c).ejecutar(id_jornada),
                           CierreRedebanRepository(c).ejecutar(id_jornada),
                           ConciliacionVisaRepository(c).ejecutar(id_jornada), conceptos)


_MOTORES = {"credibanco": CierreCredibancoRepository, "redeban": CierreRedebanRepository,
            "visa": ConciliacionVisaRepository}


def indice(valor: dict) -> dict:
    """Lo simple se muestra; de lo grande solo el tamano, para pedirlo por seccion."""
    salida = {}
    for k, v in valor.items():
        if isinstance(v, list) and v:
            salida[k] = f"[lista de {len(v)}]"
        elif isinstance(v, dict) and len(json.dumps(v, default=str)) > 400:
            salida[k] = f"[secciones: {', '.join(list(v)[:25])}]"
        else:
            salida[k] = v
    return salida


def navegar(valor, ruta: str):
    for parte in ruta.split("."):
        if isinstance(valor, dict) and parte in valor:
            valor = valor[parte]
        elif isinstance(valor, list) and parte.isdigit() and int(parte) < len(valor):
            valor = valor[int(parte)]
        else:
            opciones = (", ".join(valor) if isinstance(valor, dict)
                        else f"0 a {len(valor) - 1}" if isinstance(valor, list) and valor else "ninguna")
            raise ValueError(f"La seccion '{parte}' no existe. Disponibles: {opciones}.")
    return valor


def por_cuenta(valor, cuenta: str, ruta: str = "") -> list[dict]:
    """Elementos (a cualquier profundidad) de esa cuenta, con la seccion donde estan."""
    if isinstance(valor, dict):
        if any(str(valor.get(k) or "").strip() == cuenta for k in ("cuenta", "cuenta_host", "cuenta_host_candidata")):
            return [{"seccion": ruta, **valor}]
        hijos = valor.items()
    elif isinstance(valor, list):
        hijos = enumerate(valor)
    else:
        return []
    return [x for k, hijo in hijos for x in por_cuenta(hijo, cuenta, f"{ruta}.{k}" if ruta else str(k))]


def detalle_conciliacion(c, e: Detalle) -> dict:
    resultado = _MOTORES[e.franquicia](c).ejecutar(_id_jornada(c, e.fecha))
    valor = navegar(resultado, e.seccion) if e.seccion else resultado
    if e.cuenta:
        valor = por_cuenta(valor, e.cuenta.strip())
        if not valor:
            return {"aviso": f"La cuenta {e.cuenta} no aparece en {e.franquicia} para {e.fecha}."}
    elif not e.seccion:
        valor = indice(resultado)
    if isinstance(valor, list) and len(valor) > LIMITE_LISTA:
        return {"seccion": e.seccion, "contenido": valor[:LIMITE_LISTA],
                "aviso": f"Son {len(valor)} elementos; se muestran {LIMITE_LISTA}. Filtre por cuenta."}
    return {"seccion": e.seccion, "contenido": valor}


# nombre -> (modelo de entrada, funcion, texto para el usuario, descripcion para el modelo)
HERRAMIENTAS = {
    "listar_jornadas": (Jornadas, listar_jornadas, "Buscando jornadas", (
        "Lista las jornadas contables que tienen archivos, con cuantos insumos se recibieron, procesaron o "
        "fallaron. Usela cuando no sepa la fecha o la pregunta cubra varios dias.")),
    "estado_insumos": (Fecha, estado_insumos, "Revisando los insumos", (
        "Estado de cada insumo (archivo) de una jornada: recibido o no, procesado o con error, motivo del rechazo, "
        "registros cargados y el nombre de archivo que se espera.")),
    "historial_insumo": (Historial, historial_insumo, "Revisando el historial del archivo", (
        "Historial de un insumo en una jornada: cargas, rechazos, eliminaciones y errores de lectura por linea.")),
    "resumen_conciliacion": (Fecha, resumen_conciliacion, "Calculando la conciliación", (
        "Resultado de conciliacion de una jornada para Credibanco, Redeban y VISA: valor franquicia, valor Host, "
        "diferencia y estado por cuenta, mas controles y pendientes. Es lo mismo que muestra la pantalla "
        "Conciliacion. Primera opcion para preguntas sobre si cuadra o cuales son las diferencias.")),
    "detalle_conciliacion": (Detalle, detalle_conciliacion, "Revisando el detalle de la conciliación", (
        "Detalle del motor de una franquicia: de que se compone el valor de una cuenta (operaciones PMD, filas de "
        "la Plantilla Maestra, fuentes HA22/HA26/HA32, liquidacion VISA). Con 'cuenta' trae esa cuenta; con "
        "'seccion', esa parte; sin ninguna, el indice de secciones.")),
    "consultar_insumo": (ConsultaInsumo, consultas.ejecutar, "Consultando los movimientos", (
        "Consulta los registros cargados de un insumo: filtra, agrupa, suma y cuenta. Los archivos CAET y DEPO "
        "tienen cientos de miles de filas: prefiera agregados. Solo lee archivos Procesados. Columnas por insumo "
        "(las de numero de tarjeta no estan disponibles): "
        + "; ".join(f"{k}: {', '.join(consultas.columnas_disponibles(k)[1:])}" for k in consultas.CONJUNTOS) + ".")),
}


def definiciones() -> list[dict]:
    return [{"name": n, "description": d, "input_schema": modelo.model_json_schema()}
            for n, (modelo, _, _, d) in HERRAMIENTAS.items()]


def ejecutar(nombre: str, entrada: dict) -> tuple[str, bool]:
    """(texto para el modelo, es_error). Los errores de uso vuelven al modelo para que corrija."""
    if nombre not in HERRAMIENTAS:
        return f"La herramienta {nombre} no existe.", True
    modelo, funcion, _, _ = HERRAMIENTAS[nombre]
    try:
        e = modelo.model_validate(entrada)
        with conexion_lectura() as c:
            resultado = funcion(c, e)
    except ValidationError as exc:
        return "Parametros invalidos: " + "; ".join(
            f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in exc.errors()), True
    except ValueError as exc:
        return enmascarar_error(exc), True
    except SinConexionAgente:
        return ("El agente no tiene configurado su usuario de base de datos de solo lectura; "
                "no se pudo consultar."), True
    except ErrorBD as exc:
        # El mensaje del driver puede repetir valores: solo se devuelve el tipo.
        return f"La base de datos rechazo la consulta ({type(exc).__name__}). Revise tipos y filtros.", True
    texto = json.dumps(limpiar(resultado), ensure_ascii=False, default=str, separators=(",", ":"))
    if len(texto) > MAX_CARACTERES:
        return (f"El resultado es demasiado grande ({len(texto)} caracteres). Pida una seccion mas especifica, "
                "filtre por cuenta o use agregados."), True
    return texto, False


def enmascarar_error(exc: ValueError) -> str:
    return limpiar(str(exc))
