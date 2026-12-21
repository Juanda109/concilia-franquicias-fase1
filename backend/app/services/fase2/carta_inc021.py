"""Evidencia literal INC021 de Carta. Enriquecimiento QA explicito; F2 solo lee BD.
No reemplaza el snapshot CARTA-MON-3 ni certifica movimientos contables.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from app.services.fase2.reglas_plantilla_maestra import REGLAS_CARTA, calcular
from app.services.fase2.carta_aut04 import calcular_totales

VERSION = 'CARTA-INC021-1'
FAVOR = '     T O T A L E S   A   F A V O R'
CARGO = ('0    T O T A L E S   A   C A R G O',
         '     T O T A L E S   A   C A R G O',
         '1    T O T A L E S   A   C A R G O')
ESPECIALES = ('                 VR A CARGO REDEBA',
             '                 A FAVOR OUTCLEAR ',
             '                 VR A CARGO DOC DE')
CRITERIOS = (FAVOR, *CARGO, *ESPECIALES)
MAPA = {'G38': ((FAVOR,), 'D'), 'G39': ((FAVOR,), 'E'),
        'G40': ((FAVOR,), 'F'), 'G41': ((FAVOR,), 'G'),
        'F94': (CARGO, 'D'), 'F95': (CARGO, 'E'),
        **{c: ((ESPECIALES[i],), 'C') for i, f in enumerate(('50','52','55')) for c in ('F'+f,'G'+f)}}
FORMULA_L5 = '=SUM(SUMIF([1]CARTA!$B$1:$B$1048576,"0    T O T A L E S   A   C A R G O",[1]CARTA!$G$1:$G$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"     T O T A L E S   A   C A R G O",[1]CARTA!$G$1:$G$1048576),SUMIF([1]CARTA!$B$1:$B$1048576,"1    T O T A L E S   A   C A R G O",[1]CARTA!$G$1:$G$1048576))'


def huella(contenido):
    return hashlib.sha256(json.dumps(contenido, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False).encode('utf-8')).hexdigest()


def _compacto(s):
    return ''.join(s.upper().split())


def _importe(linea, inicio, longitud, signo):
    """MID + SUBSTITUTE('.', '') * 1. Invalid/empty matched operands block."""
    token = linea[inicio-1:inicio-1+longitud].strip()
    if not re.fullmatch(r'-?(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]+)?', token):
        raise ValueError(f'Importe literal invalido en posicion {inicio}')
    n = Decimal(token.replace('.', '').replace(',', '.'))
    if signo is not None and linea[signo-1:signo] == '-':
        n = -n
    return n


def _fila(linea):
    b = linea[:34]
    if b.casefold() in {x.casefold() for x in ESPECIALES}:
        return {'B': b, 'C': str(_importe(linea, 75, 15, 90))}
    return {'B': b, 'D': str(_importe(linea, 66, 12, 78)),
            'E': str(_importe(linea, 88, 12, 100)),
            'F': str(_importe(linea, 110, 12, 122)),
            # Excel intentionally ignores the trailing sign in G.
            'G': str(_importe(linea, 132, 12, None))}


def extraer_bytes(data, *, referencia=False):
    """Scan all original A rows, no cache, no Excel calculation.
    The CARTA sheet is allowed only in the independent reference test.
    """
    from openpyxl import load_workbook
    w = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        clave = 'CARTA' if referencia else 'CARTACOMPENSACION224A'
        hojas = [s for s in w if re.sub(r'[^A-Z0-9]', '', s.title.upper()) == clave]
        if len(hojas) != 1:
            raise ValueError('Hoja original 224A no identificada de forma unica')
        s = hojas[0]; s.reset_dimensions()
        registros, problemas = [], []
        cabecera = cierre = despedida = sintetica = False
        n_texto = 0
        for n, (linea,) in enumerate(s.iter_rows(min_col=1, max_col=1, values_only=True), 1):
            if linea in (None, ''):
                continue
            if not isinstance(linea, str) or linea.startswith('='):
                problemas.append({'linea': n, 'motivo': 'A_NO_ES_TEXTO_LITERAL'}); continue
            n_texto += 1
            up = linea.upper(); compacta = _compacto(linea)
            cabecera |= 'CAI0224A' in up
            cierre |= 'CARGODE$' in compacta
            despedida |= 'CORDIALMENTE' in up or 'DIRECCIONDEOPERACIONES' in compacta
            sintetica |= 'SINTETIC' in up or 'SINTÉTIC' in up
            b = linea[:34]
            if b.casefold() in {x.casefold() for x in CRITERIOS}:
                try:
                    _fila(linea)
                    registros.append({'linea_origen': n, 'texto_original': linea})
                except ValueError as exc:
                    problemas.append({'linea': n, 'motivo': str(exc)})
            elif any(compacta.startswith(_compacto(x)) for x in CRITERIOS):
                problemas.append({'linea': n, 'motivo': 'CRITERIO_CON_LAYOUT_DISTINTO'})
        bs = [r['texto_original'][:34].casefold() for r in registros]
        if FAVOR.casefold() not in bs or not any(x.casefold() in bs for x in CARGO):
            problemas.append({'motivo': 'TOTALES_LITERAL_FAVOR_CARGO_NO_ACREDITADOS'})
        if not (cabecera and cierre and despedida):
            problemas.append({'motivo': 'COBERTURA_DOCUMENTAL_NO_ACREDITADA'})
        if sintetica:
            problemas.append({'motivo': 'MUESTRA_IDENTIFICADA_COMO_SINTETICA'})
        return {'version': VERSION, 'sha256': hashlib.sha256(data).hexdigest(),
                'hoja_origen': s.title, 'referencia': referencia, 'filas_texto': n_texto,
                'registros': registros, 'problemas': problemas, 'certificado': False}
    finally:
        w.close()


def construir(contenido):
    """Recompute from persisted literal evidence; never from saved totals."""
    if contenido.get('version') != VERSION or contenido.get('certificado') is not False:
        raise ValueError('Snapshot INC021 incompatible')
    problemas = contenido['problemas']
    if problemas:
        return pendiente('LAYOUT_O_COBERTURA_NO_ACREDITADOS', problemas=problemas)
    registros = contenido['registros']
    lineas = [r['linea_origen'] for r in registros]
    if any(type(n) is not int or n <= 0 for n in lineas) or len(set(lineas)) != len(lineas):
        raise ValueError('Lineas INC021 invalidas o duplicadas')
    filas = [_fila(r['texto_original']) for r in registros]
    if not all(f['B'].casefold() in {x.casefold() for x in CRITERIOS} for f in filas):
        raise ValueError('Criterio literal no autorizado')
    if not any(f['B'].casefold() == FAVOR.casefold() for f in filas) or not any(f['B'].casefold() in {x.casefold() for x in CARGO} for f in filas):
        raise ValueError('Snapshot sin totales requeridos')
    resultados = []
    for celda, (cuenta, formula) in REGLAS_CARTA.items():
        criterios, col = MAPA[celda]
        evidencia = [n for n, f in zip(lineas, filas) if f['B'].casefold() in {x.casefold() for x in criterios}]
        r = calcular('PM37-'+celda, {}, filas)
        resultados.append({'celda': celda, 'cuenta': cuenta, 'formula': formula,
                           'valor': str(r.valor), 'columna': col, 'lineas_origen': evidencia,
                           'estado': 'CALCULADO_LITERAL_NO_HOMOLOGADO' if evidencia else 'SIN_COINCIDENCIA_LITERAL_NO_ACREDITA_MOVIMIENTO',
                           'certificado': False})
    cargo = [(n, f) for n, f in zip(lineas, filas) if f['B'].casefold() in {x.casefold() for x in CARGO}]
    l5 = sum((Decimal(f['G']) for _, f in cargo), Decimal(0))
    return {'estado': 'CALCULADO_LITERAL_NO_HOMOLOGADO', 'version': VERSION,
            'sha256': contenido['sha256'], 'hoja_origen': contenido['hoja_origen'],
            'filas_texto': contenido['filas_texto'], 'reglas': resultados,
            'totales_aut04': calcular_totales(registros),
            'l5_literal': {'valor': str(l5), 'formula': FORMULA_L5,
                           'lineas_origen': [n for n, _ in cargo], 'certificado': False},
            'certificado': False}


def pendiente(estado, **extra):
    return {'estado': estado, 'version': VERSION, 'reglas': [],
            'l5_literal': {'valor': None, 'certificado': False}, 'certificado': False, **extra}


def contrastar_totales(contenido, tipados):
    """Cross-check exact source lines against F1, including the signed G token.
    Do not assume a normalized total row corresponds to a different literal row.
    """
    por_linea = {}
    for t in tipados:
        n = t['linea_origen']
        if n in por_linea:
            raise ValueError('Total tipado duplicado')
        por_linea[n] = t
    esperadas = set()
    diferencias = []
    for r in contenido['registros']:
        linea = r['texto_original']; b = linea[:34].casefold(); n = r['linea_origen']
        if b not in {x.casefold() for x in (FAVOR, *CARGO)}:
            continue
        esperadas.add(n); t = por_linea.get(n)
        if t is None:
            diferencias.append({'linea': n, 'motivo': 'TOTAL_LITERAL_SIN_TIPADO'}); continue
        lado = 'A_FAVOR' if b == FAVOR.casefold() else 'A_CARGO'
        if t['lado'] != lado or t['motivo_codigo'] != ('TOTAL_CANJE_ENVIADO' if lado == 'A_FAVOR' else 'TOTAL_CANJE_RECIBIDO'):
            diferencias.append({'linea': n, 'motivo': 'IDENTIDAD_TIPADA_DISTINTA'})
        for campo, inicio, longitud, signo in [('valor_proceso',66,12,78),('valor_financiacion',88,12,100),('valor_fotocopias',110,12,122),('valor_red',132,12,144)]:
            v = _importe(linea,inicio,longitud,signo)
            try:
                d = Decimal(str(t[campo]))
                coincide = d.is_finite() and d == v
            except (ArithmeticError, ValueError, TypeError):
                coincide = False
            if not coincide:
                diferencias.append({'linea': n, 'campo': campo, 'motivo': 'IMPORTE_TIPADO_DISTINTO'})
    for n in sorted(set(por_linea)-esperadas):
        diferencias.append({'linea': n, 'motivo': 'TOTAL_TIPADO_SIN_LITERAL'})
    return diferencias


def control_l5(resultado, tipados):
    """Compare with the existing V67 single-control contract, same snapshot."""
    cargo = [t for t in tipados if t['lado'] == 'A_CARGO' and t['motivo_codigo'] == 'TOTAL_CANJE_RECIBIDO']
    literal = resultado['l5_literal']['valor']
    if len(cargo) != 1:
        return {'estado': 'V67_CONTROL_CARGO_NO_UNICO', 'valor_v67': None,
                'valor_literal': literal, 'controles': len(cargo), 'certificado': False}
    tipado = Decimal(str(cargo[0]['valor_red']))
    return {'estado': 'COINCIDE' if tipado == Decimal(literal) else 'DIFERENCIA_SIGNO_O_POBLACION',
            'valor_v67': str(tipado), 'valor_literal': literal,
            'certificado': False}


def _fuente(cur, jornada, *, bloquear=False):
    cur.execute('''SELECT a.id_archivo, a.ruta_archivo, a.checksum_sha256, a.fecha_contable,
                          a.correlation_id, i.id_jornada
        FROM public.con_insumo_esperado i
        JOIN public.con_archivo_carga a ON a.id_archivo=i.id_archivo AND a.tipo_archivo=i.tipo_insumo
        JOIN public.con_jornada j ON j.id_jornada=i.id_jornada
        JOIN public.con_insumo_archivo_version v ON v.id_insumo_esperado=i.id_insumo_esperado AND v.id_archivo=a.id_archivo
        WHERE i.id_jornada=%s AND i.tipo_insumo='CARTA_COMPENSACION' AND i.estado='PROCESADO'
        AND a.estado='PROCESADO' AND a.fecha_contable=j.fecha_contable AND v.estado_version='VIGENTE' '''
        + (' FOR UPDATE OF a,i,v' if bloquear else ''), (jornada,))
    filas = cur.fetchall()
    if len(filas) != 1:
        raise ValueError('Carta vigente de jornada no unica')
    return filas[0]


def _tipados(cur, fuente):
    cur.execute('''SELECT linea_origen, lado, motivo_codigo, valor_proceso, valor_financiacion,
                          valor_fotocopias, valor_red, fecha_contable, correlation_id
        FROM public.con_carta_compensacion_detalle WHERE id_archivo=%s AND seccion='CAI0224A'
        AND es_control AND motivo_codigo IN ('TOTAL_CANJE_ENVIADO','TOTAL_CANJE_RECIBIDO')
        ORDER BY linea_origen''', (fuente['id_archivo'],))
    filas = cur.fetchall()
    if any(f['fecha_contable'] != fuente['fecha_contable'] or f['correlation_id'] != fuente['correlation_id'] for f in filas):
        raise ValueError('Fecha o correlacion de totales distinta')
    return filas


def _snapshots(cur, fuente):
    cur.execute('''SELECT id_jornada, fecha_contable, checksum_archivo, correlation_id, contenido, huella, certificado
        FROM public.con_carta_monetaria_snapshot WHERE id_archivo=%s AND version_parser=%s''', (fuente['id_archivo'], VERSION))
    return cur.fetchall()


def _validar_snapshot(s, fuente):
    c = s['contenido']
    if (s['certificado'] is not False or s['id_jornada'] != fuente['id_jornada'] or
        s['fecha_contable'] != fuente['fecha_contable'] or s['correlation_id'] != fuente['correlation_id'] or
        str(s['checksum_archivo']).strip().lower() != str(fuente['checksum_sha256']).strip().lower() or
        c.get('sha256') != str(fuente['checksum_sha256']).strip().lower() or
        c.get('referencia') is not False or huella(c) != str(s['huella']).strip().lower()):
        raise ValueError('Snapshot INC021 inconsistente')
    return c


def leer(cur, jornada, archivo):
    """Use existing read-only transaction; no filesystem access."""
    if archivo is None:
        return pendiente('CARTA_NO_DISPONIBLE')
    cur.execute("SELECT to_regclass('public.con_carta_monetaria_snapshot') AS tabla")
    if not cur.fetchone()['tabla']:
        return pendiente('TABLA_SNAPSHOT_NO_DISPONIBLE')
    try:
        fuente = _fuente(cur, jornada)
        if fuente['id_archivo'] != archivo:
            return pendiente('CARTA_VIGENTE_DISTINTA')
        ss = _snapshots(cur, fuente)
        if len(ss) > 1:
            return pendiente('SNAPSHOT_LITERAL_NO_UNICO')
        if ss:
            c = _validar_snapshot(ss[0], fuente)
        else:
            import os
            if os.getenv('APP_ENV') != 'local':
                return pendiente('SNAPSHOT_LITERAL_PENDIENTE')
            from app.services.fase2.almacenamiento_monetario_fix03 import leer_carta_original
            try:
                c = extraer_bytes(leer_carta_original(fuente))
            except (OSError, ValueError) as exc:
                return pendiente('ORIGINAL_CARTA_NO_DISPONIBLE', motivo=type(exc).__name__)
        tipados = _tipados(cur, fuente)
        diferencias = contrastar_totales(c, tipados)
        if diferencias:
            return pendiente('TOTALES_F1_INCONSISTENTES', diferencias=diferencias)
        resultado = construir(c)
        if resultado['estado'] != 'CALCULADO_LITERAL_NO_HOMOLOGADO':
            return resultado
        return dict(resultado, control_l5=control_l5(resultado, tipados),
                    id_archivo=archivo, id_jornada=jornada,
                    fecha_contable=str(fuente['fecha_contable']))
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        return pendiente('EVIDENCIA_LITERAL_INVALIDA', motivo=str(exc))


def enriquecer(jornada, esperado, aplicar=False, huella_aprobada=None):
    """Explicit QA enrichment, immutable version, no automatic reprocessing."""
    from app.repositories.database import connection
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    with connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ' + (' READ ONLY' if not aplicar else ''))
            cur.execute('SELECT current_database() AS db')
            if cur.fetchone()['db'] != 'concilia_test':
                raise ValueError('Solo concilia_test')
            fuente = _fuente(cur, jornada)
            if aplicar:
                from app.services.bloqueo_jornada import bloquear_jornada_por_archivo, verificar_asociacion_jornada, verificar_jornada_modificable
                with conn.cursor() as bloqueo:
                    j = bloquear_jornada_por_archivo(bloqueo, fuente['id_archivo'])
                    if j != jornada:
                        raise ValueError('Jornada cambio')
                    verificar_asociacion_jornada(bloqueo, fuente['id_archivo'], j)
                    verificar_jornada_modificable(bloqueo, j)
                if _fuente(cur, jornada, bloquear=True) != fuente:
                    raise ValueError('Fuente cambio durante bloqueo')
            data = Path(fuente['ruta_archivo']).read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if sha != esperado.lower() or sha != str(fuente['checksum_sha256']).strip().lower():
                raise ValueError('SHA256 de Carta no coincide')
            c = extraer_bytes(data)
            resultado = construir(c)
            if resultado['estado'] != 'CALCULADO_LITERAL_NO_HOMOLOGADO':
                return resultado
            tipados = _tipados(cur, fuente)
            diferencias = contrastar_totales(c, tipados)
            if diferencias:
                return pendiente('TOTALES_F1_INCONSISTENTES', diferencias=diferencias)
            cur.execute('''SELECT array_agg(a.attname::text ORDER BY k.ord) AS columnas
                FROM pg_index x JOIN pg_class t ON t.oid=x.indrelid
                JOIN pg_namespace ns ON ns.oid=t.relnamespace
                CROSS JOIN LATERAL unnest(x.indkey::smallint[]) WITH ORDINALITY AS k(attnum,ord)
                JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.attnum
                WHERE ns.nspname='public' AND t.relname='con_carta_monetaria_snapshot'
                AND x.indisunique AND x.indisvalid AND x.indpred IS NULL
                AND x.indexprs IS NULL AND k.ord <= x.indnkeyatts
                GROUP BY x.indexrelid''')
            indices = [set(x['columnas']) for x in cur.fetchall()]
            if {'id_archivo', 'version_parser'} not in indices or {'id_archivo'} in indices:
                return pendiente('UNICIDAD_VERSION_SNAPSHOT_NO_ACREDITADA')
            ss = _snapshots(cur, fuente)
            if len(ss) > 1:
                raise ValueError('Snapshot INC021 duplicado')
            if ss and _validar_snapshot(ss[0], fuente) != c:
                raise ValueError('Snapshot previo diferente; no se sobrescribe')
            if aplicar and huella(c) != huella_aprobada:
                raise ValueError('Huella de prevalidacion no aprobada o distinta')
            if aplicar and not ss:
                cur.execute('''INSERT INTO public.con_carta_monetaria_snapshot
                    (id_archivo,id_jornada,fecha_contable,checksum_archivo,version_parser,correlation_id,contenido,huella)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (fuente['id_archivo'], jornada, fuente['fecha_contable'], sha, VERSION,
                     fuente['correlation_id'], Jsonb(c), huella(c)))
                ss = _snapshots(cur, fuente)
                if len(ss) != 1 or _validar_snapshot(ss[0], fuente) != c:
                    raise ValueError('Readback del snapshot no coincide')
            return dict(resultado, control_l5=control_l5(resultado, tipados),
                        id_archivo=fuente['id_archivo'], id_jornada=jornada,
                        fecha_contable=str(fuente['fecha_contable']), huella_snapshot=huella(c),
                        modo='APLICAR' if aplicar else 'PREVALIDAR', snapshot_existente=bool(ss))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--jornada', type=int, required=True)
    p.add_argument('--sha256', required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--prevalidar', action='store_true'); g.add_argument('--aplicar', action='store_true')
    p.add_argument('--salida', type=Path, required=True)
    p.add_argument('--huella', help='Huella de snapshot de la prevalidacion revisada')
    a = p.parse_args()
    if a.salida.exists() or not a.salida.parent.is_dir():
        p.error('Salida existente o directorio inexistente')
    if not re.fullmatch('[a-fA-F0-9]{64}', a.sha256) or a.jornada <= 0:
        p.error('Jornada o SHA invalido')
    if a.aplicar and not re.fullmatch('[a-f0-9]{64}', a.huella or ''):
        p.error('--aplicar requiere --huella de prevalidacion')
    r = enriquecer(a.jornada, a.sha256, a.aplicar, a.huella)
    a.salida.write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(r, indent=2, ensure_ascii=True))
    return 0 if r['estado'] == 'CALCULADO_LITERAL_NO_HOMOLOGADO' else 3


if __name__ == '__main__':
    raise SystemExit(main())
