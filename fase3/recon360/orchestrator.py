from .deterministic import exact_match, amount_difference, balance_zero
from .guard import authorize, ToolCall
from .trace import make_event

class ReconMaster:
    """Skeleton F3: orchestrates deterministic steps and AI-safe investigation hooks.

    It deliberately has no write access to financial systems.
    """
    def reconcile_pair(self, left, right):
        result = exact_match(left, right)
        event = make_event('RUN-LOCAL', 'MATCH_RESULT', 'RECONMASTER', {'match': result.__dict__})
        return result, event

    def investigate(self, run_id, discrepancy):
        authorize(ToolCall(tool='recon:investigate', action='READ_ONLY_INVESTIGATION', requested_by='AGENT-OMNIMASTER-360', run_id=run_id))
        return make_event(run_id, 'AI_INVESTIGATION_REQUESTED', 'AGENT-OMNIMASTER-360', discrepancy)
