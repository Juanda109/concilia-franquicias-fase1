"""Reporte operativo de conciliacion Credibanco.

Construye una matriz de control a partir de los datos persistidos de F1/F2 y de
la plantilla contable documentada. No aprueba reglas ni inventa escala/signo.
La salida distingue valor de origen, valor Host por fuente y homologacion.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
import json

from app.services.fase2.cierre_credibanco_pg_v67 import ejecutar as ejecutar_v67
from app.services.fase2.conceptos_credibanco import construir_conceptos
from app.services.fase2.totales_credibanco_inc46_fix import (
    buscar_concepto_exacto, proyectar_medida_actual, regla_medida_actual,
)

CATALOGO = Path(__file__).resolve().parents[4] / "catalogo_credibanco_inc44.json"
CATALOGO_MAESTRA = Path(__file__).with_name("catalogo_plantilla_maestra_v13.json")


def _decimal(value):
    if value is None or value == "":
        return None
    return Decimal(str(value))


FUENTES_HOST_REPORTE = ("HA22", "HA26", "HA32")


def _host_importe(value):
    """No convertir ausencias, valores invalidos o float en dinero."""
    if isinstance(value, (bool, float)):
        return None
    try:
        numero = _decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return None
    return numero if numero is not None and numero.is_finite() else None


def _host_neto(row):
    debe = _host_importe(row.get("debe"))
    haber = _host_importe(row.get("haber"))
    return debe - haber if debe is not None and haber is not None else None


def _control_host_fuente(grupos, fecha):
    """Conserva grupos; solo expone un neto diagnostico si es inequívoco.

    No elige un centro por defecto, no agrega centros ni mezcla fuentes.
    Los grupos originales siguen disponibles en fuentes_host.
    """
    centros = sorted({str(g.get("centro") or "").strip() for g in grupos})
    control = {"centros": centros, "cantidad_grupos": len(grupos),
               "debe": None, "haber": None, "neto": None,
               "certificado": False}
    if not grupos:
        estado = "SIN_GRUPO_HOST"
    elif len(grupos) > 1:
        estado = ("GRUPOS_HOST_DUPLICADOS" if len(centros) < len(grupos)
                  else "MULTIPLES_CENTROS_NO_HOMOLOGADOS")
    else:
        g = grupos[0]
        neto = _host_neto(g)
        if g.get("estado") == "BLOQUEADO_SINTETICO" or g.get("sinteticos", 0) != 0:
            estado = "HOST_SINTETICO_O_NO_VALIDADO"
        elif g.get("estado") == "DATO_INCOMPLETO" or neto is None:
            estado = "IMPORTES_HOST_INCOMPLETOS_O_INVALIDOS"
        elif g.get("estado") != "PENDIENTE_HOMOLOGACION_NATURALEZA_Y_FUENTE" or g.get("sinteticos") != 0:
            estado = "ESTADO_HOST_NO_VALIDADO"
        elif not centros[0] or not centros[0].isdigit():
            estado = "CENTRO_HOST_NO_IDENTIFICADO"
        elif not isinstance(g.get("fechas"), (list, tuple)) or not fecha or {str(f) for f in g["fechas"]} != {str(fecha)}:
            estado = "FECHA_HOST_NO_VALIDADA"
        elif not isinstance(g.get("archivos"), (list, tuple)) or len(g["archivos"]) != 1 or type(g["archivos"][0]) is not int or g["archivos"][0] <= 0:
            estado = "ARCHIVO_HOST_NO_VALIDADO"
        elif type(g.get("cantidad")) is not int or g["cantidad"] <= 0:
            estado = "CANTIDAD_HOST_NO_VALIDADA"
        else:
            estado = "NETO_DIAGNOSTICO_NO_HOMOLOGADO"
            control.update(debe=str(_host_importe(g["debe"])),
                           haber=str(_host_importe(g["haber"])), neto=str(neto))
    return {**control, "estado": estado}


def _indexar_host(grupos, cuentas, fecha):
    por_cuenta = {cuenta: {} for cuenta in cuentas if cuenta}
    for h in grupos:
        cuenta = str(h.get("cuenta") or "")
        fuente = str(h.get("fuente") or "").upper()
        if cuenta in por_cuenta and fuente in FUENTES_HOST_REPORTE:
            por_cuenta[cuenta].setdefault(fuente, []).append(h)
    return {cuenta: {fuente: _control_host_fuente(fuentes.get(fuente, []), fecha)
                     for fuente in FUENTES_HOST_REPORTE}
            for cuenta, fuentes in por_cuenta.items()}


def _cargar_catalogo():
    maestro = json.loads(CATALOGO_MAESTRA.read_text(encoding='utf-8'))
    reglas = [r for r in maestro['filas'] if any('[2]TOTALES!' in (r.get('formula_' + lado) or '') for lado in 'FG')]
    if len(reglas) != 27 or len({r['fila'] for r in reglas}) != 27:
        raise ValueError('Catalogo INC021 de canje incompleto')
    for r in reglas:
        if regla_medida_actual(r) is None:
            raise ValueError('Regla de canje no reconocida')
    return {'reglas': reglas}


def _claves_concepto_totales(concepto: str) -> list[str]:
    # Compatibilidad de firma, sin alias PAGOS/REVERSIONES.
    return [str(concepto)]


def _totales_origen_por_concepto(regla, totales):
    t = buscar_concepto_exacto(regla['concepto'], totales)
    if t is None:
        return dict(encontrado=False, cantidad_operaciones=None, vl_interc=None,
                    vl_total=None, unidad_valor_origen='SIN_COINCIDENCIA_NO_ACREDITA_CERO')
    return dict(encontrado=True, cantidad_operaciones=t.get('B'),
                vl_interc=str(t['C']) if t.get('C') is not None else None,
                vl_total=str(t['D']) if t.get('D') is not None else None,
                unidad_valor_origen='TOTALES_CANTIDAD_VL_INTERC_VL_TOTAL')


def _valor_desde_totales(regla, totales):
    # API auxiliar legacy: no acredita cobertura de archivos por si sola.
    p = proyectar_medida_actual(regla, totales, cobertura=False)
    if p is None:
        return None, 'REGLA_FILA_NO_SOPORTADA'
    return p['valor_base'], p['unidad'] if p['valor_base'] is not None else p['estado']


def _derivados_depo(grupos: list[dict]) -> dict:
    tasas = []
    conceptos_tii = []
    conceptos_tii_amex = []
    conceptos_comision_atm = []

    for grupo in grupos:
        tasa = _host_importe(grupo.get("tasa_intercambio_calculada_cruda"))
        if tasa is not None and grupo.get('estado_tasa_as4') == 'VALIDADA_CON_PERSISTENCIA':
            tasas.append(tasa)

        for campo, destino in (
            ("concepto_tii", conceptos_tii),
            ("concepto_tii_amex", conceptos_tii_amex),
            ("concepto_comision_atm", conceptos_comision_atm),
        ):
            valor = str(grupo.get(campo) or "").strip()
            if valor and valor not in destino:
                destino.append(valor)

    return {
        "tasa_intercambio_calculada_cruda": (
            str(sum(tasas, Decimal(0)))
            if tasas and len(tasas) == len(grupos)
            else None
        ),
        "conceptos_tii": conceptos_tii,
        "conceptos_tii_amex": conceptos_tii_amex,
        "conceptos_comision_atm": conceptos_comision_atm,
        "certificado": False,
    }

def construir(informe_v67: dict, catalogo: dict | None = None) -> dict:
    if not isinstance(informe_v67, dict):
        raise ValueError("Informe V67 invalido")
    if informe_v67.get("certificado") is not False:
        raise ValueError("El informe V67 debe ser no certificado")

    catalogo = catalogo or _cargar_catalogo()
    reglas = catalogo.get("reglas") or []
    if not isinstance(reglas, list) or not reglas:
        raise ValueError("Catalogo Credibanco sin reglas documentadas")

    totales = informe_v67.get("totales_diagnosticos") or []
    comisiones = informe_v67.get("totales_diagnosticos_comisiones") or []
    insumos = informe_v67.get('insumos') or []
    control_cobertura = informe_v67.get('control_cobertura_canje') or {}
    cobertura_canje = (control_cobertura.get('completa') is True
                       and all(sum(i.get('insumo') == t and i.get('estado') == 'PROCESADO_FECHA_VALIDADA' for i in insumos) == 1 for t in ('CAET','CANT'))
                       and not any(p.get('codigo') in ('CANJE_FILA_INCONSISTENTE', 'CANJE_COBERTURA_REGISTROS_INCONSISTENTE') for p in informe_v67.get('pendientes', [])))
    totales_880 = informe_v67.get('totales_diagnosticos_cuenta_880') or []
    host_grupos = informe_v67.get("host_por_cuenta_y_fuente") or []

    cuentas_objetivo = {str(r.get("cuenta") or "") for r in reglas}
    cuentas_objetivo.update(("196095001838", "196095001839"))
    host_por_cuenta = _indexar_host(host_grupos, cuentas_objetivo,
                                  informe_v67.get("fecha_contable"))

    filas = []
    for regla in reglas:
        cuenta = str(regla.get("cuenta") or "")
        es_regalo = cuenta == '299095880' and regla['fila'] in (84, 85)
        # CUENTA_880 puede coexistir con CUENTA en la misma fila F1.
        # Hasta homologar la poblacion, solo exponer evidencia separada:
        # no alimentar subtotales ni inferir una reversion por TX.
        proyeccion = proyectar_medida_actual(regla, [] if es_regalo else totales,
                                            comisiones, cobertura=cobertura_canje)
        if es_regalo and proyeccion:
            evidencia = buscar_concepto_exacto(regla['concepto'], totales_880)
            proyeccion['evidencia_cuenta_880'] = {
                'familia': 'CUENTA_880', 'concepto': regla['concepto'],
                'cantidad': evidencia.get('B') if evidencia else None,
                'valor_base': evidencia.get('D') if evidencia else None,
                'vl_interc': evidencia.get('C') if evidencia else None,
                'archivos': list(evidencia.get('archivos', [])) if evidencia else [],
                'cobertura_archivos': cobertura_canje, 'certificado': False}
            if evidencia:
                proyeccion['estado'] = ('PENDIENTE_HOMOLOGACION_CUENTA_880' if cobertura_canje
                                        else 'PENDIENTE_COBERTURA_CAET_CANT')
        origen = (_totales_origen_por_concepto(regla, totales)
                  if cobertura_canje and not es_regalo and proyeccion and proyeccion['familia'] == 'CUENTA'
                  else dict(cantidad_operaciones=None, vl_total=None, vl_interc=None))
        valor_origen = proyeccion['valor_proyectado'] if proyeccion else None
        unidad_origen = (proyeccion['unidad'] if valor_origen is not None else proyeccion['estado']) if proyeccion else 'REGLA_FILA_NO_SOPORTADA'
        hosts = host_por_cuenta.get(cuenta, {})

        filas.append({
            "insumo": "CAET/CANT",
            "regla_contable": None,
            "concepto": regla["concepto"],
            "cuenta": cuenta,
            "fila_plantilla": regla.get("fila"),
            "formula_plantilla": regla.get("formula_F") or regla.get("formula_G"),
            "valor_origen": valor_origen,
            "unidad_origen": unidad_origen,
            "proyeccion_inc021": proyeccion,
            "clave_totales": proyeccion['clave_poblacion'] if proyeccion else None,
            "cantidad_operaciones": origen["cantidad_operaciones"],
            "unidad_cantidad": "REGISTROS_PERSISTIDOS_COUNT_STAR",
            "vl_total": origen["vl_total"],
            "vl_interc": origen["vl_interc"],
            "ha22_neto": hosts.get("HA22", {}).get("neto"),
            "ha26_neto": hosts.get("HA26", {}).get("neto"),
            "ha32_neto": hosts.get("HA32", {}).get("neto"),
            "total_host_homologado": None,
            "diferencia_homologada": None,
            "estado_conciliacion": "PENDIENTE_HOMOLOGACION",
            "motivo": "Falta regla aprobada con campo, escala, signo, moneda, fuente Host y tolerancia.",
            "certificable": False,
        })

    cobertura_depo = informe_v67.get('control_cobertura_depo')
    depo_bloqueado = cobertura_depo is not None and cobertura_depo.get('completa') is not True
    depo = [] if depo_bloqueado else (informe_v67.get("depo_agregados_crudos") or [])
    for concepto, cuenta in (
        ("017-VR. DEPOSITOS ELECTRONICOS NAL CONSIGNADOS", "196095001838"),
        ("017-VR. DEPOSITOS ELECTRONICOS INTERNACIONAL CONSIGNADOS", "196095001839"),
    ):
        grupos = [d for d in depo if str(d.get("concepto")) == concepto]
        valor_total = None
        valor_intercambio = None
        cantidad = None if depo_bloqueado else 0
        if grupos:
            vals_total = [_decimal(g.get("valor_total_crudo")) for g in grupos]
            if all(v is not None for v in vals_total) and all(g.get('valores_invalidos', 0) == 0 for g in grupos):
                valor_total = str(sum(vals_total, Decimal(0)))
            vals_intercambio = [_decimal(g.get("valor_intercambio_crudo")) for g in grupos]
            if all(v is not None for v in vals_intercambio) and all(g.get('nulos_valor_intercambio', 0) == 0 for g in grupos):
                valor_intercambio = str(sum(vals_intercambio, Decimal(0)))
            cantidad = sum(int(g.get("cantidad") or 0) for g in grupos)
        hosts = host_por_cuenta.get(cuenta, {})
        derivados = _derivados_depo(grupos)

        filas.append({
            "insumo": "DEPO",
            "regla_contable": cuenta,
            "concepto": concepto,
            "cuenta": cuenta,
            "fila_plantilla": None,
            "formula_plantilla": None,
            "valor_origen": valor_total,
            "unidad_origen": "IMPORTE_VALOR_TOTAL_CRUDO" if valor_total is not None else "SIN_AGREGADO",
            "cantidad_operaciones": cantidad,
            "vl_total": valor_total,
            "vl_interc": valor_intercambio,
            "tasa_intercambio_calculada_cruda": derivados[
                "tasa_intercambio_calculada_cruda"
            ],
            "conceptos_tii": derivados["conceptos_tii"],
            "conceptos_tii_amex": derivados["conceptos_tii_amex"],
            "conceptos_comision_atm": derivados[
                "conceptos_comision_atm"
            ],
            "derivados_certificados": derivados["certificado"],
            "ha22_neto": hosts.get("HA22", {}).get("neto"),
            "ha26_neto": hosts.get("HA26", {}).get("neto"),
            "ha32_neto": hosts.get("HA32", {}).get("neto"),
            "total_host_homologado": None,
            "diferencia_homologada": None,
            "estado_conciliacion": "PENDIENTE_HOMOLOGACION",
            "motivo": ("Cobertura persistida DEPO incompleta." if depo_bloqueado else
                       "Clasificacion nacional/internacional y homologacion Host pendientes."),
            "certificable": False,
        })

    # DEPO CNBS: origen diagnostico sin cuenta homologada.
    # No se asigna ninguna cuenta Host ficticia.
    cnbs = [
        d for d in depo
        if str(d.get("concepto") or "").strip() == "017-OP CNBS"
    ]

    if cnbs:
        derivados_cnbs = _derivados_depo(cnbs)

        vals_total_cnb = [
            _decimal(d.get("valor_total_crudo"))
            for d in cnbs
        ]
        vals_interc_cnb = [
            _decimal(d.get("valor_intercambio_crudo"))
            for d in cnbs
        ]
        valor_total_cnb = (
            str(sum(vals_total_cnb, Decimal(0)))
            if all(v is not None for v in vals_total_cnb) and all(g.get('valores_invalidos', 0) == 0 for g in cnbs)
            else None
        )

        valor_interc_cnb = (
            str(sum(vals_interc_cnb, Decimal(0)))
            if all(v is not None for v in vals_interc_cnb) and all(g.get('nulos_valor_intercambio', 0) == 0 for g in cnbs)
            else None
        )

        cantidad_cnb = sum(
            int(d.get("cantidad") or 0)
            for d in cnbs
        )

        filas.append({
            "insumo": "DEPO",
            "regla_contable": None,
            "concepto": "017-OP CNBS",
            "cuenta": None,
            "fila_plantilla": None,
            "formula_plantilla": None,
            "valor_origen": valor_total_cnb,
            "valor_total": valor_total_cnb,
            "unidad_origen": (
                "IMPORTE_VALOR_TOTAL_CRUDO"
                if valor_total_cnb is not None
                else "SIN_AGREGADO"
            ),
            "cantidad_operaciones": cantidad_cnb,
            "vl_total": valor_total_cnb,
            "vl_interc": valor_interc_cnb,
            "tasa_intercambio_calculada_cruda": derivados_cnbs[
                "tasa_intercambio_calculada_cruda"
            ],
            "conceptos_tii": derivados_cnbs["conceptos_tii"],
            "conceptos_tii_amex": derivados_cnbs["conceptos_tii_amex"],
            "conceptos_comision_atm": derivados_cnbs[
                "conceptos_comision_atm"
            ],
            "derivados_certificados": derivados_cnbs["certificado"],
            "ha22_neto": None,
            "ha26_neto": None,
            "ha32_neto": None,
            "total_host_homologado": None,
            "diferencia_homologada": None,
            "estado_conciliacion": "PENDIENTE_HOMOLOGACION",
            "motivo": "Operacion CNBS sin cuenta Host homologada.",
            "certificable": False,
        })
    l3 = informe_v67.get("control_canje_carta", {}).get("L3_comisiones_canje", {})
    l5 = informe_v67.get("control_canje_carta", {}).get("L5_carta_componente_G", {})
    l6 = informe_v67.get("control_canje_carta", {}).get("L6_evidencia", {})
    posicion = informe_v67.get("carta_posicion_neta", {})

    resumen = {
        "cuentas_documentadas": len(filas),
        "cruces_homologados": 0,
        "diferencias_homologadas": 0,
        "pendientes_homologacion": len(filas),
        "l3": l3,
        "l5": l5,
        "l6": l6,
        "posicion_neta_carta": posicion,
    }

    depo_literal = None
    if informe_v67.get('depo_inc021') is not None:
        from app.services.fase2.clasificacion_depo_integral import proyectar_inc021
        td = informe_v67['depo_inc021']
        if td.get('fecha_contable') != str(informe_v67['fecha_contable']):
            raise ValueError('Fecha DEPO INC021 incompatible')
        depo_literal = proyectar_inc021(td, host_por_cuenta)
        depo_literal['id_jornada'] = informe_v67['id_jornada']
    return {
        **({'depo_inc021': depo_literal} if depo_literal is not None else {}),
        "id_jornada": informe_v67["id_jornada"],
        "fecha_contable": informe_v67["fecha_contable"],
        "estado": "CONCILIACION_OPERATIVA_PENDIENTE_HOMOLOGACION",
        "certificado": False,
        "columnas": [
            "insumo", "concepto", "cuenta", "valor_origen", "unidad_origen",
            "cantidad_operaciones", "vl_total", "vl_interc",
            "ha22_neto", "ha26_neto", "ha32_neto", "total_host_homologado",
            "diferencia_homologada", "estado_conciliacion", "motivo", "certificable",
        ],
        "filas": filas,
        # Detalle informativo INC003A: no alimenta importes ni subtotales.
        "conceptos_detalle": construir_conceptos(filas, totales if cobertura_canje else [], depo),
        "control_cobertura_canje": control_cobertura,
        **({'control_cobertura_depo': cobertura_depo} if cobertura_depo is not None else {}),
        "visa_cuentas_origen_v7": informe_v67.get("visa_cuentas_origen_v7", []),
        "resumen": resumen,
        "fuentes_host": informe_v67.get("host_por_cuenta_y_fuente", []),
        "host_control_por_cuenta": host_por_cuenta,
        "host_trazabilidad_f1": informe_v67.get("host_trazabilidad_f1", {}),
        "pendientes_reales": informe_v67.get("pendientes", []),
        "reglas_no_aprobadas": [r.get("id_regla") for r in (informe_v67.get("cruces_host_credibanco_diagnosticos") or []) if r.get("estado") == "PENDIENTE_APROBACION_REGLA"],
        "advertencia": "Los valores de origen y Host se exponen para conciliacion operativa; no se convierten en homologacion sin regla aprobada.",
    }


def consultar(id_jornada: int) -> dict:
    resultado = construir(ejecutar_v67(id_jornada))
    from app.services.fase2.carta_integracion_v6 import consultar as consultar_carta
    resultado["carta_monetaria"] = consultar_carta(id_jornada)
    resultado["conceptos_detalle"] += construir_conceptos([], [], [], resultado["carta_monetaria"])
    return resultado
