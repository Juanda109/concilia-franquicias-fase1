from datetime import date
from pathlib import Path
from app.parsers.base import Parser
from app.parsers._tarjeta import enmascarar_campo_tarjeta
from app.ingestion.result import IngestionResult
FIELDS = [('TIPO_MOVIMIENTO', 1, 2), ('BIN_FUENTE', 3, 6), ('BIN_DESTINO', 9, 6), ('FECHA_DEL_CANJE', 15, 6), ('NUMERO_DEL_LOTE', 21, 3), ('NUMERO_DEL_REGISTRO', 24, 6), ('BIN_RECEPTOR', 30, 6), ('FECHA_CONTABILIZACION', 36, 6), ('NUMERO_SECUENCIA', 42, 9), ('DIGITO_CHEQUEO', 51, 1), ('COD_OFICINA', 52, 4), ('NO_TARJETA', 56, 19), ('NO_COMPROBANTE', 75, 4), ('FECHA_COMPROBANTE', 79, 6), ('COD_COMERCIO', 85, 10), ('PORCENTAJE_DESCUENTO', 95, 4), ('COD_AUTORIZACION', 99, 6), ('VALOR_COMPRA', 105, 9), ('VALOR_PROPINA', 114, 9), ('VALOR_TOTAL', 123, 9), ('VALOR_DESCUENTO', 132, 9), ('VALOR_INTERCAMBIO', 141, 9), ('PLAZO', 150, 2), ('MOTIVO_COBRO', 152, 2), ('TX_ANTERIOR', 154, 2), ('CAPTURA', 156, 1), ('FECHA_DE_DEPOSITO', 157, 6), ('CUENTA_DE_DEPOSITO', 163, 18), ('NUMERO_DE_TERMINAL', 181, 5), ('CODIGO_ALTERNO', 186, 10), ('TIPO_DE_RED', 196, 1), ('IDENTIFICADOR_RED_ADQUIRENTE', 197, 1), ('COD_DE_ERROR', 198, 2), ('IDENTIFICADOR_REG_INCONSISTENTE', 200, 1), ('VALOR_DEL_IVA_VLOR_TRANSF', 201, 9), ('VLOR_RETENCION_COMPRA', 210, 9), ('VLOR_RETENCION_IVA', 219, 9), ('VALOR_DEPOSITO_NETO', 228, 9), ('VALOR_ICA', 237, 9), ('VALOR_INTERCAMBIO_2', 246, 9), ('VALOR_IVA_A_RETORNAR', 255, 9), ('INDICADOR_MO_TO_O_COMERCIO_ELECTRO', 264, 1), ('INDICADOR_CASH_BACK', 265, 3), ('ESPACIOS', 268, 15)]
def cut(line, start, length): return line[start - 1:start - 1 + length]


# Columnas NUMERIC(24,4) en el DDL (13_con_deposito_resultado.sql): quedan en
# blanco (espacios) cuando el movimiento no aplica ese valor, y tras el strip()
# llegan como "" — Postgres no castea "" a NUMERIC, hay que mandar NULL.
NUMERIC_FIELDS = ["VALOR_COMPRA", "VALOR_PROPINA", "VALOR_TOTAL", "VALOR_DESCUENTO", "VALOR_INTERCAMBIO", "VALOR_DEL_IVA_VLOR_TRANSF", "VALOR_DEPOSITO_NETO", "VALOR_ICA", "VALOR_INTERCAMBIO_2", "VALOR_IVA_A_RETORNAR"]


def _fecha_comprobante(v):
    """FECHA_COMPROBANTE es la única columna de este insumo tipada DATE en el DDL
    (las demás FECHA_* quedan como VARCHAR); "000000" u otras fechas inválidas se
    usan como sentinela de "sin fecha" en el archivo origen y deben ir como NULL,
    no como string crudo, o Postgres rechaza el INSERT completo."""
    if not v or len(v) != 6 or not v.isdigit():
        return None
    try:
        return date(2000 + int(v[0:2]), int(v[2:4]), int(v[4:6])).isoformat()
    except ValueError:
        return None


