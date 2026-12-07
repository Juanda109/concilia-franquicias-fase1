from decimal import Decimal
from .models import Transaction, MatchResult, Discrepancy


def amount_difference(left: Decimal, right: Decimal) -> Decimal:
    return left - right


def within_tolerance(left: Decimal, right: Decimal, tolerance: Decimal) -> bool:
    return abs(amount_difference(left, right)) <= tolerance


def balance_zero(debits: list[Decimal], credits: list[Decimal]) -> bool:
    return sum(debits, Decimal('0')) - sum(credits, Decimal('0')) == Decimal('0')


def exact_match(left: Transaction, right: Transaction) -> MatchResult:
    ok = (
        left.currency == right.currency
        and left.amount == right.amount
        and left.nature != right.nature
        and (left.canonical_key is not None and left.canonical_key == right.canonical_key)
    )
    return MatchResult(left.id, right.id, 'EXACT', Decimal('1') if ok else Decimal('0'), ok, 'EXACT_KEY_AMOUNT_CURRENCY')


def suggested_match(score: Decimal, left_id: str, right_id: str) -> MatchResult:
    return MatchResult(left_id, right_id, 'SUGGESTED', score, False, 'AI_OR_HEURISTIC_REVIEW_REQUIRED')
