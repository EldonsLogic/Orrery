"""OPR-021 (Q-140, Q-157, Q-162; ADR-0116 items 6 to 9): publishing makes, checks, signs and stores a plan's tool set, and
the stored set is checked again before every use. Real compiler, generator and validator on the trading fixture."""
import copy
import hashlib
import hmac
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest
from conftest import FIXTURE, OPERATE

from toolapi import publish as publish_module
from toolapi.publish import MUST_RUN, Publisher, _manifests, plan_issues
from toolapi.releases import PlanRefused, ReleaseStore, Releases, blueprint_hash, pin_of
from toolapi.result import canonical, hash_tools
from toolapi.signing import DOMAIN

from compiler import compile_blueprint  # on the path through toolapi.releases
from compiler.artifact import check, seal
from registry import Registry
from validator import ValidationContext, validate

BLUEPRINT = OPERATE.parents[1] / "services/blueprint"
DRAFT_MANIFESTS = [json.loads(p.read_text("utf-8")) for p in sorted((BLUEPRINT / "fixtures/registry").glob("*.json"))]
DRAFT_MAPPING = json.loads((OPERATE.parents[1] / "contracts/examples/engine-mapping-golden-path.json").read_text("utf-8"))
SCHEMAS = ["0.1.0", "0.2.0", "0.3.0"]
A, B, KID, KEY = "tenant-a", "tenant-b", "tool-set-signing-dev-1", "assistants.sales.instructions"


class KeyService:
    """Stands in for the key service (ADR-0038): keys made per run, never outside it."""

    def __init__(self):
        self.keys, self.down = {KID: os.urandom(32), "other-key": os.urandom(32)}, False

    def sign(self, key_id, payload):
        if self.down:
            raise RuntimeError("key service unavailable")
        return hmac.new(self.keys[key_id], payload, hashlib.sha256).digest()

    def verify(self, key_id, payload, signature):
        return hmac.compare_digest(self.sign(key_id, payload), signature)


def _certified(manifest):
    """Synthetic, as `cmp_helpers.certify`: what a production compile asks of a component."""
    return {**manifest, "certification": {
        "level": "certified", "reviewedBy": ["example-reviewer"], "certifiedAt": "2026-01-01T00:00:00Z",
        "evidence": [{"kind": "ci_run", "ref": "example-ci-run"}],
        "touchesLedgerOrTax": manifest["certification"].get("touchesLedgerOrTax", False)}}


def _verified(mapping):
    """Synthetic, as `cmp_helpers.production_inputs`: verified, for the fixture's version set, without the two dated fields."""
    m, dated = copy.deepcopy(mapping), ("cost_price", "selling_price")
    item = next(e for e in m["entities"] if e["blueprintEntity"] == "item")
    item["fields"] = [f for f in item["fields"] if f["blueprintField"] not in dated]
    m.setdefault("unmapped", []).extend({"blueprintEntity": "item", "blueprintField": f, "reason": "example"} for f in dated)
    m["status"] = "verified"
    m["engine"]["versionSet"] = json.loads(FIXTURE.read_text("utf-8"))["meta"]["engineTarget"]["versionSet"]
    return m


MANIFESTS, MAPPING = [_certified(m) for m in DRAFT_MANIFESTS], _verified(DRAFT_MAPPING)


def compile_with_assistants(plan, *a, **kw):
    """Stands in for the compile rule that `assistants` still needs (the compiler answers CMP-ART-001): they make no engine
    step, so this is the artifact of the plan without them, made out to the whole plan."""
    made = compile_blueprint({k: v for k, v in plan.items() if k != "assistants"}, *a, **kw)
    if made.ok:
        made.artifact["blueprint"]["target"]["hash"] = blueprint_hash(plan)
        seal(made.artifact)
    return made