def _num(v):
    if not v:
        return 0
    try:
        return int(v)
    except ValueError:
        return 0


def _tasa_intercambio(row):
    """DEPO-F1-001 regla 5 / columna derivada TASA_DE_INTERCAMBIO (matriz de
    mapeo): TIPO_MOVIMIENTO='26' invierte el signo, el resto no."""
    diff = _num(row["VALOR_TOTAL"]) - _num(row["VALOR_INTERCAMBIO_2"])
    return -diff if row["TIPO_MOVIMIENTO"] == "26" else diff


INDICADORES_CNB = frozenset({"010", "011", "012", "110", "111", "112"})
# Hoja "bines amex" de ESTRUCTURA DEPOSITOS_CREDIBANCO_OK.xlsx.
BINES_AMEX_NACIONAL = frozenset({377813, 377814, 377815, 377816, 377843, 377844, 377845, 377847})


def _amex_nacional(linea):
    """Columna "amex nacional" de la hoja Revision campos:
    =IF(AND(MID(A,59,1)="0",MID(A,60,1)="3"),
        IF(ISNA(VLOOKUP(MID(A,60,6)*1,'bines amex'!A:A,1,0)),"AMEX INTERNACIONAL","AMEX NACIONAL"),"")"""
    if linea[58:59] != "0" or linea[59:60] != "3":
        return ""
    bin_txt = linea[59:65]
    # MID(...)*1 no numerico da #VALUE!, e ISNA(#VALUE!) es FALSO en Excel.
    if not bin_txt.isdigit():
        return "AMEX NACIONAL"
    return "AMEX NACIONAL" if int(bin_txt) in BINES_AMEX_NACIONAL else "AMEX INTERNACIONAL"


def _persiste(row):
    """DEPO-F1-001 — filtro de persistencia, en el orden de la especificacion
    integral (seccion 3.1)."""
    if row["TIPO_MOVIMIENTO"] == "05":
        return False                       # regla 1
    if row["TIPO_MOVIMIENTO"] in ("02", "06", "26", "42"):
        return True      # regla 2
    if row["INDICADOR_CASH_BACK"] in INDICADORES_CNB:
        return True        # regla 3
    if row["AMEX_NACIONAL"] == "AMEX INTERNACIONAL":
        return True           # regla 4
    if row["TASA_DE_INTERCAMBIO"] != 0:
        return True                        # regla 5
    return False


class DEPOParser(Parser):
    tipo_insumo = "DEPO"
    version = "2"  # 2: NO_TARJETA enmascarada (BIN + 4 ultimos)

    def parse(self, source: Path):
        r = IngestionResult(self.tipo_insumo)
        descartados = 0
        for n, line in enumerate(source.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            if not line:
                continue
            padded = line.ljust(282)
            row = {name: cut(padded, st, ln).strip() for name, st, ln in FIELDS}
            row["numero_linea"] = n
            row["_longitud_fisica"] = len(line)
            row["FECHA_COMPROBANTE"] = _fecha_comprobante(row["FECHA_COMPROBANTE"])
            for f in NUMERIC_FIELDS:
                if row[f] == "":
                    row[f] = None
            row["TASA_DE_INTERCAMBIO"] = _tasa_intercambio(row)
            row["AMEX_NACIONAL"] = _amex_nacional(padded)
            # PCI DSS: AMEX_NACIONAL ya leyo el BIN de la linea; se persiste solo BIN + 4 ultimos.
            row["NO_TARJETA"] = enmascarar_campo_tarjeta(row["NO_TARJETA"])
            if _persiste(row):
                r.records.append(row)
            else:
                descartados += 1
        r.controls.append({"codigo": "TOTAL_REGISTROS", "obtenido": len(r.records)})
        r.controls.append({"codigo": "DESCARTADOS_FILTRO_PERSISTENCIA", "obtenido": descartados})
        return r
