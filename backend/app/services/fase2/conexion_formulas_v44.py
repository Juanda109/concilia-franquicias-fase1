"""Conexion de formulas V43 con movimientos CAET/CANT persistidos.
Solo lectura; no certifica diferencias ni presupone homologacion.
"""
from collections import defaultdict
from decimal import Decimal
from app.services.fase2.formulas_v43 import evaluar
from app.services.fase2.cierre_credibanco_v67 import decimal_exacto
from app.services.fase2.g65_credibanco_inc021 import (
    resolver_g65,
    proteger_referencias_f57,
)



def evaluar_protegido(filas, referencias=None, diagnostico_g65=None):
    """INC021-01B.7-FIX01: proteger dependencias F57 e I57.

    No consulta Batch ni incorpora importes contables.
    Sin homologacion, G65 y los compuestos dependientes
    no pueden suministrarse como referencias externas.
    """
    if diagnostico_g65 is None:
        diagnostico_g65 = resolver_g65([])

    seguras = proteger_referencias_f57(
        referencias,
        diagnostico_g65
    )

    # Evitar que una referencia externa F57_COMPLETA
    # permita calcular I57 eludiendo G65.
    seguras = {
        k: v for k, v in seguras.items()
        if str(k).strip().upper().replace("$", "")
        not in ("F57_COMPLETA", "I57")
    }

    calculo = evaluar(filas, seguras)

    calculo["proteccion_g65"] = {
        "celda": "G65",
        "estado": "BLOQUEADO_SIN_HOMOLOGACION",
        "estado_evidencia": diagnostico_g65["estado"],
        "valor_contable": None,
        "homologado": False,
        "certificado": False
    }

    return calculo


def construir_entradas(detalles):
    """TOTALES desde F1 persistida; no publicar sumas parciales como completas.

    B cuenta filas persistidas (COUNT(*), contrato V67). C/D y F solo se
    publican cuando todos los operandos de su familia estan presentes.
    Cero explicito no equivale a ausencia. Los archivos con nulos conservan
    su procedencia. Ninguna medida implica homologacion contable.
    """
    grupos = defaultdict(lambda: {
        'cantidad': 0, 'interc': Decimal(0), 'n_interc': 0,
        'total': Decimal(0), 'n_total': 0, 'archivos': set(),
    })
    comisiones = defaultdict(lambda: {
        'cantidad': 0, 'valor': Decimal(0), 'n': 0, 'archivos': set(),
    })
    vistos = set()
    for d in detalles:
        identidad = (d['id_archivo'], d['linea_origen'])
        if identidad in vistos:
            raise ValueError('Linea duplicada')
        vistos.add(identidad)
        nombre = (d.get('cuenta') or '').strip()
        if nombre:
            g = grupos[nombre]
            g['cantidad'] += 1
            for campo, total, n in (('vl_interc', 'interc', 'n_interc'),
                                    ('vl_total', 'total', 'n_total')):
                val = decimal_exacto(d.get(campo), campo)
                if val is not None:
                    g[total] += val
                    g[n] += 1
            g['archivos'].add(d['id_archivo'])
        com = (d.get('cuentas_comisiones') or '').strip()
        if com:
            c = comisiones[com]
            c['cantidad'] += 1
            c['archivos'].add(d['id_archivo'])
            val = decimal_exacto(d.get('comision_op_exitosas'), 'comision_op_exitosas')
            if val is not None:
                c['valor'] += val
                c['n'] += 1

    def completo(g, campo, n):
        return str(g[campo]) if g['cantidad'] > 0 and g[n] == g['cantidad'] else None

    filas = [
        {'A': k, 'B': str(v['cantidad']), 'C': completo(v, 'interc', 'n_interc'),
         'D': completo(v, 'total', 'n_total'), 'archivos': sorted(v['archivos'])}
        for k, v in sorted(grupos.items())
    ]
    filas += [
        {'E': k, 'F': completo(v, 'valor', 'n'), 'archivos': sorted(v['archivos'])}
        for k, v in sorted(comisiones.items())
    ]
    return filas


def ejecutar(cur,id_jornada):
    cur.execute("""
      SELECT d.id_archivo,d.linea_origen,d.tipo,d.cuenta,d.cuentas_comisiones,
             d.vl_interc,d.vl_total,d.comision_op_exitosas
      FROM public.con_canje_detalle d
      JOIN public.con_insumo_esperado i ON i.id_archivo=d.id_archivo
      JOIN public.con_archivo_carga a ON a.id_archivo=d.id_archivo
      WHERE i.id_jornada=%s AND a.tipo_archivo IN ('CAET','CANT')
      ORDER BY d.id_archivo,d.linea_origen
    """,(id_jornada,))
    columnas=[x.name if hasattr(x,'name') else x[0] for x in cur.description]
    datos=[dict(f) if isinstance(f, dict) else dict(zip(columnas,f)) for f in cur.fetchall()]
    filas=construir_entradas(datos)
    calculo=evaluar_protegido(filas)
    for r in calculo['resultados']:
        if r.get('columna_importe')=='B' and r.get('valor_base') is not None:
            r['unidad']='CANTIDAD_NO_MONETARIA'
        elif r.get('valor_base') is not None:r['unidad']='IMPORTE_CANDIDATO_NO_HOMOLOGADO'
    return {'id_jornada':id_jornada,'registros':len(datos),'filas_totales':len(filas),
            'calculo':calculo,'certificado':False,
            'advertencia':'Columnas B son conteos; las formulas no se cruzan con Host sin conversion y reglas aprobadas.'}
