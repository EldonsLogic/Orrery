"""Owner decisions on the interview draft for the loopback demo host (WEB-062, ADR-0133). Synthetic data only.

One `Approvals` world per draft content: the quote and gap report are made once (so the digests the owner reads stay
the ones they decide on), the real DSC-009 `OwnerApproval` flow seals decisions in memory, and the real BPL-020
`BuildStateMachine` is its gate (draft to owner_approved, or nothing). The machine's later gates (team review, sandbox,
simulation, go-live) have ports that always refuse here: no service stands behind them on this host.

Both identity ports go through `DemoIdentity` (demo_identity.py): the claims they get are a `StepUp` value the host
builds for one request (the owner's verified session plus the single-use ticket minted for exactly that request);
`step_up_available` checks that ticket without spending it, and `resolve(..., step_up=True)` spends it."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field, replace

from . import _paths  # noqa: F401  # apphost has put services/discovery on the path

from build_state import BuildStateMachine, SignOffLedger  # noqa: E402
from build_state import Principal as MachinePrincipal  # noqa: E402
from gap_analysis import analyse  # noqa: E402
from owner_approval import OwnerApproval  # noqa: E402
from owner_approval import Principal as FlowPrincipal  # noqa: E402
from owner_approval import CONFIRMATIONS, DECISIONS, REASONS  # noqa: E402
from owner_approval.text import NOTE_LIMIT, note as clean_note  # noqa: E402
from validator import accepted  # noqa: E402
from validator.validate import validate  # noqa: E402

from .digests import content_digest, deciding  # noqa: E402
from .review import library, planned_quote  # noqa: E402
from .sector import needs  # noqa: E402
from .server import ENGINE_NAME  # noqa: E402

AUTHOR = "agt_demo_interview"  # the interview records the draft; an agent author can never pass a gate


@dataclass(frozen=True)
class StepUp:
    """The claims both identity ports receive for one request. Built by the host only, never from a request body."""
    access: object = field(repr=False)
    ticket: object = field(default=None, repr=False)
    target: str = ""
    digest: str = ""


_AUTHOR_CLAIMS = object()  # module-private: the draft's author for `create`, never reachable from a request


def request_digest(blueprint_id: str, body: dict) -> str:
    """SHA-256 of the exact decision the ticket is bound to (ADR-0047 F2)."""
    keys = ("decision", "reason", "note", "seenBlueprintDigest", "seenQuoteDigest", "confirmations")
    raw = json.dumps(["owner_approval.decide/v1", blueprint_id, [body.get(k) for k in keys]], ensure_ascii=False,
                     separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def refused_on_face(body: dict):
    """The error code of a request that is refused whatever the plan is, or None. A note naming the engine is refused
    here too: the review history would echo it (ADR-0016)."""
    decision, reason, note = body.get("decision"), body.get("reason"), body.get("note", "")
    if type(decision) is not str or decision not in DECISIONS or type(reason) is not str or reason not in REASONS[decision]:
        return "OA-001"
    if type(note) is not str or len(note) > NOTE_LIMIT * 4 or len(clean_note(note)) > NOTE_LIMIT \
            or ENGINE_NAME.search(note) or ENGINE_NAME.search(clean_note(note)):
        return "OA-001"
    confirmations = body.get("confirmations", ())
    if decision == "approve" and (type(confirmations) not in (list, tuple)
                                  or not all(type(c) is str for c in confirmations)
                                  or tuple(sorted(confirmations)) != CONFIRMATIONS):
        return "OA-014"
    if type(body.get("seenBlueprintDigest")) is not str or type(body.get("seenQuoteDigest")) is not str:
        return "OA-006"
    return None


def precheck(body: dict, view: dict):
    """The error code the flow would answer for this request on its face, or None. It runs before the step-up, so a
    refusable request does not use up the owner's code. The flow still repeats every check."""
    if refused := refused_on_face(body):
        return refused
    if body.get("seenBlueprintDigest") != view.get("blueprintDigest") or body.get("seenQuoteDigest") != view.get("quoteDigest"):
        return "OA-006"
    return None


