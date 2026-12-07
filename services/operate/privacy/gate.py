"""The privacy gate on every model call of the agent runtime (OPR-026, ADR-0076 item 11).

`PrivacyModelPort` wraps the model port the runtime calls. Before each call it (1) refuses the call when the
tenant's market is unknown, missing, or gated with no recorded approval (Egypt until a PDPC transfer licence,
UNVERIFIED as the required instrument, or an in-region route is approved), and (2) masks identifier shapes in the
user turn, every step's text, tool-call arguments and observations, and every data item not already marked
`pd_masked`, which then carries the `pd` flag (free text is never cleared).
The market comes from the host, resolved from the verified tenant id. Refusal is `MarketRefused` (privacy/market.py);
no call is made and the loop stops with `ai_unavailable_market`, shown to the owner as a plain message.
Defence in depth only: the gateway's region policy (partner's lane) remains the control on where a call goes."""
from __future__ import annotations

import dataclasses

from runtime.untrusted import sha

from .market import MarketRefused, check_market  # noqa: F401  (re-exported)
from .mask import mask, mask_value

PD_FLAG = "pd"
MASKED_FLAG = "pd_masked"  # set only by Operate code that masked the item itself (the loop, mask_item)


def mask_item(item):
    """A data item with identifiers masked, the hash recomputed and the `pd` and `pd_masked` flags set. An item
    already marked `pd_masked` was masked where it was made (the loop masks tool results leaf by leaf, keeping numbers
    and keys) and is kept, so its amounts are not masked a second time as JSON text. A `pd` flag alone is no marker."""
    if MASKED_FLAG in item.flags:
        return item
    text = mask(item.text)
    flags = tuple(item.flags) + tuple(f for f in (PD_FLAG, MASKED_FLAG) if f not in item.flags)
    return dataclasses.replace(item, text=text, content_hash=sha(text), flags=flags)


def mask_request(request):
    steps = tuple(dataclasses.replace(s, text=mask(s.text), calls=tuple(
        (dataclasses.replace(c, arguments=mask_value(c.arguments)), mask(o)) for c, o in s.calls))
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
