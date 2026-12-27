"""QA-009: end-to-end rehearsal, discovery to a simulated Blueprint to live, on synthetic data.

Offline and deterministic: no network, no model, no real engine. Every service is the real code; only the ports are
fakes (identity, review queue, the engine adapter fake, the simulated tenant). Chain, each hand-off asserted:

  interview -> answers -> Blueprint draft -> gap report and quote -> sealed owner approval (DSC-009)
  -> build state machine (BPL-020, real gates) -> team review -> compile + apply in a fake sandbox -> simulated month
  -> sign-off -> cutover -> go live (compile for production + apply on a second fake site). The simulated month
  contains the golden-path sale (before go-live; no sales-order step, the simulator has none).

Expected numbers are copied from docs/specs/golden-path-trading-sale.md (section 5); nothing here computes tax or
ledger maths. What is a stand-in is listed in the QA-009 log, not hidden here.
"""
import copy
import datetime as dt
from decimal import Decimal
import hashlib
import hmac
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for sub in ("services/blueprint", "services/blueprint/tests/simulator", "services/blueprint/tests/build_state",
            "services/blueprint/tests/compiler", "services/discovery", "services/discovery/templates", "services/operate", "services/blueprint/events"):
    if os.path.join(REPO, sub) not in sys.path:
        sys.path.insert(0, os.path.join(REPO, sub))

import adapter.fake as adapter_fake  # noqa: E402
import bs_support as bs  # noqa: E402
import cmp_helpers as cmp  # noqa: E402
import owner_approval as oa  # noqa: E402
from adapter import testkit  # noqa: E402
from adapter.harness import FakeHarness  # noqa: E402
from build_state import BuildStateError, BuildStateMachine, SignOffLedger, content_digest  # noqa: E402
from compiler import compile_blueprint  # noqa: E402
from gap_analysis import analyse  # noqa: E402
from instantiate import instantiate  # noqa: E402
from interview import Interviewer, load_catalog  # noqa: E402
from quote import default_price_book, generate_quote  # noqa: E402
from simulator import review, signoff  # noqa: E402
from simulator.money import minor_to_str  # noqa: E402
from toolapi.generate import generate_tool_api  # noqa: E402
from toolapi.publish import Publisher  # noqa: E402
from toolapi.releases import PlanRefused, Releases, ReleaseStore  # noqa: E402
from validator.report import ValidationContext  # noqa: E402
from validator.validate import validate  # noqa: E402

from evals.harness import sim_accuracy as sa  # noqa: E402

NOW = dt.datetime(2026, 11, 22, 9, 0, tzinfo=dt.timezone.utc)
T = bs.T
KEYS = {"k1": b"r" * 32}
CONFIRM = ["gaps", "quote", "summary"]
# Golden path (spec section 5): 10 pieces sold at 15.00 out of 100 opened at cost 10.00; no tax on this path.
# The generated Tool API carries no unit cost on a purchase receipt and its delivery note needs a sales order, so the
# stock legs (and the 900.00 stock value) are not replayable through it: opening stock is an opening balance at cutover
# (`opening_balances` check) and the month replays the sale only. Listed as open in the QA-009 log.
GOLDEN_ROWS = [
    sa._r(1, "sales_invoice", "SI-1", "2026-03-02", "invoice", party="CUST-001", item="ITEM-001", qty="10", unit_price="15.00",
          vat="0", tax_code="ZERO", due_date="2026-03-31"),
]
GOLDEN_EXPECTED = {"sales_net": 15000, "vat_output": 0, "receivables_not_due": 15000}   # minor units
MAPPING_FIXTURE = os.path.join(REPO, "evals/tests/fixtures/engine-mapping-interview-template.json")