class _Identity:
    def __init__(self, demo, cls):
        self._demo, self._cls = demo, cls

    def resolve(self, claims, *, step_up):
        if claims is _AUTHOR_CLAIMS and not step_up:
            return self._cls(subject=AUTHOR, kind="agent", realm="tenant", tenant_id=self._demo.tenant, roles=("author",),
                             step_up=False)
        if type(claims) is not StepUp or not self._demo.owner(claims.access):
            raise PermissionError("not the owner")
        if step_up:
            self._demo.redeem(claims.access, claims.ticket, claims.target, claims.digest)  # raises unless spent now
        return self._cls(subject=claims.access.subject, kind="human", realm="tenant", tenant_id=claims.access.tenant,
                         roles=("owner",), step_up=bool(step_up))

    def step_up_available(self, claims):
        return type(claims) is StepUp and self._demo.available(claims.access, claims.ticket, claims.target, claims.digest)


class _One:
    def __init__(self, value):
        self._value = value

    def load(self, tenant_id, blueprint_id):
        return self._value


class _Holds:
    def held(self, tenant_id, blueprint_id):
        return False  # the in-memory demo has no holds


class _Refuse:
    """Team review, simulations and the engine: no service stands behind these gates on this host, so they stay shut."""

    def __getattr__(self, name):
        def refuse(*args, **kwargs):
            raise PermissionError("not part of the demo")
        return refuse


class _Late:
    """The machine asks the flow (`verify`) and the flow asks the machine: built in either order."""
    target = None

    def verify(self, *args):
        return self.target.verify(*args)


def plan_errors(content) -> list:
    """The codes of the rules that the plan breaks. The gate refuses a plan with any of them. A decision reads the whole plan itself; that
    the schema accepted it is noted for the build that follows."""
    with accepted.remembered(read=False):
        return [i.code for i in validate(content).errors]


class Approvals:
    def __init__(self, blueprint: dict, demo, clock=None, known: bool = True):
        clock = clock or (lambda: int(time.time()))
        now = clock()
        self.blueprint, self.machine_tenant, self._state = blueprint, demo.tenant, None
        self.blueprint_id = blueprint["meta"]["id"]
        gap = analyse(blueprint, library(), "sandbox", needs(blueprint, known))
        quote = planned_quote(blueprint, gap, now)
        late = _Late()
        self.machine = BuildStateMachine(
            identity=_Identity(demo, MachinePrincipal), blueprints=_One(blueprint), validator=plan_errors, reviews=_Refuse(),
            simulations=_Refuse(), signoffs=SignOffLedger({"demo": secrets.token_bytes(32)}, "demo"), engine=_Refuse(),
            clock=clock, owner_approvals=late, integrity_keys={"demo": secrets.token_bytes(32)})
        self.flow = OwnerApproval(
            identity=_Identity(demo, FlowPrincipal), blueprints=_One(blueprint), quotes=_One(quote), gaps=_One(gap),
            holds=_Holds(), gate=self.machine, content_digest=content_digest, clock=clock,
            integrity_keys={"demo": secrets.token_bytes(32)}, ephemeral=True)
        late.target = self.flow
        self.machine.create(_AUTHOR_CLAIMS, tenant_id=demo.tenant, blueprint_id=self.blueprint_id)

    def review(self, claims: StepUp) -> dict:
        return self.flow.review(claims, tenant_id=claims.access.tenant, blueprint_id=self.blueprint_id)

    def state(self) -> str:
        """What the flow's own record says of exactly this plan: awaiting, approved, rejected, changes_requested ... The plan and the quote
        of this world never change, and only `decide` adds to the record: a page takes what was read after the last decision, and a
        decision always reads the record itself."""
        if self._state is None or deciding():
            self._state = self.flow.status(self.machine_tenant, self.blueprint_id)["state"]
        return self._state

    def approved(self) -> bool:
        return self.state() == "approved"

    def decide(self, claims: StepUp, body: dict) -> dict:
        try:
            return self.flow.decide(
                claims, tenant_id=claims.access.tenant, blueprint_id=self.blueprint_id, decision=body.get("decision"),
                reason=body.get("reason"), note=body.get("note", ""), seen_blueprint_digest=body.get("seenBlueprintDigest"),
                seen_quote_digest=body.get("seenQuoteDigest"), confirmations=body.get("confirmations", ()))
        finally:
            self._state = None  # however it ended


def with_ticket(claims: StepUp, ticket: str) -> StepUp:
    return replace(claims, ticket=ticket)
