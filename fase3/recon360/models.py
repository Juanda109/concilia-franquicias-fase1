from dataclasses import dataclass
from decimal import Decimal
from datetime import date
from typing import Optional

@dataclass(frozen=True)
class Transaction:
    id: str
    account: Optional[str]
    amount: Decimal
    currency: str
    value_date: Optional[date]
    nature: str
    canonical_key: Optional[str] = None

@dataclass(frozen=True)
class MatchResult:
    left_id: str
    right_id: str
    match_type: str
    score: Decimal
    confirmed: bool
    reason: str

@dataclass(frozen=True)
class Discrepancy:
    code: str
    amount_diff: Decimal
    severity: str
    confirmed: bool
