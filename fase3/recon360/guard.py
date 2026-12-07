from dataclasses import dataclass

FORBIDDEN_WRITE_ACTIONS = frozenset({
    'WRITE_FINANCIAL_AMOUNT',
    'POST_ACCOUNTING_ENTRY',
    'CERTIFY_RECONCILIATION',
    'CHANGE_ACTIVE_RULE',
})

@dataclass(frozen=True)
class ToolCall:
    tool: str
    action: str
    requested_by: str
    run_id: str

class AgentGuardError(RuntimeError):
    pass


def authorize(call: ToolCall) -> None:
    if call.action in FORBIDDEN_WRITE_ACTIONS:
        raise AgentGuardError(f'LLM action blocked: {call.action}')
    if call.tool.startswith('sql:') and call.action.startswith('WRITE'):
        raise AgentGuardError('SQL write blocked for agent layer')