class World:
    def __init__(self, path):
        self.keys, self.audit, self.kid = KeyService(), [], KID
        self.store = ReleaseStore(path / "releases.db")
        self.trusted, self.instructions, self.manifests, self.pins = frozenset({KID}), {KEY}, MANIFESTS, {}
        self.compile, self.tool_registry, self.mapping, self.own_instructions = compile_with_assistants, None, MAPPING, {}

    def context(self, tenant_id):
        return ValidationContext(registry=Registry.from_manifests(self.manifests).as_validation_context_registry(),
                                 instruction_keys=self.own_instructions.get(tenant_id, self.instructions))

    def inputs(self, plan, kind):
        return {"registry": Registry.from_manifests(self.manifests), "engine_mapping": self.mapping}

    @property
    def releases(self):
        return Releases(self.store, self.keys, self.trusted, live_pin=self.pins.__getitem__, audit=self.audit.append)

    @property
    def publisher(self):
        return Publisher(releases=self.releases, compile_inputs=self.inputs, context=self.context, signer=self.keys,
                         key_id=self.kid, tool_registry=self.tool_registry)

    def publish(self, plan, tenant=A, kind="live"):
        out = self.publisher.publish(tenant, kind, plan)
        if out["release"]:
            self.pins[tenant] = out["release"]
        return out

    def rows(self):
        c = sqlite3.connect(self.store._path)
        try:
            return c.execute("SELECT tenant, pin, body FROM releases ORDER BY tenant").fetchall()
        finally:
            c.close()

    def change(self, fn, tenant=A):
        """What somebody who can write the store, but holds no key, can do."""
        (pin, body), = [(p, b) for t, p, b in self.rows() if t == tenant]
        release = json.loads(body)
        fn(release)
        self.store.put(tenant, pin, json.dumps(release, ensure_ascii=False))

    def resign(self, release, kid=KID, **header):
        """Somebody who does hold a key signs other content."""
        import base64
        head = release["toolSet"]["header"]
        head.update({"kid": kid, "setDigest": "sha256:" + hashlib.sha256(canonical(release["toolSet"]["set"]).encode()).hexdigest(), **header})
        raw = self.keys.sign(kid, DOMAIN + canonical(head).encode())
        release["toolSet"]["signature"] = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = World(tmp_path)
    monkeypatch.setattr(publish_module, "compile_blueprint", lambda *a, **kw: world.compile(*a, **kw))
    return world


@pytest.fixture(scope="session")
def _compiled(_bp):
    made = compile_blueprint(_bp, Registry.from_manifests(MANIFESTS), MAPPING, environment="production")
    assert made.ok, [str(e) for e in made.errors]
    return made


def assistant(**over):
    return {"id": "sales_assistant", "department": "sales", "labels": {"ar": "مساعد المبيعات", "en": "Sales assistant"},
            "roles": ["sales_rep"], "instructionsKey": KEY, "tools": [{"tool": "customer.list"}, {"tool": "sales_order.get"}],
            "limits": {"perCall": {"maxToolCalls": 8, "maxRows": 100}, "perDay": {"maxToolCalls": 200, "maxWrites": 40}},
            "memory": {"scope": "session"},
            "provenance": {"source": "template", "ref": "trading_distribution@0.1.0", "humanEdited": False}, **over}


def with_assistants(bp, *assistants):
    bp["assistants"] = list(assistants)
    return bp


def stored_refusal(fn, *a):
    with pytest.raises(PlanRefused) as e:
        fn(*a)
    assert e.value.reason == "stored"
    return " ".join(e.value.codes)


# ---- publish ---------------------------------------------------------------------------------------------------------
def test_a_sound_plan_is_published_signed_and_read_back(w, bp):
    plan = with_assistants(bp, assistant())
    before = copy.deepcopy(plan)
    out = w.publish(plan)
    assert (out["refusal"], out["items"], out["tenantId"], out["blueprintId"], out["kind"]) == (None, [], A, bp["meta"]["id"], "live")
    assert plan == before
    stored = w.releases.open(A, out["release"])
    assert stored["toolSet"]["header"]["tenantId"] == A and stored["blueprint"] == plan and out["release"] == pin_of(stored)
    versions = {c["id"]: c["version"] for c in stored["artifact"]["components"]}
    tool = next(t for t in stored["toolSet"]["set"]["tools"] if t["name"] == "sales_order.create")
    assert tool["source"]["component"] == f"core.sales_order@{versions['core.sales_order']}"
    live = w.releases.live(A)
    assert live["tools"] == stored["toolSet"]["set"]["tools"] and live["locations"] == plan["locations"]
    assert w.publish(plan)["release"] == out["release"]              # the same plan gives the same release
    assert w.audit[-1]["action"] == "toolset.publish" and w.audit[-1]["refusal"] is None


