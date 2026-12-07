from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json

from .unified_movement import UnifiedMovement


def _serializar(valor):
    if isinstance(valor, Decimal):
        if not valor.is_finite():
            raise ValueError("Decimal no finito")
        return str(valor)

    if isinstance(valor, (date, datetime)):
        return valor.isoformat()

    raise TypeError(
        f"Tipo no serializable: {type(valor).__name__}"
    )


def evidencia_movimiento(
    movimiento: UnifiedMovement,
) -> dict:

    contenido = asdict(movimiento)

    serializado = json.dumps(
        contenido,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=_serializar,
        allow_nan=False,
    )

    digest = hashlib.sha256(
        serializado.encode("utf-8")
    ).hexdigest()

    return {
        "movement_id": movimiento.movement_id,
        "content_hash": digest,
        "payload": json.loads(serializado),
    }
