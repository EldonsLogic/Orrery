"""Read-only owner review of the interview draft for the loopback demo host (WEB-062): the DSC-009 view over the draft,
the DSC-006 gap report against `library()` and a DSC-008 quote that holds only our planned price (planned_price.json).
There is no decision here: no step-up, no signer, nothing stored."""
from __future__ import annotations

import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from . import _paths as P  # apphost has put services/discovery on the path

from gap_analysis import analyse  # noqa: E402
from owner_approval import OwnerApproval, Principal  # noqa: E402
from quote import generate_quote  # noqa: E402
from quote.pricebook import digest, load_price_book  # noqa: E402
from registry import Registry  # noqa: E402

from .digests import content_digest  # noqa: E402
from .sector import needs  # noqa: E402
from .sample_parts import sample_parts  # noqa: E402

# The one planned price a month, before VAT, the same in every country. The owner's decision is bound to a quote of exactly this,
# and the screen shows it in words (`ownerApproval.cost.planned`), so no amount the owner cannot see is ever sealed.
PLANNED = load_price_book(Path(__file__).with_name("planned_price.json"))
_LABELS = json.loads(Path(__file__).with_name("apphost_labels.json").read_text(encoding="utf-8"))
BEFORE_VAT = {lang: words["price_before_vat"] for lang, words in _LABELS.items()}
NOT_FINAL = {lang: words["price_planned"] for lang, words in _LABELS.items()}
PLANNED_DIGEST = digest({"price": PLANNED, "words": [BEFORE_VAT, NOT_FINAL]})  # an approval kept over a restart holds for this price in these words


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


def _parts(*folders) -> Registry:
    files = [f for folder in folders for f in sorted(folder.glob("*.json"))]
    return Registry.from_manifests([json.loads(f.read_text(encoding="utf-8")) for f in files])


def library() -> Registry:
    """The sample components and the library's report components, admitted by the registry's own checks: a manifest it refuses
    covers nothing."""
    return _parts(P.REGISTRY_DIR, P.REPORTS_DIR)


def coverage(blueprint: dict, known: bool = True) -> dict:
    """The gap report of a plan. For a tax need only our own parts count, never a sample (ADR-0174)."""
    return analyse(blueprint, library(), "sandbox", needs(blueprint, known), tax_library=_parts(P.REPORTS_DIR))


def planned_quote(blueprint: dict, gap: dict, now: int) -> dict:
    """The quote with our planned price, in the words of the page: before VAT (the service calls a rate of 0 "no VAT applies", which
    nobody has decided), planned and not a final offer (its warning says "not for a customer"). The amounts, the codes and the
    status stay as the service wrote them, and the fingerprint covers the new words."""
    quote = generate_quote(blueprint, gap, PLANNED, now=datetime.fromtimestamp(now, timezone.utc))
    body = {k: v for k, v in quote.items() if k not in ("quote_id", "digest")}
    for part in body["totals"].values():
        part["tax"].update(label_key="quote.tax.before_vat", params={}, labels=BEFORE_VAT)
    for warning in body["warnings"]:
        if warning["key"] == "quote.warning.placeholder_prices":
            warning["labels"] = NOT_FINAL
    sealed = digest(body)
    return {**body, "quote_id": "QTE-" + sealed[:16].upper(), "digest": sealed}


def for_screen(view: dict, blueprint: dict) -> dict:
    """The view with the company's currency for the limits it lists, the parts that are only samples, and with the quote's table
    replaced by the planned price in words, the same price the quote holds."""
    planned = [{"id": "cost", "labelKey": s["labelKey"], "plannedKey": "oa.cost.planned"} if s["id"] == "cost" else s for s in view["sections"]]
    return {**view, "currency": blueprint["company"]["locale"].get("currency"), "samples": sample_parts(blueprint), "sections": planned}


def owner_view(blueprint: dict, principal, known: bool = True) -> dict:
    now = int(time.time())
    gap = coverage(blueprint, known)
    quote = planned_quote(blueprint, gap, now)
    service = OwnerApproval(
        identity=_Identity(), blueprints=_One(blueprint), quotes=_One(quote), gaps=_One(gap), holds=_Holds(),
        gate=_DraftGate(content_digest(blueprint)), content_digest=content_digest, clock=lambda: now,
        # the decision log is empty and stays empty; the throwaway key only lets it be read
        integrity_keys={"demo-read": secrets.token_bytes(32)}, ephemeral=True, mask_notes=True)
    view = service.review(principal, tenant_id=principal.tenant_id, blueprint_id=blueprint["meta"]["id"])
    view["canDecide"] = False
    for option in view["decisions"]:
        option["allowed"] = False
    return view
