from decimal import Decimal
from datetime import date
import pytest
from recon360.models import Transaction
from recon360.deterministic import amount_difference, within_tolerance, balance_zero, exact_match
from recon360.guard import ToolCall, AgentGuardError, authorize


def tx(i, amt, nature, key='K1'):
    return Transaction(i, '100', Decimal(amt), 'COP', date(2026,11,19), nature, key)


def test_exact_match():
    r=exact_match(tx('A','100.00','D'), tx('B','100.00','C'))
    assert r.confirmed is True


def test_tolerance():
    assert within_tolerance(Decimal('100.00'), Decimal('100.01'), Decimal('0.01'))
    assert not within_tolerance(Decimal('100.00'), Decimal('100.02'), Decimal('0.01'))


def test_balance_zero():
    assert balance_zero([Decimal('100')],[Decimal('40'),Decimal('60')])


def test_agent_write_blocked():
    with pytest.raises(AgentGuardError):
        authorize(ToolCall('sql:core','POST_ACCOUNTING_ENTRY','AGENT-OMNIMASTER-360','RUN-1'))
