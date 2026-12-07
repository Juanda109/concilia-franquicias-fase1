from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import json

@dataclass(frozen=True)
class TraceEvent:
    run_id: str
    event_type: str
    actor: str
    payload: dict
    payload_hash: str
    created_at: str


def make_event(run_id: str, event_type: str, actor: str, payload: dict) -> TraceEvent:
    raw=json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    digest=hashlib.sha256(raw).hexdigest()
    return TraceEvent(run_id,event_type,actor,payload,digest,datetime.now(timezone.utc).isoformat())