@pytest.mark.parametrize("over,code", [
    ({"tools": [{"tool": "price_list.export"}]}, "BP-AST-010"),       # a tool that none of its roles may call
    ({"tools": [{"tool": "sales_order.export"}, {"tool": "customer.search"}]}, "BP-AST-006"),   # no such tool in the set
    ({"tools": [{"tool": "customer.create"}, {"tool": "sales_invoice.create", "confirm": False}]}, "BP-AST"),
    ({"roles": ["sales_rep", "ghost"]}, "BP-AST-001"),
    ({"roles": ["warehouse_keeper"]}, "BP-AST-003")])
def test_an_assistant_that_breaks_the_plans_tools_is_refused_by_name(w, bp, over, code):
    out = w.publish(with_assistants(bp, assistant(id="helper_ok", tools=[{"tool": "customer.list"}]), assistant(**over)))
    assert out["refusal"] == "assistant_tools" and out["items"] == ["sales_assistant"] and out["release"] is None
    assert w.rows() == [] and any(c.startswith(code) for c in w.audit[-1]["codes"])


def test_the_check_that_needs_the_tool_set_only_warns_in_a_draft_and_refuses_here(w, bp):
    """Without the set the validator lets this plan pass with BP-AST-014; with it the same plan is refused."""
    plan = with_assistants(bp, assistant(tools=[{"tool": "price_list.export"}]))
    draft = validate(plan, w.context(A))
    assert draft.ok and "BP-AST-014" in {i.code for i in draft.warnings}
    assert "BP-AST-014" in {i.code for i in plan_issues(plan, None, w.context(A))}
    assert w.publish(plan)["refusal"] == "assistant_tools"


@pytest.mark.parametrize("catalogue,code", [(None, "BP-AST-015"), (set(), "BP-AST-012"), ({"assistants.other.text"}, "BP-AST-012")])
def test_instructions_that_are_missing_or_not_checked_are_refused_by_name(w, bp, catalogue, code):
    w.instructions = catalogue
    out = w.publish(with_assistants(bp, assistant()))
    assert out["refusal"] == "assistant_instructions" and out["items"] == ["sales_assistant"] and w.rows() == []
    assert any(c.startswith(code) for c in w.audit[-1]["codes"])


def test_a_companys_own_instructions_need_no_catalogue(w, bp):
    w.instructions = None
    plan = with_assistants(bp, assistant())
    plan["i18n"]["labelOverrides"][KEY] = {"ar": "اختصر الردود", "en": "Keep replies short"}
    assert w.publish(plan)["refusal"] is None


def test_a_plan_without_assistants_needs_neither(w, bp):
    w.instructions = None
    assert w.publish(bp)["refusal"] is None


def test_a_plan_with_an_error_is_refused_before_it_is_compiled(w, bp):
    w.compile = lambda *a, **kw: 1 / 0
    bp["roles"][0]["permissions"][0]["entity"] = "nothing"
    assert (w.publish(bp)["refusal"], w.rows()) == ("tools", []) and w.audit[-1]["codes"][0].startswith("BP-REF-001")
    w.instructions = None
    assert w.publish(with_assistants(bp, assistant()))["items"] == ["sales_assistant"]


def test_what_the_compiler_or_the_generator_refuses_is_not_published(w, bp, _compiled):
    """The real compiler has no rule for `assistants` yet, so today it stops every plan that has one. When the rule lands,
    this line turns red and `compile_with_assistants` goes."""
    w.compile = compile_blueprint
    assert (w.publish(with_assistants(bp, assistant()))["refusal"], w.rows()) == ("tools", [])
    assert w.audit[-1]["codes"] == ["CMP-ART-001 /assistants"]
    del bp["assistants"]
    w.compile, w.tool_registry = (lambda *a, **kw: _compiled), {"source": "test", "entity_classes": {"sales_invoice": "plain"}}
    assert (w.publish(bp)["refusal"], w.rows()) == ("tools", [])     # a registry may not lower a class
    assert w.audit[-1]["codes"] == ["TAPI-REGISTRY-002 /registry/entity_classes/sales_invoice"]


