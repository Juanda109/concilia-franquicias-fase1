"""INC63: reconstruccion diagnostica de VALIDADOR; no certifica Redeban-Host."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

ZERO = Decimal(0)
COLUMNAS = ("D", "E", "F")
RANGO_FUENTE = "E3:U3245"
RANGO_PIVOTE = "C3:F17"
_NO_INFORMADO = object()
_ETIQUETAS_VACIO = {"(vac\u00edo)", "(en blanco)", "(blank)"}
_NS_XLSX = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class ErrorINC63(ValueError):
    """Evidencia insuficiente o estructura incompatible."""


def texto(valor: Any) -> str | None:
    if valor is None:
        return None
    resultado = str(valor).strip()
    return resultado or None


def importe(valor: Any, contexto: str) -> Decimal:
    # Las celdas vacias aportan cero a una suma. No convertir texto numerico
    # ni errores a cero: la equivalencia con Excel no estaria demostrada.
    if valor is None or valor == "":
        return ZERO
    if isinstance(valor, bool) or not isinstance(valor, (int, float, Decimal)):
        raise ErrorINC63(f"Importe no numerico en {contexto}: {valor!r}")
    try:
        resultado = Decimal(str(valor))
    except InvalidOperation as exc:
        raise ErrorINC63(f"Importe invalido en {contexto}") from exc
    if not resultado.is_finite():
        raise ErrorINC63(f"Importe no finito en {contexto}")
    return resultado


@dataclass(frozen=True)
class Registro:
    tipo: str | None
    codigo: str | None
    nivel: str | None
    importes: tuple[Decimal, Decimal, Decimal]
    fila: int | None = None
    cuenta: str | None = None
    nombre: str | None = None
    nivel_original: Any = _NO_INFORMADO

    @property
    def nivel_leido(self):
        # Compatibilidad con llamadas que solo entregan el nivel normalizado.
        return self.nivel if self.nivel_original is _NO_INFORMADO else self.nivel_original

    @property
    def clave(self):
        return (self.tipo, self.codigo)


def _sumar(registros):
    acumulados = defaultdict(lambda: [ZERO, ZERO, ZERO])
    for registro in registros:
        for i, valor in enumerate(registro.importes):
            acumulados[registro.nivel][i] += valor
    return dict(acumulados)


def _mapa(valores):
    return dict(zip(COLUMNAS, valores))


def auditar_registros(estructura, cache):
    """Agrupa cada fuente por su propio nivel y audita posiciones, no identidades."""
    estructura, cache = list(estructura), list(cache)
    if len(estructura) != len(cache):
        raise ErrorINC63("Longitudes distintas: no se puede reproducir auditoria posicional")
    if not estructura:
        raise ErrorINC63("No hay registros para auditar")
    tot_e, tot_c = _sumar(estructura), _sumar(cache)
    claves_e = Counter(r.clave for r in estructura)
    claves_c = Counter(r.clave for r in cache)
    agrupaciones = []
    for nivel in sorted(tot_e.keys() | tot_c.keys(), key=lambda n: (n is None, n or "")):
        e = tot_e.get(nivel, [ZERO] * 3)
        c = tot_c.get(nivel, [ZERO] * 3)
        d = [a - b for a, b in zip(c, e)]
        agrupaciones.append({
            "nivel": nivel,
            "presente_estructura": nivel in tot_e,
            "presente_cache": nivel in tot_c,
            "estructura_actual": _mapa(e),
            "validador_cache": _mapa(c),
            "diferencia_cache_estructura": _mapa(d),
            "neto_estructura_actual": e[2],
            "neto_validador_cache": c[2],
            "diferencia_neto_cache_estructura": d[2],
        })
    cambios, monetarias, claves_distintas, representaciones = [], [], [], []
    diferencias_criterio_anterior = 0
    for posicion, (e, c) in enumerate(zip(estructura, cache), 1):
        misma_clave = e.clave == c.clave and all(e.clave)
        unica = bool(misma_clave and claves_e[e.clave] == claves_c[c.clave] == 1)
        traza = {
            "posicion_cache": posicion, "fila_excel": e.fila,
            "tipo_operacion": e.tipo, "codigo_operacion": e.codigo,
            "tipo_operacion_cache": c.tipo, "codigo_operacion_cache": c.codigo,
            "cuenta_contable": e.cuenta, "nombre_operacion": e.nombre,
            "nivel_cache": c.nivel, "nivel_estructura": e.nivel,
            "nivel_cache_original": c.nivel_leido,
            "nivel_estructura_original": e.nivel_leido,
            "tipo_nivel_cache_original": type(c.nivel_leido).__name__,
            "tipo_nivel_estructura_original": type(e.nivel_leido).__name__,
            "coincidencia_clave_tipo_codigo": bool(misma_clave),
            "clave_tipo_codigo_unica_en_ambas": unica,
        }
        if not misma_clave:
            claves_distintas.append(traza)
        # Reproducir el criterio historico sin confundirlo con una reclasificacion.
        anterior = str(e.nivel_leido).strip() != str(c.nivel_leido).strip()
        diferencias_criterio_anterior += int(anterior)
        if e.nivel != c.nivel:
            cambios.append(traza)
        elif anterior:
            representaciones.append({**traza, "motivo": "MISMO_NIVEL_NORMALIZADO"})
        columnas = [col for col, a, b in zip(COLUMNAS, e.importes, c.importes) if a != b]
        if columnas:
            monetarias.append({**traza, "columnas_diferentes": columnas,
                "estructura_actual": _mapa(e.importes), "validador_cache": _mapa(c.importes),
                "diferencia_cache_estructura": _mapa([a-b for a,b in zip(c.importes,e.importes)])})
    return {
        "incremento": "INC63", "version_motor": "INC63-FIX02", "certificado": False, "modo": "DIAGNOSTICO",
        "criterio_comparacion_filas": "POSICIONAL; tipo/codigo son controles, no una clave de negocio certificada",
        "registros": len(estructura),
        "filas_monetarias_diferentes": len(monetarias),
        "celdas_monetarias_diferentes": sum(len(x["columnas_diferentes"]) for x in monetarias),
        "filas_nivel_diferente": len(cambios),
        "filas_nivel_diferente_criterio_anterior": diferencias_criterio_anterior,
        "filas_diferencia_representacion_nivel": len(representaciones),
        "diferencias_nivel_representacion": representaciones,
        "criterio_representacion_nivel": "str(valor_leido).strip() distinto y nivel normalizado igual",
        "filas_clave_tipo_codigo_no_coincidente": len(claves_distintas),
        "agrupaciones": agrupaciones,
        "celdas_agrupadas_diferentes_sin_total": sum(
            valor != ZERO for g in agrupaciones for valor in g["diferencia_cache_estructura"].values()),
        "cambios_nivel_posicionales": cambios,
        "diferencias_monetarias_posicionales": monetarias,
        "claves_no_coincidentes": claves_distintas,
    }


def _decodificar(campo, elemento):
    if type(elemento).__name__ == "Index":
        indice = elemento.v
        items = getattr(campo.sharedItems, "_fields", None)
        if items is None or not isinstance(indice, int) or not 0 <= indice < len(items):
            raise ErrorINC63(f"Indice de cache invalido: {indice!r}")
        elemento = items[indice]
    tipo = type(elemento).__name__
    if tipo == "Error":
        raise ErrorINC63(f"Error Excel en cache: {elemento.v!r}")
    if tipo == "Missing":
        return None
    if tipo not in ("Number", "Text", "Boolean", "DateTimeField"):
        raise ErrorINC63(f"Tipo de cache no soportado: {tipo}")
    return elemento.v


def _fuente(pivote):
    return getattr(getattr(getattr(pivote, "cache", None), "cacheSource", None), "worksheetSource", None)


def _pivote(libro, rango_fuente, rango_pivote):
    candidatos = []
    for p in libro["VALIDADOR"]._pivots:
        fuente = _fuente(p)
        if (fuente is not None and fuente.sheet == "ESTRUCTURA"
                and fuente.ref == rango_fuente and p.location.ref == rango_pivote):
            candidatos.append(p)
    if len(candidatos) != 1:
        raise ErrorINC63(f"Se esperaba un pivote principal; encontrados: {len(candidatos)}")
    return candidatos[0]


def _medidas(pivote, hoja, rango_pivote, ancho_fuente):
    # No adivinar las columnas monetarias de ESTRUCTURA: usar fld de la tabla dinamica.
    if [x.x for x in pivote.rowFields] != [2] or pivote.dataOnRows:
        raise ErrorINC63("El pivote no tiene nivel como unico campo de filas")
    if pivote.pageFields or pivote.filters:
        raise ErrorINC63("Pivote con filtros explicitos: se requiere revisar su semantica")
    if [x.x for x in pivote.colFields] not in ([], [-2]):
        raise ErrorINC63("El pivote tiene campos de columnas no soportados")
    campos = list(pivote.dataFields)
    c0, r0, c1, _ = range_boundaries(rango_pivote)
    if len(campos) != 3 or c0 != 3 or c1 != 6 or pivote.location.firstDataCol != 1:
        raise ErrorINC63("El pivote no tiene las tres medidas esperadas D/E/F")
    if pivote.location.firstDataRow != 1:
        raise ErrorINC63("Disposicion de encabezados del pivote no soportada")
    medidas = []
    for i, campo in enumerate(campos):
        if campo.subtotal != "sum" or campo.showDataAs != "normal":
            raise ErrorINC63("Solo se admiten sumas normales en INC63")
        if not isinstance(campo.fld, int) or not 0 <= campo.fld < ancho_fuente or campo.fld in (0, 1, 2):
            raise ErrorINC63(f"Campo monetario invalido: {campo.fld}")
        origen = pivote.cache.cacheFields[campo.fld].name
        encabezado = texto(hoja.cell(r0, c0 + i + 1).value)
        if not campo.name or not encabezado or encabezado.casefold() != campo.name.strip().casefold():
            raise ErrorINC63(f"No se pudo validar el orden de la medida {COLUMNAS[i]}: {encabezado!r} / {campo.name!r}")
        medidas.append({"columna_validador": COLUMNAS[i], "indice_fuente": campo.fld,
                        "campo_fuente": origen, "nombre_medida": campo.name})
    if len({m["indice_fuente"] for m in medidas}) != 3:
        raise ErrorINC63("Medidas de origen repetidas")
    if not any("net" in str(medidas[2][k]).casefold() for k in ("campo_fuente", "nombre_medida")):
        raise ErrorINC63("No se pudo verificar que la columna F corresponde al neto")
    return medidas


def _nivel_item_pivote(pivote, item):
    """rowItems.x -> pivotFields[2].items -> cacheFields[2].sharedItems.

    Solo se admite el pivote de un campo Nivel y filas de datos simples.
    La etiqueta visible no es una clave de agrupacion (puede estar localizada).
    """
    if item.t != "data" or item.r != 0 or len(item.x) != 1:
        raise ErrorINC63("Elemento de fila no soportado para Nivel")
    indice_item = item.x[0].v
    campo = pivote.cache.cacheFields[2]
    items_nivel = pivote.pivotFields[2].items
    if not isinstance(indice_item, int) or not 0 <= indice_item < len(items_nivel):
        raise ErrorINC63("Indice de item de Nivel invalido")
    item_nivel = items_nivel[indice_item]
    indice_cache = item_nivel.x
    compartidos = getattr(campo.sharedItems, "_fields", None)
    if (item_nivel.t != "data" or item_nivel.h is True or compartidos is None
            or not isinstance(indice_cache, int) or not 0 <= indice_cache < len(compartidos)):
        raise ErrorINC63("Item de Nivel no mapeable a sharedItems")
    original = _decodificar(campo, compartidos[indice_cache])
    return texto(original), original, indice_item, indice_cache


def _verificar_validador(hoja, pivote, rango, agrupaciones):
    c0, r0, _, r1 = range_boundaries(rango)
    esperados = {x["nivel"]: x["validador_cache"] for x in agrupaciones if x["presente_cache"]}
    total = {col: sum((v[col] for v in esperados.values()), ZERO) for col in COLUMNAS}
    vistos, diferencias, sin_mapear, mapeo = set(), [], [], []
    total_visto = False
    comparadas = 0
    items = list(pivote.rowItems)
    if len(items) != r1 - r0:
        raise ErrorINC63("Cantidad de rowItems incompatible con las filas del pivote")
    for fila, item in enumerate(items, r0 + 1):
        etiqueta = texto(hoja.cell(fila, c0).value)
        valores = [hoja.cell(fila, c0 + i + 1).value for i in range(3)]
        evidencia = {"fila_validador": fila, "etiqueta": etiqueta, "tipo_item": item.t}
        if item.t == "grand" and not total_visto:
            esperado, total_visto = total, True
        elif item.t == "data":
            nivel, original, indice_item, indice_cache = _nivel_item_pivote(pivote, item)
            evidencia.update(nivel=nivel, nivel_cache_original=original,
                             indice_item_nivel=indice_item, indice_shared_item=indice_cache)
            # Solo aceptar una etiqueta de blanco si los metadatos confirman un blanco.
            etiqueta_valida = (etiqueta == nivel or (nivel is None and etiqueta is not None
                               and etiqueta.casefold() in _ETIQUETAS_VACIO))
            if not etiqueta_valida or nivel not in esperados or nivel in vistos:
                motivo = ("ETIQUETA_NO_COINCIDE_CON_METADATA" if not etiqueta_valida else
                          "NIVEL_NO_EXISTE_EN_REGISTROS_CACHE" if nivel not in esperados else "NIVEL_DUPLICADO")
                sin_mapear.append({**evidencia, "motivo": motivo})
                continue
            esperado = esperados[nivel]
            vistos.add(nivel)
        else:
            sin_mapear.append({**evidencia, "motivo": "TIPO_NO_SOPORTADO_O_TOTAL_DUPLICADO"})
            continue
        mapeo.append(evidencia)
        for col, valor in zip(COLUMNAS, valores):
            # Comparar tambien las tres medidas del grupo sin nivel, aunque sean cero.
            if valor is None or valor == "":
                diferencias.append({"fila_validador": fila, "columna": col, "etiqueta": etiqueta,
                    "esperado_cache": esperado[col], "observado_validador": None, "motivo": "SIN_VALOR_ALMACENADO"})
                continue
            observado = importe(valor, f"VALIDADOR!{col}{fila}")
            comparadas += 1
            if observado != esperado[col]:
                diferencias.append({"fila_validador": fila, "columna": col, "etiqueta": etiqueta,
                    "esperado_cache": esperado[col], "observado_validador": observado})
    faltantes = sorted(set(esperados) - vistos, key=lambda n: (n is None, n or ""))
    esperadas = 3 * (len(esperados) + 1)
    return {"celdas_comparadas": comparadas, "celdas_esperadas": esperadas,
            "diferencias_cache_validador": len(diferencias),
            "detalle_diferencias": diferencias, "niveles_no_encontrados": faltantes,
            "filas_sin_mapear": sin_mapear, "total_general_comparado": total_visto,
            "mapeo_filas": mapeo,
            "coincidencia_completa": (not diferencias and not faltantes and not sin_mapear
                                      and total_visto and comparadas == esperadas)}


def _estados_formula_xml(ruta, ruta_hoja):
    """Distingue un resultado textual vacio serializado de un cache ausente.

    openpyxl data_only puede devolver None en ambos casos. Solo se acepta
    como blanco el tipo str con elemento v presente y sin contenido.
    No se evalua la formula ni se usa la cache del pivote como sustituto.
    """
    estados = {}
    if not ruta_hoja:
        raise ErrorINC63("No se pudo identificar la parte XML de ESTRUCTURA")
    with ZipFile(ruta) as paquete:
        with paquete.open(ruta_hoja.lstrip("/")) as xml:
            for _, elemento in ET.iterparse(xml, events=("end",)):
                if elemento.tag == _NS_XLSX + "c":
                    formula = elemento.find(_NS_XLSX + "f")
                    if formula is not None:
                        valor = elemento.find(_NS_XLSX + "v")
                        tipo = elemento.get("t", "n")
                        estados[elemento.get("r")] = {
                            "tipo_xml": tipo,
                            "elemento_v_presente": valor is not None,
                            "elemento_v_vacio": valor is not None and valor.text in (None, ""),
                        }
                    elemento.clear()
                elif elemento.tag == _NS_XLSX + "row":
                    elemento.clear()
    return estados


def _es_texto_vacio_guardado(estado):
    return (estado.get("tipo_xml") == "str"
            and estado.get("elemento_v_presente") is True
            and estado.get("elemento_v_vacio") is True)


def auditar_plantilla(ruta, *, rango_fuente=RANGO_FUENTE, rango_pivote=RANGO_PIVOTE):
    ruta = Path(ruta)
    hash_inicial = _sha256(ruta)
    # data_only lee valores guardados, no ejecuta formulas de Excel.
    libro = load_workbook(ruta, data_only=True, read_only=False, keep_links=False)
    try:
        if not {"ESTRUCTURA", "VALIDADOR"}.issubset(libro.sheetnames):
            raise ErrorINC63("Faltan hojas ESTRUCTURA o VALIDADOR")
        pivote = _pivote(libro, rango_fuente, rango_pivote)
        c0, r0, c1, r1 = range_boundaries(rango_fuente)
        if c0 != 5 or c1 != 21:
            raise ErrorINC63("Rango de fuente incompatible con E:U")
        hoja = libro["ESTRUCTURA"]
        cache = pivote.cache
        campos = list(cache.cacheFields)
        if len(campos) != c1-c0+1:
            raise ErrorINC63("Cantidad de campos de cache distinta de la fuente")
        medidas = _medidas(pivote, libro["VALIDADOR"], rango_pivote, len(campos))
        indices = [m["indice_fuente"] for m in medidas]
        requeridos = set([0, 1, 2] + indices)
        for i in requeridos:
            encabezado = texto(hoja.cell(r0, c0+i).value)
            if not encabezado or encabezado.casefold() != campos[i].name.strip().casefold():
                raise ErrorINC63(f"Encabezado ESTRUCTURA distinto del campo cache: {i}")
        registros = getattr(getattr(cache, "records", None), "r", None)
        if registros is None or len(registros) != r1-r0:
            raise ErrorINC63("Cache ausente o longitud distinta del rango fuente")
        if cache.recordCount is not None and cache.recordCount != len(registros):
            raise ErrorINC63("recordCount de cache inconsistente")
        estructura, historico = [], []
        formulas_vacias, formulas_sin_valor = [], []
        estados_xml = None
        # Verificar formulas sin valor guardado antes de tratarlas como blancos.
        formulas = load_workbook(ruta, data_only=False, read_only=True, keep_links=False)
        try:
            hoja_formulas = formulas["ESTRUCTURA"]
            hoja_formulas.reset_dimensions()
            filas_formulas = hoja_formulas.iter_rows(min_row=r0+1, max_row=r1, min_col=c0, max_col=c1)
            for posicion, (registro, fila_formulas) in enumerate(zip(registros, filas_formulas), 1):
                fila = r0 + posicion
                if len(registro._fields) != len(campos):
                    raise ErrorINC63(f"Registro de cache incompleto: {posicion}")
                actual, previo = {}, {}
                fila_incompleta = False
                for i in sorted(requeridos):
                    celda = hoja.cell(fila, c0+i)
                    if celda.data_type == "e":
                        raise ErrorINC63(f"Error Excel en ESTRUCTURA!{celda.coordinate}")
                    if fila_formulas[i].data_type == "f" and celda.value in (None, ""):
                        if estados_xml is None:
                            estados_xml = _estados_formula_xml(ruta, getattr(hoja_formulas, "_worksheet_path", None))
                        estado = estados_xml.get(celda.coordinate, {})
                        evidencia = {"celda": f"ESTRUCTURA!{celda.coordinate}",
                                     "campo": campos[i].name, **estado}
                        if _es_texto_vacio_guardado(estado):
                            formulas_vacias.append(evidencia)
                        else:
                            formulas_sin_valor.append(evidencia)
                            fila_incompleta = True
                    actual[i] = celda.value
                    previo[i] = _decodificar(campos[i], registro._fields[i])
                if fila_incompleta:
                    continue
                estructura.append(Registro(texto(actual[0]), texto(actual[1]), texto(actual[2]),
                    tuple(importe(actual[i], f"ESTRUCTURA!{hoja.cell(fila,c0+i).coordinate}") for i in indices),
                    fila, texto(hoja.cell(fila,4).value), texto(hoja.cell(fila,11).value),
                    nivel_original=actual[2]))
                historico.append(Registro(texto(previo[0]), texto(previo[1]), texto(previo[2]),
                    tuple(importe(previo[i], f"cache registro {posicion} campo {i}") for i in indices),
                    nivel_original=previo[2]))
        finally:
            formulas.close()
        if formulas_sin_valor:
            detalle = "; ".join(
                f"{x['celda']} (t={x.get('tipo_xml', '?')}, "
                f"v_presente={x.get('elemento_v_presente', '?')}, "
                f"v_vacio={x.get('elemento_v_vacio', '?')})"
                for x in formulas_sin_valor[:20]
            )
            raise ErrorINC63(f"Formula sin valor guardado: {len(formulas_sin_valor)} celdas. "
                             f"{detalle}. No se imputaron valores ni se calcularon totales.")
        if len(estructura) != len(registros):
            raise ErrorINC63("Lectura incompleta de ESTRUCTURA")
        resultado = auditar_registros(estructura, historico)
        resultado["fuente"] = {"archivo": ruta.name, "sha256": hash_inicial,
            "rango_estructura": rango_fuente, "rango_validador": rango_pivote,
            "medidas": medidas, "formulas_recalculadas": False,
            "formulas_vacias_guardadas": len(formulas_vacias),
            "detalle_formulas_vacias_guardadas": formulas_vacias,
            "nota": "ESTRUCTURA actual significa valores guardados en el libro; no se ejecuta Excel. "
                    "Los resultados textuales vacios serializados como t=str con v vacio se conservan como blancos."}
        resultado["control_validador"] = _verificar_validador(libro["VALIDADOR"], pivote, rango_pivote, resultado["agrupaciones"])
        if _sha256(ruta) != hash_inicial:
            raise ErrorINC63("La plantilla cambio durante la auditoria")
        return resultado
    finally:
        libro.close()


def _sha256(ruta):
    digest = hashlib.sha256()
    with Path(ruta).open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1024*1024), b""):
            digest.update(bloque)
    return digest.hexdigest()


def verificar_muestra(resultado):
    """Controles historicos de la muestra 24092026, no reglas de negocio."""
    esperados = {"registros": 3242, "filas_monetarias_diferentes": 450,
                 "celdas_monetarias_diferentes": 903, "filas_nivel_diferente": 0,
                 "filas_nivel_diferente_criterio_anterior": 4,
                 "filas_diferencia_representacion_nivel": 4}
    errores = [f"{k}: esperado {v}, obtenido {resultado.get(k)}" for k,v in esperados.items() if resultado.get(k) != v]
    control = resultado["control_validador"]
    if not control["coincidencia_completa"]:
        errores.append("No se demostro coincidencia completa cache/VALIDADOR")
    for k, v in {"celdas_comparadas": 42, "diferencias_cache_validador": 0}.items():
        if control.get(k) != v:
            errores.append(f"control_validador.{k}: esperado {v}, obtenido {control.get(k)}")
    filas_vacias = {1618, 1619, 2665, 2666}
    representaciones = resultado.get("diferencias_nivel_representacion", [])
    if ({x.get("fila_excel") for x in representaciones} != filas_vacias
            or any(x.get("nivel_estructura_original") is not None
                   or x.get("nivel_cache_original") != "" for x in representaciones)):
        errores.append("Las representaciones de nivel no corresponden a las cuatro filas auditadas")
    fuente = resultado.get("fuente", {})
    if (fuente.get("formulas_vacias_guardadas") != 4 or
            {x.get("celda") for x in fuente.get("detalle_formulas_vacias_guardadas", [])}
            != {f"ESTRUCTURA!G{f}" for f in filas_vacias}):
        errores.append("Las formulas textuales vacias no corresponden a la muestra auditada")
    blanco = next((g for g in resultado["agrupaciones"] if g["nivel"] is None), {})
    if (not blanco.get("presente_cache") or not blanco.get("presente_estructura")
            or any(blanco.get(fuente, {}).get(col) != ZERO
                   for fuente in ("estructura_actual", "validador_cache") for col in COLUMNAS)):
        errores.append("El grupo sin nivel no coincide con la evidencia de la muestra")
    nivel = next((x for x in resultado["agrupaciones"] if x["nivel"] == "1.1"), {})
    for k,v in {"neto_estructura_actual": -145250571836, "neto_validador_cache": -31282080450,
                "diferencia_neto_cache_estructura": 113968491386}.items():
        if nivel.get(k) != Decimal(v):
            errores.append(f"Nivel 1.1 {k}: esperado {v}, obtenido {nivel.get(k)}")
    return {"aprobado": not errores, "errores": errores}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plantilla", required=True, type=Path)
    parser.add_argument("--salida", required=True, type=Path)
    parser.add_argument("--verificar-muestra", action="store_true")
    args = parser.parse_args(argv)
    if args.salida.suffix.lower() != ".json" or args.salida.resolve() == args.plantilla.resolve():
        parser.error("La salida debe ser un JSON distinto del libro original")
    try:
        resultado = auditar_plantilla(args.plantilla)
        if args.verificar_muestra:
            resultado["control_muestra"] = verificar_muestra(resultado)
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        # No sobreescribir una auditoria previa.
        with args.salida.open("x", encoding="utf-8") as archivo:
            json.dump(resultado, archivo, ensure_ascii=False, indent=2, default=str)
            archivo.write("\n")
    except (ErrorINC63, OSError, KeyError) as exc:
        print(f"INC63 NO VALIDADO: {exc}")
        return 2
    print(f"Formulas con resultado textual vacio guardado: {resultado['fuente']['formulas_vacias_guardadas']}")
    print(f"Registros: {resultado['registros']}")
    print(f"Filas monetarias diferentes: {resultado['filas_monetarias_diferentes']}")
    print(f"Celdas monetarias diferentes: {resultado['celdas_monetarias_diferentes']}")
    print(f"Cambios de nivel posicionales: {resultado['filas_nivel_diferente']}")
    print(f"Diferencias de nivel criterio anterior: {resultado['filas_nivel_diferente_criterio_anterior']}")
    print(f"Diferencias de representacion de nivel: {resultado['filas_diferencia_representacion_nivel']}")
    for cambio in resultado["diferencias_nivel_representacion"]:
        print(json.dumps(cambio, ensure_ascii=False, default=str))
    for cambio in resultado["cambios_nivel_posicionales"]:
        print(json.dumps(cambio, ensure_ascii=False, default=str))
    control = resultado["control_validador"]
    print(f"Celdas cache/VALIDADOR comparadas: {control['celdas_comparadas']}/{control['celdas_esperadas']}")
    print(f"Diferencias cache/VALIDADOR: {control['diferencias_cache_validador']}")
    print(f"Cache/VALIDADOR: {control['coincidencia_completa']}")
    print("certificado=False")
    print(f"Salida: {args.salida}")
    if args.verificar_muestra and not resultado["control_muestra"]["aprobado"]:
        for error in resultado["control_muestra"]["errores"]:
            print(f"CONTROL MUESTRA: {error}")
        return 3
    if not resultado["control_validador"]["coincidencia_completa"]:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
