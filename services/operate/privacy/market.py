"""The Operate-side market check for AI on tenant data (OPR-026, ADR-0076 item 11). Pure; imports nothing from the
runtime, so the agent loop and the scheduler can import it without a cycle. `gate.py` re-exports both names."""
from __future__ import annotations

from . import policy as P


class MarketRefused(Exception):
    """No model call on this tenant's data. `reason` is closed: `market_unknown` or `market_not_approved`."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def check_market(market) -> None:
    """Raise MarketRefused unless a model call on this market's tenant data is allowed by Operate."""
    if not isinstance(market, str) or market not in P.KNOWN_MARKETS:
        raise MarketRefused("market_unknown")
    if market in P.GATED_MARKETS and not P.MARKET_APPROVALS.get(market):
        raise MarketRefused("market_not_approved")
