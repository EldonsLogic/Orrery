"""The privacy gate on every model call of the agent runtime (OPR-026, ADR-0076 item 11).

`PrivacyModelPort` wraps the model port the runtime calls. Before each call it (1) refuses the call when the
tenant's market is unknown, missing, or gated with no recorded approval (Egypt until a PDPC transfer licence or an
in-region route is approved), and (2) masks identifier shapes in the user turn, every step's text and observations,
and every data item, which also carries the `pd` flag (free text is never cleared). The market comes from the host,
resolved from the verified tenant id. Refusal is `MarketRefused`; the loop fails the run closed and no call is made.
Defence in depth only: the gateway's region policy (partner's lane) remains the control on where a call goes."""
from __future__ import annotations

import dataclasses

from runtime.untrusted import sha

from . import policy as P
from .mask import mask

PD_FLAG = "pd"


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


def mask_item(item):
    """A data item with identifiers masked, the hash recomputed and the `pd` flag set."""
    text = mask(item.text)
    flags = tuple(item.flags) if PD_FLAG in item.flags else tuple(item.flags) + (PD_FLAG,)
    return dataclasses.replace(item, text=text, content_hash=sha(text), flags=flags)


def mask_request(request):
    steps = tuple(dataclasses.replace(s, text=mask(s.text), calls=tuple((c, mask(o)) for c, o in s.calls))
                  for s in request.steps)
    return dataclasses.replace(request, user_turn=mask(request.user_turn), steps=steps,
                               data=tuple(mask_item(d) for d in request.data))


class PrivacyModelPort:
    """ModelPort decorator. Bound to one tenant's market for one run; checks the market on every call."""

    def __init__(self, inner, market):
        self.inner, self.market = inner, market
        self.model_id = getattr(inner, "model_id", "unknown")
        self.prompt_version = getattr(inner, "prompt_version", "unversioned")
        if hasattr(inner, "tenant_id"):
            self.tenant_id = inner.tenant_id  # keep the loop's tenant-binding check working

    def complete(self, request):
        check_market(self.market)
        return self.inner.complete(mask_request(request))
