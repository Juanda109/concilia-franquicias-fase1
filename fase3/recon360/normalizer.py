from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from .read_adapter import SourceRecord


CAMPOS_CANJE = (
    "vl_total",
    "vl_interc",
    "vl_descue",
    "comision_op_exitosas",
    "tii_recibida_emisor_visa_op_rever_ventas",
)

FUENTES_HOST = frozenset(("HA22", "HA26", "HA32"))


@dataclass(frozen=True)
class NormalizedAmount:
    concept: str
    value: Decimal
    currency: Optional[str] = None
    nature: Optional[str] = None


@dataclass(frozen=True)
class NormalizedSourceRecord:
    journey_id: int
    file_id: int
    file_version: int
    source_type: str
    source_line: int
    accounting_date: date
    account: Optional[str]
    amounts: tuple[NormalizedAmount, ...]
    eligible_for_matching: bool = False


def _decimal_exacto(value, field):
    if value is None:
        return None

    if isinstance(value, (bool, float)):
        raise ValueError(f"{field}: tipo monetario no permitido")

    if not isinstance(value, Decimal):
        raise ValueError(f"{field}: se requiere Decimal persistido")

    if not value.is_finite():
        raise ValueError(f"{field}: importe no finito")

    return value


def normalize_source(record: SourceRecord) -> NormalizedSourceRecord:
    if type(record.journey_id) is not int or record.journey_id <= 0:
        raise ValueError("Jornada no autorizada")

    if type(record.version) is not int or record.version <= 0:
        raise ValueError("Version no autorizada")

    if type(record.file_id) is not int or record.file_id <= 0:
        raise ValueError("Archivo invalido")

    if type(record.source_line) is not int or record.source_line <= 0:
        raise ValueError("Linea de origen invalida")

    fields = record.fields

    if fields.get("id_archivo") != record.file_id:
        raise ValueError("Inconsistencia de archivo")

    if fields.get("linea_origen") != record.source_line:
        raise ValueError("Inconsistencia de linea")

    fecha = fields.get("fecha_contable")

    if type(fecha) is not date:
        raise ValueError("Fecha contable ausente o invalida")

    amounts = ()
    account = None

    if record.source_type in ("CAET", "CANT"):
        if fields.get("tipo_archivo") != record.source_type:
            raise ValueError("Tipo de canje incompatible")

        amounts = tuple(
            NormalizedAmount(
                concept=campo,
                value=valor,
            )
            for campo in CAMPOS_CANJE
            if (valor := _decimal_exacto(fields.get(campo), campo))
            is not None
        )

        cuenta = fields.get("cuenta")
        if cuenta is not None:
            if not isinstance(cuenta, str):
                raise ValueError("Cuenta invalida")
            account = cuenta

    elif record.source_type in FUENTES_HOST:
        if not isinstance(fields.get("campos_origen"), dict):
            raise ValueError("Campos Host invalidos")

        # La interpretacion monetaria Host queda pendiente
        # de verificar el contrato tipado persistido.

    else:
        raise ValueError("Fuente sin normalizador autorizado")

    return NormalizedSourceRecord(
        journey_id=record.journey_id,
        file_id=record.file_id,
        file_version=record.version,
        source_type=record.source_type,
        source_line=record.source_line,
        accounting_date=fecha,
        account=account,
        amounts=amounts,
        eligible_for_matching=False,
    )