def _other_plan(a, plan):
    a["blueprint"]["target"]["hash"] = "sha256:" + "0" * 64          # another plan under the same id and revision
    seal(a)


@pytest.mark.parametrize("change", [
    lambda a, p: a["components"][0].update(version="9.9.9"),          # changed after it was compiled
    lambda a, p: a.update(artifactId="art_" + "0" * 32),
    lambda a, p: a.pop("integrity"),
    _other_plan])
def test_an_artifact_that_is_not_this_plans_is_refused(w, bp, _compiled, change):
    artifact = copy.deepcopy(_compiled.artifact)
    change(artifact, bp)
    w.compile = lambda *a, **kw: SimpleNamespace(ok=True, artifact=artifact, errors=[])
    assert (w.publish(bp)["refusal"], w.rows()) == ("tools", [])


def test_every_resolved_component_needs_its_manifest(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    w.manifests = MANIFESTS[1:]
    assert w.publish(bp)["refusal"] == "tools"
    registry, bound = Registry.from_manifests(MANIFESTS).as_validation_context_registry(), _compiled.artifact
    assert len(_manifests(bound, registry, True)) == len(bound["components"])
    registry[bound["components"][0]["id"]][0]["description"] = "changed"  # not the manifest the artifact is bound to
    for reg in (registry, None):
        with pytest.raises(PlanRefused):
            _manifests(bound, reg, False)


def test_a_components_higher_risk_class_reaches_the_tools(w, bp):
    raised = copy.deepcopy(MANIFESTS)
    customer = next(m for m in raised if m["id"] == "core.customer")
    entity = next(a for p in customer["provides"] for a in p["artifacts"] if a["type"] == "entity")
    entity.update(ref="customer", riskClass="ledger")
    w.manifests = raised
    out = w.publish(bp)
    assert out["refusal"] is None, w.audit[-1]
    tool = next(t for t in w.releases.live(A)["tools"] if t["name"] == "customer.create")
    assert tool["entity_class"] == "ledger" and tool["effects"]["ledger"] is True


def test_nothing_is_published_without_a_working_key(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    for kid in ("", None):
        w.kid = kid
        assert w.publish(bp)["refusal"] == "tools" and w.rows() == []
    w.kid, w.keys.down = KID, True
    assert w.publish(bp)["refusal"] == "tools" and w.rows() == []
    w.keys.down, w.kid = False, "other-key"                           # a key this deployment does not trust
    assert w.publish(bp)["refusal"] == "stored" and "TAPI-SIG-002" in " ".join(w.audit[-1]["codes"])


def test_a_store_that_loses_the_set_is_noticed_at_once(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    w.store.put = lambda *a: None
    assert w.publish(bp)["refusal"] == "stored"

    def broken(*a):
        raise sqlite3.OperationalError("disk full")
    w.store.put = broken
    assert w.publish(bp)["refusal"] == "tools"


# ---- what goes live was compiled for production -----------------------------------------------------------------------------
@pytest.mark.parametrize("schemas", [None, SCHEMAS])
def test_a_host_that_ignores_the_kind_cannot_bring_a_sandbox_build_live(w, bp, schemas):
    """This host always gives what its sandbox takes: components that are only tested and a draft mapping. The bound shape
    (0.3.0) proves nothing, because a sandbox artifact can have it too. The compiler is the real one."""
    w.compile, w.manifests, w.mapping = compile_blueprint, DRAFT_MANIFESTS, DRAFT_MAPPING
    inputs = w.inputs
    w.inputs = lambda plan, kind: {**inputs(plan, "sandbox"), "artifact_schemas": schemas, "environment": "sandbox"}
    assert w.publish(bp, kind="sandbox")["refusal"] is None
    assert (w.publish(bp, kind="live")["refusal"], len(w.rows())) == ("tools", 1)
    assert {c.split()[0] for c in w.audit[-1]["codes"]} >= {"CMP-COMP-003"}
    w.manifests = MANIFESTS                                           # certified components, the mapping still a draft
    assert w.publish(bp, kind="live")["refusal"] == "tools" and w.audit[-1]["codes"][0].startswith("CMP-MAP-")
    w.mapping = MAPPING
    assert w.publish(bp, kind="live")["refusal"] is None


def test_the_environment_of_the_compile_follows_the_kind(w, bp):
    seen = []
    w.compile = lambda *a, **kw: seen.append(kw["environment"]) or compile_blueprint(*a, **kw)
    assert [w.publish(bp, kind=k)["refusal"] for k in ("sandbox", "live")] == [None, None] and seen == ["sandbox", "production"]
    for kind in ("production", "Live", "", None, []):
        assert w.publish(bp, kind=kind)["refusal"] == "tools"
    assert len(seen) == 2


def test_a_live_artifact_names_every_manifest_by_digest(w, bp, _compiled):
    """A compile that ignores the environment and gives the shape of 0.1.0, without a digest."""
    plain = compile_blueprint(bp, Registry.from_manifests(MANIFESTS), MAPPING, environment="sandbox")
    assert plain.artifact["artifactSchema"] == "0.1.0" and _compiled.artifact["artifactSchema"] == "0.3.0"
    w.compile = lambda *a, **kw: plain
    assert (w.publish(bp, kind="live")["refusal"], w.rows()) == ("tools", []) and w.audit[-1]["codes"][0].startswith("manifest ")
    assert w.publish(bp, kind="sandbox")["refusal"] is None


def test_each_company_is_checked_with_its_own_catalogue(w, bp):
    plan = with_assistants(bp, assistant())
    w.own_instructions = {A: {KEY}, B: set()}
    assert w.publish(plan, tenant=A)["refusal"] is None
    assert w.publish(plan, tenant=B)["refusal"] == "assistant_instructions"
    w.own_instructions = {A: set(), B: {KEY}}
    pin = w.publish(plan, tenant=B)["release"]
    assert w.publisher.verify(B, "live", plan, pin)["refusal"] is None
    assert w.publisher.verify(A, "live", plan, w.pins[A])["refusal"] == "assistant_instructions"


def test_a_check_that_did_not_run_refuses(w, bp, mini, _compiled):
    """Without a component registry the validator only warns. Metrics, connectors and brand pictures are the exceptions."""
    w.compile = lambda *a, **kw: _compiled
    pin = w.publish(bp)["release"]
    w.context = lambda tenant_id: ValidationContext(instruction_keys={KEY})
    for out in (w.publisher.verify(A, "live", bp, pin), w.publish(bp)):
        assert out["refusal"] == "tools" and {"BP-CMP-005 /components", "BP-FN-002 /entities"} <= set(w.audit[-1]["codes"])
    modules = json.loads((OPERATE.parents[1] / "contracts/examples/blueprint-modules-minimal.json").read_text("utf-8"))
    modules["modules"]["projects"]["timesheets"]["invoicingComponent"] = modules["components"][0]["id"]
    plans = (with_assistants(bp, assistant()), mini, modules)
    skipped = {i.code for p in plans for c in (None, World.context(w, A)) for i in validate(p, c).warnings if "not checked" in i.message}
    assert skipped | {"BP-AST-014"} == MUST_RUN | {"BP-REF-002", "BP-ASSET-003"}   # BP-AST-014 has other words


# ---- the stored set, checked again before every use ----------------------------------------------------------------------
def _role(release):
    tools = release["toolSet"]["set"]["tools"]
    next(t for t in tools if t["name"] == "customer.create")["requires"]["roles"].append("warehouse_keeper")
    return tools


def _tool(release):
    _role(release)


def _sealed_again(release):
    release["artifact"]["components"][0].update(version="9.9.9")
    seal(release["artifact"])                                         # whole in itself, but not the one in the pin


def _tool_and_hash(release):
    release["toolSet"]["set"]["contentHash"] = hash_tools(_role(release))


CHANGES = {
    "a tool": (_tool, "TAPI-SIG-005"),
    "a tool and its hash": (_tool_and_hash, "TAPI-SIG-005"),
    "the signature": (lambda r: r["toolSet"].update(signature="A" * 43), "TAPI-SIG-004"),
    "no signature": (lambda r: r["toolSet"].pop("signature"), "TAPI-SIG-001"),
    "the revision": (lambda r: r["toolSet"]["header"].update(blueprintRevision=2), "TAPI-SIG-004"),
    "the plan": (lambda r: r["blueprint"]["locations"][0].update(id="elsewhere"), "blueprint"),
    "the artifact": (lambda r: r["artifact"]["components"][0].update(version="9.9.9"), "artifact"),
    "the artifact, sealed again": (_sealed_again, "artifact"),
    "the registry": (lambda r: r.update(registry={"source": "attacker", "entity_classes": {"customer": "ledger"}}), "inputs"),
    "a manifest": (lambda r: r["manifests"][0].update(description="changed"), "inputs"),
    "a manifest less": (lambda r: r["manifests"].pop(), "inputs"),
    "a manifest twice": (lambda r: r["manifests"].append(r["manifests"][0]), "inputs"),
    "the order of the manifests": (lambda r: r["manifests"].reverse(), "inputs"),
    "a part more": (lambda r: r.update(note="x"), "parts"),
    "a part less": (lambda r: r.pop("manifests"), "parts"),
    "every part": (lambda r: r.clear(), "parts"),
}


@pytest.mark.parametrize("what", sorted(CHANGES))
def test_a_stored_release_that_was_changed_is_refused(w, bp, _compiled, what):
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    change, code = CHANGES[what]
    w.change(change)
    assert code in stored_refusal(w.releases.live, A)
    assert w.audit[-1]["action"] == "toolset.stored_refused" and code in " ".join(w.audit[-1]["codes"])
    assert w.publisher.verify(A, "live", bp, w.pins[A])["refusal"] == "stored"


SIGNED = {"alg": "ed25519", "keyId": "attacker-key", "value": "A" * 43}
ARTIFACT_EDITS = {
    "another id": lambda a: a.update(artifactId="art_" + "0" * 32),
    "an id of another form": lambda a: a.update(artifactId=a["artifactId"].upper()),
    "an empty id": lambda a: a.update(artifactId=None),
    "no id": lambda a: a.pop("artifactId"),
    "another own hash": lambda a: a["integrity"].update(contentHash="sha256:" + "0" * 64),
    "an empty own hash": lambda a: a["integrity"].update(contentHash=None),
    "no own hash": lambda a: a["integrity"].pop("contentHash"),
    "another algorithm": lambda a: a["integrity"].update(algorithm="none"),
    "an empty algorithm": lambda a: a["integrity"].update(algorithm=None),
    "no algorithm": lambda a: a["integrity"].pop("algorithm"),
    "a signature in text": lambda a: a["integrity"].update(signature="signed"),
    "a signature that says false": lambda a: a["integrity"].update(signature=False),
    "no signature field": lambda a: a["integrity"].pop("signature"),
    "a key more in the block": lambda a: a["integrity"].update(note="x"),
    "an empty block": lambda a: a.update(integrity=None),
    "no block": lambda a: a.pop("integrity"),
    "a key more in the artifact": lambda a: a.update(note="x"),
    "a part less in the artifact": lambda a: a.pop("steps"),
}


def _full_check_refuses(artifact):
    try:
        return bool(check(artifact))
    except (KeyError, TypeError):
        return True


@pytest.mark.parametrize("what", ARTIFACT_EDITS)
def test_every_edit_the_full_check_refuses_is_refused_at_each_load(w, bp, _compiled, what):
    """Each load compares the id and the whole block with the pin; the full check of the artifact runs at publish."""
    edited = copy.deepcopy(_compiled.artifact)
    ARTIFACT_EDITS[what](edited)
    assert not _full_check_refuses(_compiled.artifact) and _full_check_refuses(edited)
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    w.change(lambda r: ARTIFACT_EDITS[what](r["artifact"]))
    assert stored_refusal(w.releases.live, A) == "artifact"


def test_a_signature_nobody_checks_is_refused_too(w, bp, _compiled):
    """The contract keeps this field for later and nothing verifies it yet, so a well-formed one is no better than none."""
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    w.change(lambda r: r["artifact"]["integrity"].update(signature=SIGNED))
    assert stored_refusal(w.releases.live, A) == "artifact"


def test_a_set_signed_with_another_key_is_refused(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)

    def other_key(release):
        w.resign(release, kid="other-key")
    w.change(other_key)
    assert "TAPI-SIG-002" in stored_refusal(w.releases.live, A)

    def claims_the_trusted_key(release):
        w.resign(release, kid="other-key")
        release["toolSet"]["header"]["kid"] = KID
    w.change(claims_the_trusted_key)
    assert "TAPI-SIG-004" in stored_refusal(w.releases.live, A)


def test_a_newly_signed_other_set_is_refused_by_the_sealed_pin(w, bp, _compiled):
    """Even somebody who can use the trusted key cannot swap the set: the digest comes from the sealed log."""
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)

    def swap(release):
        _tool_and_hash(release)
        w.resign(release)
    w.change(swap)
    assert "TAPI-SIG-007" in stored_refusal(w.releases.live, A)


def test_another_companys_set_is_refused(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    (tenant, pin, body), = w.rows()
    w.pins[B] = w.pins[A]                                             # the same plan, so the same pin
    assert stored_refusal(w.releases.live, B) == "missing"            # a row belongs to one company
    w.store.put(B, pin, body)
    assert "TAPI-SIG-003" in stored_refusal(w.releases.live, B)       # and its signature names it
    assert w.releases.live(A)["tools"]


def test_the_set_of_an_older_revision_is_refused(w, bp):
    old = w.publish(bp)["release"]
    bp["meta"]["revision"] = 2
    new = w.publish(bp)["release"]
    rows = {pin: body for _, pin, body in w.rows()}
    newest = next(p for p, b in rows.items() if json.loads(b)["toolSet"]["header"]["blueprintRevision"] == 2)
    older = next(p for p in rows if p != newest)
    w.store.put(A, newest, rows[older])                               # the old, validly signed release put back
    assert stored_refusal(w.releases.live, A)
    mixed = {**json.loads(rows[newest]), "toolSet": json.loads(rows[older])["toolSet"]}
    w.store.put(A, newest, json.dumps(mixed))                         # only its tool set
    assert "TAPI-SIG-006" in stored_refusal(w.releases.live, A)
    assert w.releases.open(A, old)["blueprint"]["meta"]["revision"] == 1 and new["revision"] == 2


def test_no_trusted_key_no_key_service_and_no_live_plan_are_refused(w, bp, _compiled):
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    assert stored_refusal(w.releases.live, B) == "no_live_release"
    assert stored_refusal(Releases(w.store, w.keys, w.trusted).live, A) == "no_live_release"
    for trusted in (frozenset(), None, {KID}):
        w.trusted = trusted
        assert "TAPI-SIG-002" in stored_refusal(w.releases.live, A)
    w.trusted, w.keys.down = frozenset({KID}), True
    assert "TAPI-SIG-004" in stored_refusal(w.releases.live, A)


@pytest.mark.parametrize("body", ["", "no json", "null", '["x"]', "[" * 100_000, "NaN"])
def test_a_set_that_cannot_be_read_is_refused(w, bp, _compiled, body):
    w.compile = lambda *a, **kw: _compiled
    w.publish(bp)
    w.store.put(A, w.rows()[0][1], body)
    assert stored_refusal(w.releases.live, A)
    w.store.get = lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("locked"))
    assert "unreadable" in stored_refusal(w.releases.live, A)


def test_verify_validates_the_plan_again(w, bp):
    plan = with_assistants(bp, assistant())
    pin = w.publish(plan)["release"]
    assert w.publisher.verify(A, "live", plan, pin) == {"tenantId": A, "blueprintId": plan["meta"]["id"], "kind": "live", "refusal": None,
                                                        "items": [], "release": pin}
    other = copy.deepcopy(plan)
    other["company"]["legalName"]["en"] = "Another plan"
    assert w.publisher.verify(A, "live", other, pin)["refusal"] == "stored"
    w.instructions = set()                                            # the catalogue lost the key since
    out = w.publisher.verify(A, "live", plan, pin)
    assert (out["refusal"], out["items"], out["release"]) == ("assistant_instructions", ["sales_assistant"], None)


def test_the_file_is_for_its_owner_only_and_an_audit_that_fails_changes_nothing(w, bp, _compiled):
    assert os.stat(w.store._path).st_mode & 0o777 == 0o600
    w.compile = lambda *a, **kw: _compiled
    w.audit = SimpleNamespace(append=lambda r: 1 / 0)
    assert w.publish(bp)["refusal"] is None
    w.kid = ""
    assert w.publish(bp)["refusal"] == "tools"
