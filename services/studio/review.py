"""Read-only owner review of the interview draft for the loopback demo host (WEB-062): the DSC-009 view over the draft,
the DSC-006 gap report against the studio's sample component library and a DSC-008 quote that holds only our planned
price (planned_price.json). There is no decision here: no step-up, no signer, nothing stored."""
from __future__ import annotations

import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from . import _paths as P  # apphost has put services/discovery on the path

from build_state.canon import content_digest  # noqa: E402
from gap_analysis import analyse  # noqa: E402
from owner_approval import OwnerApproval, Principal  # noqa: E402
from quote import generate_quote  # noqa: E402
from quote.pricebook import digest, load_price_book  # noqa: E402
from registry import Registry  # noqa: E402

from .sector import needs  # noqa: E402

# the one price the screen shows, "AED 2,000 a month, planned", in every country: the owner's decision is bound to a
# quote of exactly this, so no amount the owner cannot see is ever sealed
PLANNED = load_price_book(Path(__file__).with_name("planned_price.json"))
PLANNED_DIGEST = digest(PLANNED)


class _Identity:
    """The caller the demo host already authenticated, for reading only: a step-up is never available."""

    def resolve(self, claims, *, step_up):
        if step_up:
            raise PermissionError("the demo has no step-up")
        return Principal(subject=claims.subject, kind="human", realm="tenant", tenant_id=claims.tenant_id,
                         roles=tuple(claims.role_ids), step_up=False)

    def step_up_available(self, claims):
        return False


class _One:
    def __init__(self, value):
        self._value = value

    def load(self, tenant_id, blueprint_id):
        return self._value


class _Holds:
    def held(self, tenant_id, blueprint_id):
        return False  # the in-memory demo has no holds


class _DraftGate:
    """No build exists for the demo draft, so it is in `draft`. It has no approve or roll back."""

    def __init__(self, digest):
        self._digest = digest

    def status(self, tenant_id, blueprint_id):
        return {"state": "draft", "contentDigest": self._digest, "contentChanged": False, "owner": None,
                "rollbacks": 0, "pending": None, "recovery": None}


def library() -> Registry:
    """The sample components plus the report components of the real library, admitted by the registry's own checks: a
    manifest it refuses covers nothing."""
    files = [f for folder in (P.REGISTRY_DIR, P.REPORTS_DIR) for f in sorted(folder.glob("*.json"))]
    return Registry.from_manifests([json.loads(f.read_text(encoding="utf-8")) for f in files])


def for_screen(view: dict, blueprint: dict) -> dict:
    """The view with the company's currency for the limits it lists, and with the quote's table replaced by our planned price in words, the same price the quote holds."""
    return {**view, "currency": blueprint["company"]["locale"].get("currency"), "sections": [{"id": "cost", "labelKey": s["labelKey"], "plannedKey": "oa.cost.planned"}
                                 if s["id"] == "cost" else s for s in view["sections"]]}


def owner_view(blueprint: dict, principal, known: bool = True) -> dict:
    now = int(time.time())
    gap = analyse(blueprint, library(), "sandbox", needs(blueprint, known))
    quote = generate_quote(blueprint, gap, PLANNED, now=datetime.fromtimestamp(now, timezone.utc))
    service = OwnerApproval(
        identity=_Identity(), blueprints=_One(blueprint), quotes=_One(quote), gaps=_One(gap), holds=_Holds(),
        gate=_DraftGate(content_digest(blueprint)), content_digest=content_digest, clock=lambda: now,
        # the decision log is empty and stays empty; the throwaway key only lets it be read
        integrity_keys={"demo-read": secrets.token_bytes(32)}, ephemeral=True)
    view = service.review(principal, tenant_id=principal.tenant_id, blueprint_id=blueprint["meta"]["id"])
    view["canDecide"] = False
    for option in view["decisions"]:
        option["allowed"] = False
    return view
