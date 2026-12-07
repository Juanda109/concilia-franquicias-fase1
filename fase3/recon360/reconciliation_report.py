"""F3-INC005: informe diagnostico determinista."""

from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json

from .reconciliation_service import DiagnosticRecord


def _serialize(value):
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Importe no finito")
        return str(value)

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    raise TypeError(
        f"Tipo no serializable: {type(value).__name__}"
    )


def build_report(records: list[DiagnosticRecord]) -> dict:
    rows = []

    for record in records:
        if record.certified:
            raise ValueError(
                "F3-INC005 no admite registros certificados"
            )

        payload = {
            "journey_id": record.journey_id,
            "source_type": record.source_type,
            "file_id": record.file_id,
            "file_version": record.file_version,
            "source_line": record.source_line,
            "status": record.status,
            "certified": False,
            "fields": record.fields,
        }

        raw = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            default=_serialize,
            allow_nan=False,
        )

        rows.append({
            "content_hash": sha256(
                raw.encode("utf-8")
            ).hexdigest(),
            "payload": json.loads(raw),
        })

    rows.sort(
        key=lambda row: (
            row["payload"]["journey_id"],
            row["payload"]["source_type"],
            row["payload"]["file_id"],
            row["payload"]["source_line"],
        )
    )

    return {
        "report_type": "RECON360_DIAGNOSTIC",
        "certified": False,
        "total_records": len(rows),
        "records": rows,
    }