def mapping_fixture():
    """The compiler mapping that matches the interview template (the shared golden-path mapping names three ZATCA
    invoice fields the template does not carry). A test fixture: contracts/ is not edited."""
    with open(MAPPING_FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def replay_mapping(tool_set):
    """The simulator's replay mapping, read off the generated tool set: required single-value fields (branch,
    warehouse) become constants; the invoice posts through its `submit_invoice` transition."""
    props = next(t for t in tool_set["tools"] if t["name"] == "sales_invoice.create")["input_schema"]["properties"]
    return {"sales_invoice": {"entity": "sales_invoice", "lines": "lines", "post": {"transition": "submit_invoice"},
                              "constants": {"branch": props["branch"]["enum"][0]},
                              "header": {"party": "customer", "date": "invoice_date"},
                              "line": {"item": "item", "qty": "quantity", "unit_price": "unit_price"}}}


class RealValidator:
    """The Blueprint validator the machine runs at the owner gate: real rules, fixture registry (what the host wires)."""
    def __init__(self):
        reg = {}
        for m in cmp.manifests() + report_library():
            reg.setdefault(m["id"], []).append(m)
        self.ctx = ValidationContext(registry=reg)

    def __call__(self, content):
        return [str(i) for i in validate(content, self.ctx).errors]


class NamePort:
    """Scripted extraction port for the interview: only the company name needs it, the rest parses deterministically."""
    def extract(self, request):
        return {"values": {"name_ar": "شركة اختبار للتجارة", "name_en": "Sample Trading Co."}, "confidence": 0.95}


class Ident:
    """One session table for both services; each wants its own Principal class (the packages share no code, Q-432)."""
    def __init__(self, cls=None):
        self.base, self.cls = bs.Identity(), cls

    def resolve(self, claims, *, step_up):
        p = self.base.resolve(claims, step_up=step_up)
        return p if self.cls is None else self.cls(p.subject, p.kind, p.realm, p.tenant_id, p.roles, p.step_up)

    def step_up_available(self, claims):
        """Non-consuming step-up check (Q-544): the real service answers a bool; the rehearsal session always has one."""
        return True


class Store:
    def __init__(self, v):
        self.v = v

    def load(self, t, bp):
        return copy.deepcopy(self.v)


class NoHolds:
    def held(self, t, bp):
        return False


def compile_inputs(content, kind):
    """The same inputs for both sides: the tool set is checked with exactly the artifact the engine port applies. A production
    compile needs the certified registry and a verified mapping (synthetic); a sandbox takes the draft."""
    if kind == "sandbox":
        return {"registry": cmp.registry(cmp.manifests() + report_library()), "engine_mapping": mapping_fixture()}
    mapping = cmp.resolve_golden_item(mapping_fixture())   # production refuses the dated rigid-target exception (BPL-062)
    mapping["status"] = "verified"   # synthetic, as cmp.production_inputs does; the real mapping stays draft until the bench run
    mapping["engine"]["versionSet"] = content["meta"]["engineTarget"]["versionSet"]
    return {"registry": cmp.registry([cmp.certify(m) for m in cmp.manifests() + report_library()]), "engine_mapping": mapping}


class KeyService:
    """Stand-in for the key service (ADR-0038): one key, made per run."""
    def __init__(self):
        self._key = os.urandom(32)

    def sign(self, key_id, payload):
        return hmac.new(self._key, key_id.encode() + payload, hashlib.sha256).digest()

    def verify(self, key_id, payload, signature):
        return hmac.compare_digest(self.sign(key_id, payload), signature)


class EnginePort:
    """The machine's engine port over the compiler and the adapter fake: compile what the host holds (never what the
    caller sends), apply to one fake site per kind, answer only confirmed or failed. It applies only the artifact that the
    tool set was checked with (OPR-021)."""
    SITES = {"sandbox": ("t_rehearsal_sbx", "sandbox"), "live": ("t_rehearsal_live", "production")}

    def __init__(self, blueprints, bp_id):
        # Not make_harness(): ADAPTER_HARNESS must not switch it. require_binding: the live site refuses a pre-binding
        # artifact (ADP-C-075, ADR-0106), so the production compile must reach it bound.
        self.blueprints, self.bp_id = blueprints, bp_id
        self.h = FakeHarness(adapter_fake.FakeAdapter(require_binding=True))
        self.calls, self.artifacts, self.sites = [], {}, set()

    def apply(self, t, kind, key, digest, artifact_hash):
        self.calls.append((kind, key, digest))
        content = self.blueprints.load(t, self.bp_id)
        if content_digest(content) != digest:
            return "failed"
        site, klass = self.SITES[kind]
        res = compile_blueprint(content, **compile_inputs(content, kind), environment=klass)
        if not res.ok or res.artifact["integrity"]["contentHash"] != artifact_hash:
            return "failed"
        if site not in self.sites:
            assert testkit.provision(self.h, tenant=site, site_class=klass, blueprint_id=self.bp_id, target=res.artifact["engineTarget"])["ok"]
            self.sites.add(site)
        out = testkit.apply_artifact(self.h, res.artifact, tenant=site)
        self.artifacts[kind] = res.artifact
        return "confirmed" if out["ok"] and out["result"]["status"] == "applied" else "failed"

    def status(self, t, key):
        return "unknown"


REPORT_LIBRARY = os.path.join(REPO, "services/blueprint/library/reports")   # BPL-073: the template's six report components
# DSC-020 (Q-340): a Blueprint with roles and approvals needs a component providing these platform capability ids; the
# fixture registry has none yet, so in this rehearsal they are uncovered unless the synthetic stub claims them.
FIXTURE_UNPROVIDED_PLATFORM = ("platform.roles", "platform.approvals")


def report_library():
    out = []
    for name in sorted(n for n in os.listdir(REPORT_LIBRARY) if n.endswith(".json")):
        with open(os.path.join(REPORT_LIBRARY, name), encoding="utf-8") as f:
            out.append(json.load(f))
    return out


def manifests_with_report_library(blueprint):
    """The fixture registry plus the library report components (BPL-073), as certified test copies (PR #505 finding 4).
    SYNTHETIC STUB, test only, for platform roles and approvals alone: no component provides them yet (DSC-020), so a
    copy of one fixture manifest claims the two platform capability ids with a synthetic function artifact."""
    mans = [cmp.certify(m) for m in cmp.manifests() + report_library()]
    host = next(m for m in mans if m["id"] == "core.customer")
    for cap in FIXTURE_UNPROVIDED_PLATFORM:
        if blueprint.get(cap.split(".")[1]):
            host["provides"].append({"capability": cap, "artifacts": [{"type": "function", "ref": f"synthetic.e2e.{cap}"}]})
    return mans


class Rehearsal:
    """The interview fixture drives a draft; the real machine and approval flow run behind fake identity and review ports.
    `cover_reports` (default) adds the library report components and the synthetic platform stub so nothing blocks production; without it the
    template's reports, roles and approvals stay uncovered and go-live must be refused (BPL-071, DSC-020)."""
    def __init__(self, monkeypatch, store_path, cover_reports=True, environment="production", assistants=None):
        self.environment = environment
        # Open questions Q-53 (canonical adapter id) and Q-77 (Studio drops the attachment field for the fake): the
        # fake names the engine "frappe" and lacks "attachment", the compiler output targets "change_engine".
        monkeypatch.setattr(adapter_fake, "ADAPTER_ID", "change_engine")
        monkeypatch.setattr(adapter_fake, "SUPPORTED_TYPES", set(adapter_fake.SUPPORTED_TYPES) | {"attachment"})
        self.t = int(NOW.timestamp())
        iv = Interviewer(load_catalog(), NamePort())
        s = iv.start("rehearsal-1", "en")
        for text in ("Sample Trading Co. / شركة اختبار للتجارة", "wholesale", "Saudi Arabia"):
            iv.answer(s, text)
        while s.state != "complete":
            iv.answer(s, "I don't know")
        self.draft_input = iv.draft_input(s)
        tmpl = os.path.join(REPO, "services/discovery/templates/trading-distribution/blueprint.template.json")
        self.bps = Store(instantiate(tmpl, self.draft_input["answers"], now="2026-11-22T09:00:00Z"))
        self.bp, self.bp_id = self.bps.v, self.bps.v["meta"]["id"]
        if assistants:   # the template drafts none; the gap report and the quote below are about the plan with them
            self.bp["assistants"] = assistants
        self.gap = analyse(self.bp, manifests_with_report_library(self.bp) if cover_reports else [cmp.certify(m) for m in cmp.manifests()],
                           self.environment)
        self.quote = generate_quote(self.bp, self.gap, default_price_book(), now=NOW)
        self.rev, self.sims, self.engine = bs.Reviews(), bs.Sims(), EnginePort(self.bps, self.bp_id)
        self.rev.patch = {"subjectRef": self.bp_id}
        self.ledger = SignOffLedger(KEYS, "k1")
        late, keys = _Late(), KeyService()
        ctx = ValidationContext(registry=cmp.registry([cmp.certify(m) for m in cmp.manifests() + report_library()]).as_validation_context_registry())
        # A plain file store on a path of its own; the live pin comes from the machine's sealed log.
        self.releases = Releases(ReleaseStore(store_path), keys, frozenset({"rehearsal"}), live_pin=lambda t: self.m.live_release(t))
        self.publisher = Publisher(releases=self.releases, compile_inputs=compile_inputs, context=lambda t: ctx, signer=keys, key_id="rehearsal")
        self.m = BuildStateMachine(tool_sets=self.publisher, identity=Ident(), blueprints=self.bps, validator=RealValidator(), reviews=self.rev, simulations=self.sims,
                                   signoffs=self.ledger, engine=self.engine, clock=self.clock, owner_approvals=late, integrity_keys=KEYS,
                                   key_id="k1")
        self.oa = oa.OwnerApproval(identity=Ident(oa.Principal), blueprints=self.bps, quotes=Store(self.quote), gaps=Store(self.gap),
                                   holds=NoHolds(), gate=self.m, content_digest=content_digest, clock=self.clock, integrity_keys=KEYS,
                                   key_id="k1", ephemeral=True)
        late.target = self.oa   # the machine's owner gate asks the approval flow's `verify` port
        self.report = None

    @property
    def clock(self):
        def tick():
            self.t += 1
            return self.t
        return tick

    def args(self, **kw):
        return {"tenant_id": T, "blueprint_id": self.bp_id, **kw}

    def decide(self, who="owner", decision="approve", reason="agree"):
        v = self.oa.review(who, **self.args())
        return self.oa.decide(who, **self.args(decision=decision, reason=reason, note="", seen_blueprint_digest=v["blueprintDigest"],
                                               seen_quote_digest=v["quoteDigest"], confirmations=CONFIRM))

    def team_review(self):
        self.rev.approve(self.bps.v)
        return self.m.pass_team_review("rev", **self.args(pinned_seq=self.rev.seq, pinned_head=self.rev.head))

    def simulate_month(self):
        """Tools and replay mapping come from the sandbox Blueprint (the generated Tool API), not from a fixture."""
        res = generate_tool_api(self.bps.load(T, self.bp_id))
        assert res.ok
        ts = res.definition_set()
        assert ts["blueprintRevision"] == self.bp["meta"]["revision"]
        mp = replay_mapping(ts)
        port = sa.SimulatedPort(ts, mp, tax_rates=sa.TAX_RATES)
        self.report = sa.simulate(copy.deepcopy(GOLDEN_ROWS), tenant_id=T, period=sa.PERIOD, tool_set=ts, mapping=mp,
                                  caller=dict(sa.CALLER), port=port, blueprint_id=self.bp_id, blueprint_digest=content_digest(self.bps.v),
                                  tolerances={"default": {"per_line_minor": 1}})
        self.sims.put(self.report)
        return port

    def sign(self):
        recs = self.ledger.records(T, self.report["simulationId"])
        view = review.build_view(self.report, records=recs)
        new = signoff.record_decision(self.report, recs, actor=signoff.Signer(T, "u-owner", ("owner",), "human"), role="owner",
                                      decision="accepted", decided_at=bs.T0, now=bs.T0, note="checked",
                                      acknowledged=view["signOff"]["toAcknowledge"])
        self.ledger.append(new[-1])


def approve_held(report, port):
    """Stand-in for the owner or accountant releasing the held R3 posts: the simulated port parks R3 and has no approval
    queue, so the approved post is applied to the draft it created. Returns the kinds posted."""
    kinds = []
    for step in report["steps"]:
        if step["outcome"] == "held":
            create = next(s for s in report["steps"] if s["sourceId"] == step["sourceId"] and s["stage"] == "create")
            assert port._post({"id": create["recordId"]})["status"] == "ok"
            kinds.append(step["kind"])
    return kinds


class _Late:
    """The machine needs its owner_approvals port at construction and the approval flow needs the machine as its gate."""
    target = None

    def verify(self, *a):
        return self.target.verify(*a)


def to_cutover(w):
    w.m.create("author", **w.args())
    w.decide()
    w.team_review()
    w.m.build_sandbox("runner", **w.args())
    w.simulate_month()
    w.m.confirm_simulated("rev", **w.args(simulation_id=w.report["simulationId"]))
    w.m.start_cutover("rev", **w.args(checks=["opening_balances", "backups_verified", "compliance_onboarding"]))
    w.sign()


def refused(fn, *a, **k):
    with pytest.raises((BuildStateError, oa.OwnerApprovalError)) as e:
        fn(*a, **k)
    return e.value.code


@pytest.fixture
def store_path(tmp_path):
    return tmp_path / "releases.db"


@pytest.fixture
def w(monkeypatch, store_path):
    return Rehearsal(monkeypatch, store_path)


def test_every_template_report_is_covered_by_its_library_component(w):
    """BPL-073: no synthetic report stub; each report requirement matches the library component `reports.<id>`."""
    reps = [r for r in w.gap["requirements"] if r["kind"] == "report"]
    assert sorted(r["ref"] for r in reps) == sorted(r["id"] for r in w.bp["reports"]) and len(reps) == 6
    assert all(r["status"] == "covered" and r["match"]["component"] == "reports." + r["ref"] for r in reps)


def test_e2e_discovery_to_simulated_month_with_golden_sale_to_live(w):
    # 1 interview: a draft input that still needs the owner (agents draft, humans approve)
    d = w.draft_input
    assert d["status"] == "draft" and d["requires_owner_approval"] is True and d["ready"] is True and d["validation_errors"] == []
    # 2 answers -> Blueprint draft from the template, in draft, carrying the interview's company
    assert w.bp["meta"]["buildState"] == "draft" and w.bp["company"]["legalName"]["en"] == "Sample Trading Co."
    # 3 requirements: the gap report and the quote are about this exact revision
    assert w.gap["blueprint"] == {"id": w.bp_id, "revision": w.bp["meta"]["revision"]} and w.gap["summary"]["total"] > 0
    assert w.quote["digest"] and w.quote["totals"]
    # 4 draft -> sealed owner approval -> machine owner_approved (the machine re-derives the digest and asks `verify`)
    assert w.m.create("author", **w.args())["state"] == "draft"
    v = w.oa.review("owner", **w.args())
    assert v["blueprintDigest"] == content_digest(w.bp) and v["canDecide"] is True
    out = w.decide()
    assert out["state"] == "approved" and out["buildState"] == "owner_approved"
    assert w.m.status(T, w.bp_id)["owner"]["digest"] == content_digest(w.bp)
    ev = w.oa.verify(T, w.bp_id, content_digest(w.bp), v["quoteDigest"], "u-owner")
    assert ev["approvedBy"] == "u-owner" and ev["blocked"] is False and ev["quoteCurrent"] is True
    assert ev["blocksProduction"] is False and w.gap["summary"]["uncovered"] == 0   # synthetic report stubs (see above)
    # 5 team review, then compile + apply in the fake sandbox (the port compiles what the host holds)
    assert w.team_review()["state"] == "team_reviewed"
    assert w.m.build_sandbox("runner", **w.args())["state"] == "built_in_sandbox"
    sbx = w.engine.artifacts["sandbox"]
    assert sbx["blueprint"]["id"] == w.bp_id and sbx["blueprint"]["target"]["revision"] == w.bp["meta"]["revision"]
    assert testkit.status(w.engine.h, "t_rehearsal_sbx")["applied"]["artifactId"] == sbx["artifactId"]
    # 6 simulated month on the fake tenant: the golden path, expected rows from the spec; then the owner signs off
    port = w.simulate_month()
    # the generated trading tool set holds invoice posting for approval (R3): the hold comes first, nothing is posted yet
    post = next(s for s in w.report["steps"] if s["stepId"].endswith("SI-1#post"))
    assert (post["tool"], post["riskClass"], post["action"], post["outcome"]) == ("sales_invoice.transition", "R3", "needs_approval", "held")
    assert w.report["summary"]["held"] == 1 and port.post_order == [] and w.report["verdict"] == "pass_with_warnings"
    got = {r["metric"]: r for r in w.report["comparison"] if r["currency"] == "SAR"}
    # the receivable exists only once the invoice is posted, so it is not compared while the hold stands; the draft's net and VAT match
    assert (got["receivables_not_due"]["actualMinor"], got["receivables_not_due"]["status"]) == (None, "blocked_by_approval")
    for metric in ("sales_net", "vat_output"):
        assert (got[metric]["actualMinor"], got[metric]["expectedMinor"], got[metric]["status"]) == (GOLDEN_EXPECTED[metric],) * 2 + ("match",)
    # the approval is granted (stand-in for the R3 `approval.decide`), then the posted totals are the spec's
    assert approve_held(w.report, port) == ["sales_invoice"]
    totals = port.report_totals(T, dict(sa.CALLER), sa.PERIOD)
    for metric in ("sales_net", "vat_output"):
        assert totals[metric]["SAR"] == minor_to_str(GOLDEN_EXPECTED[metric], "SAR"), metric
    # the generated invoice has payment_terms_days, not a due date, so the port ages it from the invoice date: the spec's
    # 150.00 receivable is all there, in an aging bucket the spec does not name (open item in the QA-009 log)
    assert sum(float(v["SAR"]) for k, v in totals.items() if k.startswith("receivables_")) == GOLDEN_EXPECTED["receivables_not_due"] / 100
    assert w.report["status"] == "completed" and w.report["blueprintDigest"] == content_digest(w.bp)
    assert w.m.confirm_simulated("rev", **w.args(simulation_id=w.report["simulationId"]))["state"] == "simulated"
    assert w.m.start_cutover("rev", **w.args(checks=["opening_balances", "backups_verified", "compliance_onboarding"]))["cutoverStarted"]
    assert refused(w.m.go_live, "owner", **w.args()) == "BS-006"   # no owner sign-off on the report yet
    w.sign()
    # 7 go live: production compile (certified registry, verified mapping) and apply on a second fake site
    assert w.m.go_live("owner", **w.args())["state"] == "live"
    live = w.engine.artifacts["live"]
    assert live["blueprint"]["target"]["hash"] == sbx["blueprint"]["target"]["hash"]   # the content the owner approved
    assert [c[0] for c in w.engine.calls] == ["sandbox", "live"] and {c[2] for c in w.engine.calls} == {content_digest(w.bp)}
    # the live tool set is the one that was checked, signed and sealed at go-live, made with the artifact that was applied
    assert w.m.live_release(T)["artifactHash"] == live["integrity"]["contentHash"]
    tools = {t["name"]: t for t in w.releases.live(T)["tools"]}
    assert tools["sales_invoice.create"]["source"] == {"blueprint_revision": w.bp["meta"]["revision"], "component": next(
        f"{c['id']}@{c['version']}" for c in live["components"] if c["id"] == "core.sales_invoice")}
    # 8 the golden-path sale posted only after its approval (before go-live)
    assert [port.docs[i]["kind"] for i in port.post_order] == ["sales_invoice"]
    assert w.m.verify_tenant(T) == [] and w.m.status(T, w.bp_id)["state"] == "live"


def test_an_assistant_without_checked_instructions_stops_the_build(monkeypatch, store_path):
    """OPR-021 (Q-157): no instruction catalogue exists yet, so a plan with an assistant that needs one is not built."""
    w = Rehearsal(monkeypatch, store_path, assistants=[{
        "id": "sales_assistant", "department": "sales", "labels": {"ar": "مساعد المبيعات", "en": "Sales assistant"},
        "roles": ["sales_rep"], "instructionsKey": "assistants.sales.instructions", "tools": [{"tool": "customer.list"}],
        "limits": {"perCall": {"maxToolCalls": 8, "maxRows": 100}, "perDay": {"maxToolCalls": 200, "maxWrites": 40}},
        "memory": {"scope": "session"}, "provenance": {"source": "template", "ref": "x@0.1.0", "humanEdited": False}}])
    assert RealValidator()(w.bps.v) == []   # the draft passes with warnings, so the owner can still approve it
    w.m.create("author", **w.args())
    w.decide()
    w.team_review()
    with pytest.raises(BuildStateError) as e:
        w.m.build_sandbox("runner", **w.args())
    assert (e.value.code, e.value.items) == ("BS-020", ("sales_assistant",)) and w.engine.calls == []
    with pytest.raises(PlanRefused):
        w.releases.live(T)


def test_unapproved_blueprint_cannot_pass_any_later_gate_or_go_live(w):
    w.m.create("author", **w.args())
    w.rev.approve(w.bps.v)
    assert refused(w.m.pass_team_review, "rev", **w.args(pinned_seq=w.rev.seq, pinned_head=w.rev.head)) == "BS-005"
    assert refused(w.m.build_sandbox, "runner", **w.args()) == "BS-005"
    assert refused(w.m.go_live, "owner", **w.args()) == "BS-008"   # no approval chain to re-derive
    assert w.engine.calls == [] and w.m.status(T, w.bp_id)["state"] == "draft"
    # the machine's own owner gate refuses when no sealed owner decision backs it
    assert refused(w.m.approve_owner, "owner", **w.args(confirmations=CONFIRM, expected_digest=content_digest(w.bp),
                                                        quote_digest=w.quote["digest"])) == "BS-006"
    assert w.m.status(T, w.bp_id)["state"] == "draft"


@pytest.mark.parametrize("who", ["author", "rev", "agent", "service"])
def test_only_a_human_owner_can_approve(w, who):
    w.m.create("author", **w.args())
    v = w.oa.review("owner", **w.args())
    with pytest.raises(oa.OwnerApprovalError):
        w.oa.decide(who, **w.args(decision="approve", reason="agree", note="", seen_blueprint_digest=v["blueprintDigest"],
                                  seen_quote_digest=v["quoteDigest"], confirmations=CONFIRM))
    assert w.m.status(T, w.bp_id)["state"] == "draft" and w.engine.calls == []


def test_content_change_after_approval_is_refused(w):
    w.m.create("author", **w.args())
    w.decide()
    w.bps.v["company"]["legalName"]["en"] = "Changed After Approval"   # the host store moved on after the owner saw it
    w.rev.approve(w.bps.v)
    assert refused(w.m.pass_team_review, "rev", **w.args(pinned_seq=w.rev.seq, pinned_head=w.rev.head)) == "BS-008"
    assert w.engine.calls == []


def test_owner_rejection_rolls_back_and_blocks_that_content(w):
    w.m.create("author", **w.args())
    assert w.decide(decision="reject", reason=oa.REASONS["reject"][0])["state"] == "rejected"
    assert w.m.status(T, w.bp_id)["state"] == "draft"
    v = w.oa.review("owner", **w.args())
    assert refused(w.m.approve_owner, "owner", **w.args(confirmations=CONFIRM, expected_digest=content_digest(w.bp),
                                                        quote_digest=v["quoteDigest"])) == "BS-006"


def test_failed_sandbox_apply_stops_the_build_before_simulation(w, monkeypatch):
    w.m.create("author", **w.args())
    w.decide()
    w.team_review()
    monkeypatch.setattr(w.engine, "apply", lambda t, kind, key, digest, artifact_hash: "failed")
    assert refused(w.m.build_sandbox, "runner", **w.args()) == "BS-015"
    assert w.m.status(T, w.bp_id)["state"] == "team_reviewed"
    w.simulate_month()
    assert refused(w.m.confirm_simulated, "rev", **w.args(simulation_id=w.report["simulationId"])) == "BS-005"


def test_approval_evidence_is_bound_to_the_digests_the_owner_saw(w):
    w.m.create("author", **w.args())
    v = w.oa.review("owner", **w.args())
    w.decide()
    dg, qd = content_digest(w.bp), v["quoteDigest"]
    assert w.oa.verify(T, w.bp_id, dg, qd, "u-owner")["approvedBy"] == "u-owner"
    assert w.oa.verify(T, w.bp_id, "0" * 64, qd, "u-owner")["approvedBy"] is None   # swapped content digest
    assert w.oa.verify(T, w.bp_id, dg, "0" * 64, "u-owner")["approvedBy"] is None   # swapped quote digest


def test_a_tenant_realm_agent_with_the_owner_role_is_refused_by_the_human_check(w):
    w.m.create("author", **w.args())
    v = w.oa.review("owner", **w.args())
    bs_table = w.oa._idn.base.table
    bs_table["owner_agent"] = bs.P("agent-9", "agent", "tenant", ["owner"], tenant=T)
    with pytest.raises(oa.OwnerApprovalError) as e:
        w.oa.decide("owner_agent", **w.args(decision="approve", reason="agree", note="", seen_blueprint_digest=v["blueprintDigest"],
                                            seen_quote_digest=v["quoteDigest"], confirmations=CONFIRM))
    assert (e.value.code, e.value.detail) == ("OA-003", "human")


def test_a_rejection_blocks_even_after_an_approval_of_the_same_content(w):
    w.m.create("author", **w.args())
    assert w.decide()["buildState"] == "owner_approved"   # owner 1 approves first
    v = w.oa.review("owner2", **w.args())
    assert w.decide("owner2", decision="reject", reason=oa.REASONS["reject"][0])["state"] == "rejected"
    ev = w.oa.verify(T, w.bp_id, content_digest(w.bp), v["quoteDigest"], "u-owner")
    assert ev["blocked"] is True   # the earlier approval existed; the rejection is what refuses
    assert w.m.status(T, w.bp_id)["state"] == "draft"
    assert refused(w.m.approve_owner, "owner", **w.args(confirmations=CONFIRM, expected_digest=content_digest(w.bp),
                                                        quote_digest=v["quoteDigest"])) == "BS-006"


def test_a_stale_quote_cannot_be_approved(w):
    w.m.create("author", **w.args())
    v = w.oa.review("owner", **w.args())
    w.t += 400 * 86400   # past any price-book validity
    assert w.oa.verify(T, w.bp_id, content_digest(w.bp), v["quoteDigest"], "u-owner")["quoteCurrent"] is False
    with pytest.raises(oa.OwnerApprovalError):
        w.oa.decide("owner", **w.args(decision="approve", reason="agree", note="", seen_blueprint_digest=v["blueprintDigest"],
                                      seen_quote_digest=v["quoteDigest"], confirmations=CONFIRM))
    assert w.m.status(T, w.bp_id)["state"] == "draft"


def test_uncovered_items_block_go_live_but_not_the_steps_before_it(monkeypatch, store_path):
    """BPL-071 (PR #505 review): without the report library and the platform stub the template's report components,
    reports, roles and approvals are uncovered. The owner may still approve the draft and the build reaches cutover and
    sign-off, but go-live is refused and nothing is applied live."""
    w = Rehearsal(monkeypatch, store_path, cover_reports=False)
    uncovered = [r for r in w.gap["requirements"] if r["status"] == "uncovered"]
    assert w.gap["summary"]["uncovered"] == len(uncovered) > 0   # partner review L5: the summary count agrees
    assert {r["kind"] for r in uncovered} == {"component", "report", "platform"}
    assert {r["ref"] for r in uncovered if r["kind"] == "component"} == {m["id"] for m in report_library()}
    assert {r["ref"] for r in w.gap["requirements"] if r["status"] == "uncovered" and r["kind"] == "platform"} == set(FIXTURE_UNPROVIDED_PLATFORM)
    assert w.quote["blocks_production"] is True and w.quote["production_eligible"] is False
    to_cutover(w)
    assert w.oa.verify(T, w.bp_id, content_digest(w.bp), w.quote["digest"], "u-owner")["blocksProduction"] is True
    with pytest.raises(BuildStateError) as e:
        w.m.go_live("owner", **w.args())
    assert (e.value.code, e.value.detail) == ("BS-018", "blocks_production")  # BPL-074: named items, not BS-006
    expected = sorted({r["id"] for r in w.gap["requirements"] if r["status"] in ("uncovered", "not_analysed")})
    assert expected and sorted(e.value.items) == expected   # exactly the fixture's blocking ids, none missing or extra
    assert [c[0] for c in w.engine.calls] == ["sandbox"] and "live" not in w.engine.artifacts
    assert w.m.status(T, w.bp_id)["state"] == "simulated"


def test_a_gap_report_made_for_the_sandbox_never_goes_live(monkeypatch, store_path):
    """PR #505 finding 4: go-live in machine.py is the single production-eligibility enforcement point. A quote that is
    not production eligible (here: the gap analysis ran against the sandbox) reaches cutover but go-live refuses."""
    w = Rehearsal(monkeypatch, store_path, environment="sandbox")
    assert w.quote["blocks_production"] is False and w.quote["production_eligible"] is False
    to_cutover(w)
    with pytest.raises(BuildStateError) as e:
        w.m.go_live("owner", **w.args())
    assert (e.value.code, e.value.detail) == ("BS-006", "blocks_production")
    assert [c[0] for c in w.engine.calls] == ["sandbox"] and "live" not in w.engine.artifacts


def test_content_changed_between_sandbox_and_live_never_goes_live(w):
    to_cutover(w)
    w.bps.v["company"]["legalName"]["en"] = "Changed After Sign-off"
    assert refused(w.m.go_live, "owner", **w.args()) == "BS-008"
    assert [c[0] for c in w.engine.calls] == ["sandbox"] and "live" not in w.engine.artifacts
    assert w.m.status(T, w.bp_id)["state"] == "simulated"


def test_an_invalid_draft_stays_in_draft_at_the_owner_gate(w):
    assert RealValidator()(w.bp) == []   # the interview's draft is valid as built
    del w.bps.v["company"]["legalName"]["en"]   # a draft that breaks the Blueprint schema
    assert RealValidator()(w.bps.v) != []
    w.m.create("author", **w.args())
    v = w.oa.review("owner", **w.args())
    with pytest.raises((BuildStateError, oa.OwnerApprovalError)):
        w.oa.decide("owner", **w.args(decision="approve", reason="agree", note="", seen_blueprint_digest=content_digest(w.bps.v),
                                      seen_quote_digest=v["quoteDigest"], confirmations=CONFIRM))
    assert refused(w.m.approve_owner, "owner", **w.args(confirmations=CONFIRM, expected_digest=content_digest(w.bps.v),
                                                        quote_digest=v["quoteDigest"])) == "BS-006"
    assert w.m.status(T, w.bp_id)["state"] == "draft" and w.engine.calls == []


def test_an_inherited_adapter_harness_variable_cannot_switch_the_backend(monkeypatch, store_path):
    monkeypatch.setenv("ADAPTER_HARNESS", "no_such_module:factory")   # would raise if the rehearsal went through make_harness()
    h = Rehearsal(monkeypatch, store_path).engine.h
    assert isinstance(h, FakeHarness) and h.requires_binding()


# ---- Operate chat leg (QA-009): the live tenant's owner asks the one chat about the golden-path sale -------------------
# The chat, runtime loop, Tool API port and metric service are the real OPR-006 code; the model is a scripted fake and the
# events are the synthetic golden invoice (spec section 5: net 150.00, no tax). Still open, not covered here: the golden
# sale posted on the real bench (BPL-028; gated on ERP-022 bench access), so these events stand in for the engine's feed.
CHAT_ARGS = {"metric": "sales.revenue", "period": "2026-03", "currency": "SAR"}
CHAT_EVENTS = [{"event_id": "E1", "type": "document.issued", "tenant_id": T, "sequence": 1, "occurred_at": "2026-03-02T10:00:00Z",
                "data": {"document_id": "SI-1", "document_type": "invoice", "posting_date": "2026-03-02", "total": "150.00", "currency": "SAR"}}]


class _NoInner:
    def call(self, request):
        raise AssertionError("only metric.query is expected on this leg")


class _AskModel:
    """Scripted model: calls metric.query once, then answers. Records every request so the test sees what reached it."""
    model_id, prompt_version = "fake-model", "p1"

    def __init__(self):
        self.requests = []

    def complete(self, request):
        from runtime import ModelReply, ToolCall, Usage
        self.requests.append(request)
        if len(self.requests) == 1:
            return ModelReply("", (ToolCall("c1", "metric.query", CHAT_ARGS),), Usage(10, 5, 0, 1, "fake-model", "mid"))
        return ModelReply("done", (), Usage(10, 5, 0, 1, "fake-model", "mid"))


def chat_turn(w, roles, tenant=T, events=None):
    """One Operate chat turn for a principal on the rehearsal's live Blueprint; returns (model, stream events)."""
    from agui.ports import Principal
    from chat import ChatService, MemoryChatStore, loop_runtime_factory
    from metrics import default_registry
    from runtime import MemoryTraceStore, SequentialIds, TickClock
    from runtime.host import wire_metrics
    evs = CHAT_EVENTS if events is None else events
    defs_for, port = wire_metrics(copy.deepcopy(w.bps.v), live=lambda t: w.bps.v, metrics=default_registry(), event_loader=lambda t: [e for e in evs if e["tenant_id"] == t],
                                  inner=_NoInner())
    model, ids, clock = _AskModel(), SequentialIds(), TickClock()
    svc = ChatService(store=MemoryChatStore(),
                      runtime_factory=loop_runtime_factory(model=model, tools=port, tool_defs=defs_for, clock=clock, ids=ids, traces=MemoryTraceStore(),
                                                           market_for=lambda t: "SA"),
                      ids=ids, clock=clock)
    p = Principal(tenant, "u-owner", roles, "tok1")
    s = svc.open_session(p)
    return model, list(svc.send(p, s.session_id, "msg-0000001", "what were March sales?"))


def seen(model):
    """Everything that reached the model: the whole request (instructions, user turn, steps, data, tools), not just L3 data."""
    import dataclasses
    return json.dumps([dataclasses.asdict(r) for r in model.requests], default=str)


def metric_value(model):
    """The `value` of the metric.query tool result the model was handed (the last request's data item), or None if none."""
    vals = [json.loads(d.text)["value"] for r in model.requests for d in r.data if d.source == "tool:metric.query"]
    return vals[-1] if vals else None


def sim_events(port):
    """The month's posted sales invoices as document.issued events, so the chat reads what the simulation produced."""
    docs = [d for d in port.docs.values() if d["kind"] == "sales_invoice" and d["status"] == "posted"]
    assert docs
    return [{"event_id": f"E{n}", "type": "document.issued", "tenant_id": T, "sequence": n, "occurred_at": "2026-03-02T10:00:00Z",
             "data": {"document_id": d["number"], "document_type": "invoice", "posting_date": "2026-03-02", "currency": d["currency"],
                      "total": minor_to_str(sum(ln.get("net_minor", 0) + ln.get("tax_minor", 0) for ln in d["lines"]), d["currency"])}}
            for n, d in enumerate(docs, 1)]


def go_live(w):
    to_cutover(w)
    assert w.m.go_live("owner", **w.args())["state"] == "live"


def test_chat_leg_owner_asks_the_live_tenant_and_gets_the_golden_sale_total(w):
    go_live(w)
    model, out = chat_turn(w, ("owner",))
    # the metric result (computed by code, not the model) reaches the model; raw events never do
    assert metric_value(model) == "150.00" and "SI-1" not in seen(model)
    assert out and out[-1]["type"] != "RUN_ERROR"


def test_chat_leg_matches_the_simulated_month_net_sales(w):
    go_live(w)
    port = w.simulate_month()
    approve_held(w.report, port)
    sim = port.report_totals(T, dict(sa.CALLER), sa.PERIOD)["sales_net"]["SAR"]
    events = sim_events(port)
    assert sum(Decimal(e["data"]["total"]) for e in events) == Decimal(sim)   # the feed is built from the simulated invoices
    model, out = chat_turn(w, ("owner",), events=events)
    assert metric_value(model) == sim and out[-1]["type"] == "RUN_FINISHED"
    # the chat must read the events it is given, not the literal CHAT_EVENTS (which also total 150.00 and would hide that):
    doubled = [dict(e, data=dict(e["data"], total=minor_to_str(2 * int(Decimal(e["data"]["total"]) * 100), "SAR"))) for e in events]
    model2, out2 = chat_turn(w, ("owner",), events=doubled)
    assert metric_value(model2) == str(Decimal(sim) * 2) and out2[-1]["type"] == "RUN_FINISHED"


def test_chat_leg_a_role_without_the_metric_never_gets_a_value(w):
    go_live(w)
    model, out = chat_turn(w, ("sales_rep",))
    assert "150.00" not in seen(model)
    # not a crashed turn: the tool was never offered, no tool ran, and the run finished
    assert "metric.query" not in json.dumps([[t.name for t in r.tools] for r in model.requests])
    assert not [e for e in out if e["type"] == "TOOL_CALL_RESULT"] and out[-1]["type"] == "RUN_FINISHED"


def test_chat_leg_another_tenants_principal_never_sees_this_tenants_sale(w):
    go_live(w)
    model, out = chat_turn(w, ("owner",), tenant="t_other")
    assert "150.00" not in seen(model) and "SI-1" not in seen(model)
    # the positive result: the other tenant's own total is 0.00. The event_loader filters by tenant; tool wiring is not
    # per tenant in this rehearsal (one Blueprint serves the call), so tenant isolation of the data comes from that loader.
    assert metric_value(model) == "0.00" and out[-1]["type"] == "RUN_FINISHED"   # the tool result itself, not a substring of the request
