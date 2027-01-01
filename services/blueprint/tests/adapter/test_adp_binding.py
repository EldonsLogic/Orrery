"""Component certification binding (contracts/engine-adapter.md 4.3, 4.4; ADP-C-074 to ADP-C-076; ADR-0106, BPL-086).

The 0.3.0 samples (contracts/examples/compiled-artifact-v0-3-*.json) are the 0.1.0 samples with artifactSchema 0.3.0
and each component bound to the fixture registry manifest of the same id and version (services/blueprint/fixtures/
registry: certification.level and the manifest digest), resealed. test_bound_samples_are_derived_from_the_0_1_0_samples
pins that derivation; the 0.1.0 samples keep their bytes and are named compiled-artifact-v0-1-*.json (ADR-0106 point 7).
"""
import copy
import json
from pathlib import Path

import pytest

from conftest import CheckedHarness, leaks, optional

from adapter import fake as F
from adapter import testkit as t
from adapter.contract import validator_for
from adapter.harness import FakeHarness

BLUEPRINT = Path(__file__).resolve().parents[2]
NAMES = ("add-field", "remove-field", "add-workflow-state")
ART = "urn:platform:contract:compiled-artifact:0.5.0"


def _manifests() -> dict:
    out = {}
    for f in sorted((BLUEPRINT / "fixtures" / "registry").glob("*.json")):
        m = json.loads(f.read_text(encoding="utf-8"))
        out[(m["id"], m["version"])] = m
    return out


def bind(sample: dict) -> dict:
    """The 0.3.0 counterpart of a 0.1.0 sample: same content, bound components, resealed (inverse first)."""
    from registry import manifest_digest  # the one digest definition the compiler uses (ADR-0106 point 2)
    mans, art = _manifests(), copy.deepcopy(sample)
    for a in (art, art.get("inverse")):
        if a is None:
            continue
        a["artifactSchema"] = "0.3.0"
        for c in a["components"]:
            m = mans[(c["id"], c["version"])]
            c["certificationLevel"] = m["certification"]["level"]
            c["manifestDigest"] = manifest_digest(m)
    return t.seal(art)


def bound(name: str) -> dict:
    return t.sample("v0-3-" + name)


def _with_level(art: dict, idx: int, level: str, where: str = "forward") -> dict:
    a = copy.deepcopy(art)
    (a if where == "forward" else a["inverse"])["components"][idx]["certificationLevel"] = level
    return t.seal(a)


def _site(h, site_class: str):
    """A site at revision 1 whose class is `site_class` (initial build applied as 0.1.0, contract 0.1)."""
    t.site_at_rev1(h, site_class=site_class)


def speaks_03(h) -> bool:
    """Whether the adapter under test speaks contract 0.3 (lists contract 0.3.x and artifact schema 0.3.0 together).
    An adapter that speaks only 0.1 or 0.2 (the engine adapter until ERP-046, ADR-0106 point 7) is still conformant."""
    caps = h.call("capabilities", t.ctx("platform"), {})["result"]
    speaks = any(v.split(".")[:2] == ["0", "3"] for v in caps["contractVersions"])
    assert speaks == ("0.3.0" in caps["artifactSchemaVersions"])
    return speaks


def refused_as_unsupported(h, r, before, events) -> bool:
    """For an adapter that does not speak 0.3: a 0.3.0 artifact is refused as unsupported_contract_version with no
    effect (4.3), and the caller stops there (no skip: the refusal is the conformant behaviour). False otherwise."""
    if speaks_03(h):
        return False
    assert t.code_of(r) == "unsupported_contract_version", r
    assert t.snapshot(h) == before and len(h.events()) == events
    return True


# ------------------------------------------------------------------ samples
def test_bound_samples_are_derived_from_the_0_1_0_samples():
    for name in NAMES:
        assert bound(name) == bind(t.sample(name)), name


def test_bound_samples_are_schema_valid_and_the_old_shape_is_refused():
    v = validator_for(ART)
    for name in NAMES:
        a = bound(name)
        assert not list(v.iter_errors(a)), name
        assert a["artifactSchema"] == a["inverse"]["artifactSchema"] == "0.3.0"
        old = t.sample(name)
        assert not list(v.iter_errors(old))  # 0.1.0 stays valid, without levels
        stripped = copy.deepcopy(a)
        del stripped["components"][0]["certificationLevel"]
        assert list(v.iter_errors(t.seal(stripped)))  # 0.3.0 requires the level
        leaked = copy.deepcopy(old)
        leaked["components"][0]["certificationLevel"] = "certified"
        assert list(v.iter_errors(t.seal(leaked)))  # 0.1.0 never carries one
        for key in ("certificationLevel", "manifestDigest"):  # the inverse part is bound the same way
            part = copy.deepcopy(a)
            del part["inverse"]["components"][0][key]
            assert list(v.iter_errors(t.seal(part))), (name, key)
        mixed = copy.deepcopy(a)
        mixed["inverse"] = copy.deepcopy(old["inverse"])  # 0.3.0 forward with a 0.1.0 inverse
        assert list(v.iter_errors(t.seal(mixed))), name
        mixed = copy.deepcopy(old)
        mixed["inverse"] = copy.deepcopy(a["inverse"])  # and the reverse
        assert list(v.iter_errors(t.seal(mixed))), name


def test_fake_level_table_equals_the_registry_table():
    from registry import ELIGIBLE_LEVELS
    assert F.ELIGIBLE_LEVELS == ELIGIBLE_LEVELS
    enum = json.loads((t.ROOT / "contracts" / "component.manifest.schema.json").read_text())
    levels = enum["properties"]["certification"]["properties"]["level"]["enum"]
    art = json.loads((t.ROOT / "contracts" / "compiled-artifact.schema.json").read_text())
    assert art["properties"]["components"]["items"]["properties"]["certificationLevel"]["enum"] == levels


# ------------------------------------------------------------------ ADP-C-074: version pairing
def test_adp_c_074_capabilities_list_the_0_3_pair(h):
    if not speaks_03(h):  # the pair is listed together or not at all; then a 0.3.0 artifact is refused
        _site(h, "sandbox")
        before, events = t.snapshot(h), len(h.events())
        assert refused_as_unsupported(h, t.plan(h, bound("add-field")), before, events)
        return
    r = h.call("capabilities", t.ctx(version="0.3.0"), {})
    assert r["ok"] and "0.3.0" in r["result"]["artifactSchemaVersions"]
    assert any(v.startswith("0.3.") for v in r["result"]["contractVersions"])


@pytest.mark.parametrize("version,name,bind_it", [("0.1.2", "add-field", True), ("0.2.0", "add-field", True),
                                                  ("0.3.0", "add-field", False)])
def test_adp_c_074_mixed_versions_are_refused(h, version, name, bind_it):
    _site(h, "sandbox")
    before = t.snapshot(h)
    art = bound(name) if bind_it else t.sample(name)
    r = h.call("plan", t.ctx(version=version), {"artifact": art})
    assert t.code_of(r) == "unsupported_contract_version"
    assert t.snapshot(h) == before


# ------------------------------------------------------------------ ADP-C-074: eligibility
def test_adp_c_074_bound_samples_apply_and_roll_back_on_a_sandbox_site(h):
    _site(h, "sandbox")
    a = bound("add-field")
    assert all(c["certificationLevel"] in F.ELIGIBLE_LEVELS["sandbox"] for c in a["components"])
    before, events = t.snapshot(h), len(h.events())
    if refused_as_unsupported(h, t.plan(h, a), before, events):
        return
    r = t.apply_artifact(h, a)
    assert r["ok"] and r["result"]["status"] == "applied", r
    r = t.rollback(h, a)
    assert r["ok"] and r["result"]["status"] == "applied", r


@pytest.mark.parametrize("op", ["plan", "preview", "apply", "rollback"])
@pytest.mark.parametrize("site_class,level,where", [("sandbox", "draft", "forward"), ("production", "tested", "forward"),
                                                    ("production", "reviewed", "forward"),
                                                    ("sandbox", "draft", "inverse"),
                                                    ("production", "tested", "inverse")])
def test_adp_c_074_a_level_below_the_site_class_is_refused(h, op, site_class, level, where):
    _site(h, site_class)
    ok = bound("add-field")
    for c in ok["components"] + ok["inverse"]["components"]:
        c["certificationLevel"] = "certified"  # every level allowed, so only the edited entry fails
    ok = t.seal(ok)
    a = _with_level(ok, 2, level, where)
    before, events = t.snapshot(h), len(h.events())
    if op == "rollback":
        r = t.rollback(h, a)
    elif op == "apply":
        r = h.call("apply", t.ctx(version="0.3.0"), {"idempotencyKey": t.key(), "artifact": a, "planToken": "pln_" + "a" * 40,
                                                     "approvals": {"changeApproved": t.ulid()}})
    else:
        r = t.plan(h, a, op=op)
    if refused_as_unsupported(h, r, before, events):
        return
    assert not r["ok"], r
    err = r["error"]
    assert err["code"] == "component_not_eligible" and err["retryable"] is False and err["stage"] == "validate"
    assert err["details"] == {"pointer": ("/components/2" if where == "forward" else "/inverse/components/2")}
    assert t.snapshot(h) == before and len(h.events()) == events
    # the same artifact with every level allowed passes this check
    assert t.code_of(t.plan(h, ok)) is None


def test_adp_c_074_details_never_echo_the_level_or_digest(h):
    _site(h, "production")
    a = bound("add-field")  # fixture levels are tested or reviewed: not production eligible
    before, events = t.snapshot(h), len(h.events())
    r = t.plan(h, a)
    if refused_as_unsupported(h, r, before, events):
        return
    text = json.dumps(r)
    assert r["error"]["code"] == "component_not_eligible"
    assert not any(c["manifestDigest"] in text for c in a["components"])
    assert "tested" not in text and "reviewed" not in text


def test_an_unknown_site_class_allows_nothing():
    fake = F.FakeAdapter()
    h = FakeHarness(fake)
    _site(h, "sandbox")
    fake.sites["t_alpha"].site_class = "staging"  # not a contract class: fail closed
    assert t.code_of(t.plan(h, bound("add-field"))) == "component_not_eligible"
    r = t.plan(h, t.sample("add-field"))  # a pre-binding artifact too, even with require_binding off
    assert t.code_of(r) == "component_not_eligible" and r["error"]["details"] == {"pointer": "/components"}


# ------------------------------------------------------------------ ADP-C-075: pre-binding artifacts on production
OPS = ["plan", "preview", "apply", "rollback"]


def _call(h, op: str, art: dict, tenant: str = "t_alpha"):
    """One call of `op` carrying `art` at the contract version its schema pairs with (4.3); apply with a stand-in token,
    since eligibility is checked before the token (4.4 "When")."""
    if op == "rollback":
        return t.rollback(h, art, tenant=tenant)
    if op == "apply":
        return h.call("apply", t.ctx(tenant, version=t._version(art)), {"idempotencyKey": t.key(), "artifact": art,
                                                                "planToken": "pln_" + "a" * 40,
                                                                "approvals": {"changeApproved": t.ulid()}})
    return t.plan(h, art, tenant=tenant, op=op)


def _pre_binding_samples(h) -> list[dict]:
    """The pre-binding artifacts ADP-C-075 covers: schema 0.1.0, and 0.2.0 when the adapter lists it (otherwise
    ADP-C-072 already refuses a 0.2.0 artifact as `unsupported_contract_version`)."""
    arts = [t.sample("add-field")]
    if "0.2.0" in h.call("capabilities", t.ctx("platform"), {})["result"]["artifactSchemaVersions"]:
        a = t.sample("add-field")
        a["artifactSchema"] = a["inverse"]["artifactSchema"] = "0.2.0"
        arts.append(t.seal(a))
    return arts


def _pre_binding_refused(h, op: str, tenant: str = "t_alpha", who: str = ""):
    """ADP-C-075 on a production site that holds no artifact (an initial build of 0.1.0 would itself be refused).
    `who` prefixes each failure message, so a failure names the instance that did not refuse."""
    assert t.provision(h, tenant=tenant, site_class="production")["ok"]
    for art in _pre_binding_samples(h):
        schema = f"{who}schema {art['artifactSchema']}"
        before, events = t.snapshot(h, tenant), len(h.events())
        r = _call(h, op, art, tenant)
        assert not r["ok"], (schema, r)
        err = r["error"]
        assert err["code"] == "component_not_eligible" and err["retryable"] is False and err["stage"] == "validate", \
            (schema, err)
        assert err["details"] == {"pointer": "/components"}, (schema, err)
        assert t.snapshot(h, tenant) == before and len(h.events()) == events, f"{schema}: not without effect"


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_pre_binding_artifact_on_production(h, op):
    """Shared suite: runs against any harness. requires_binding() (15.1) says whether the adapter makes ADP-C-075 a
    MUST; when it does not (the default fake, the engine adapter until ERP-046 and its whole-suite test build with the
    refusal off after it), the pre-binding artifact still plans. A refusing build runs only `-k adp_c_075`: the rest of
    the suite applies 0.1.0 samples to production sites (contract ADP-C-075). In that run the production-like instance
    (`without_test_hooks()`, ADP-C-069) must refuse too, so the refusal is never only a test-build switch."""
    if h.requires_binding():
        _pre_binding_refused(h, op)
        prod = CheckedHarness(optional(h.without_test_hooks))  # the same response checks as every other call
        try:
            assert prod.requires_binding(), "the production build must be the refusing one (ADP-C-075)"
            # a new tenant: the instance may share the adapter's store
            _pre_binding_refused(prod, op, tenant="t_beta", who="the production-like instance did not refuse, ")
            for event in prod.events():
                assert not leaks(event), event
        finally:
            h.reset()  # not prod.reset(): a no-hooks instance may refuse it; the test build clears the store it may share
        return
    t.site_at_rev1(h, site_class="production")
    assert t.code_of(t.plan(h, t.sample("add-field"), op="preview" if op == "preview" else "plan")) is None


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_pre_binding_artifact_refused_on_production_when_required(op):
    h = FakeHarness(F.FakeAdapter(require_binding=True))
    assert h.requires_binding() and h.without_test_hooks().requires_binding()
    _pre_binding_refused(h, op)


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_shared_case_passes_a_build_whose_production_instance_refuses(op):
    test_adp_c_075_pre_binding_artifact_on_production(FakeHarness(F.FakeAdapter(require_binding=True)), op)


class _TestBuildOnlyRefusal(FakeHarness):
    """A refusing harness whose production-like instance does not refuse: the refusal is a test-build switch only."""

    def without_test_hooks(self):
        return FakeHarness(F.FakeAdapter(test_hooks=False), self.default_tenant)


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_shared_case_fails_when_only_the_test_build_refuses(op):
    with pytest.raises(AssertionError, match="production build must be the refusing one"):
        test_adp_c_075_pre_binding_artifact_on_production(_TestBuildOnlyRefusal(F.FakeAdapter(require_binding=True)), op)


class _ClaimsButAccepts(FakeHarness):
    """The production-like instance says it requires binding but its adapter accepts pre-binding artifacts."""

    def without_test_hooks(self):
        inner = FakeHarness(F.FakeAdapter(test_hooks=False), self.default_tenant)
        inner.requires_binding = lambda: True
        return inner


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_shared_case_fails_when_the_production_instance_accepts(op):
    with pytest.raises(AssertionError, match="production-like instance did not refuse"):
        test_adp_c_075_pre_binding_artifact_on_production(_ClaimsButAccepts(F.FakeAdapter(require_binding=True)), op)


class _Refuses010Only(FakeHarness):
    """Refuses a 0.1.0 artifact on production but accepts a 0.2.0 one: the downgrade ADR-0106 names, by one schema."""

    def call(self, operation, context, input):  # noqa: A002
        art = input.get("artifact") or input.get("forwardArtifact") or {}
        self.adapter.require_binding = art.get("artifactSchema") != "0.2.0"
        return self.adapter.call(operation, context, input)

    def requires_binding(self):
        return True

    def without_test_hooks(self):
        return _Refuses010Only(F.FakeAdapter(test_hooks=False, require_binding=True), self.default_tenant)


class _ProductionOnly010(FakeHarness):
    """The test build refuses both schemas; only the production-like instance lets a 0.2.0 artifact through."""

    def without_test_hooks(self):
        return _Refuses010Only(F.FakeAdapter(test_hooks=False, require_binding=True), self.default_tenant)


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_shared_case_fails_when_a_0_2_0_artifact_passes(op):
    assert "0.2.0" in F.ARTIFACT_SCHEMA_VERSIONS  # the fake lists 0.2.0, so the 0.2.0 leg runs
    with pytest.raises(AssertionError, match="schema 0.2.0"):
        test_adp_c_075_pre_binding_artifact_on_production(_Refuses010Only(F.FakeAdapter(require_binding=True)), op)
    with pytest.raises(AssertionError, match="production-like instance did not refuse"):
        test_adp_c_075_pre_binding_artifact_on_production(_ProductionOnly010(F.FakeAdapter(require_binding=True)), op)


class _LeakingRefusal(FakeHarness):
    """The production-like instance refuses correctly but names the engine in its error message (ADR-0016)."""

    def call(self, operation, context, input):  # noqa: A002
        r = self.adapter.call(operation, context, input)
        if not r["ok"] and r["error"]["code"] == "component_not_eligible":
            r["error"]["message"] = "refused by frappe"
        return r


class _ProductionLeaks(FakeHarness):
    def without_test_hooks(self):
        return _LeakingRefusal(F.FakeAdapter(test_hooks=False, require_binding=True), self.default_tenant)


@pytest.mark.parametrize("op", OPS)
def test_adp_c_075_production_instance_responses_get_the_suite_checks(op):
    with pytest.raises(AssertionError, match="breaks its schema|leaks"):
        test_adp_c_075_pre_binding_artifact_on_production(_ProductionLeaks(F.FakeAdapter(require_binding=True)), op)


def test_adp_c_075_sandbox_keeps_pre_binding_artifacts():
    hs = FakeHarness(F.FakeAdapter(require_binding=True))
    _site(hs, "sandbox")
    assert t.code_of(t.plan(hs, t.sample("add-field"))) is None


def test_the_base_harness_does_not_require_binding():
    from adapter.harness import AdapterHarness
    assert AdapterHarness.requires_binding(FakeHarness()) is False  # the default, for harnesses that predate 0.3.0
    assert FakeHarness().requires_binding() is False


@pytest.mark.parametrize("site_class,refused", [("production", True), ("sandbox", False)])
def test_rollback_of_an_applied_pre_binding_artifact_once_binding_is_required(site_class, refused):
    """Contract 4.4: the refusal covers rollback, decided by the forward artifact's schema. A 0.1.0 artifact applied
    before the adapter required binding can no longer be rolled back on a production site; sandbox is unaffected."""
    fake = F.FakeAdapter()
    h = FakeHarness(fake)
    _site(h, site_class)
    a = t.sample("add-field")
    assert t.apply_artifact(h, a)["result"]["status"] == "applied"
    fake.require_binding = True
    before, events = t.snapshot(h), len(h.events())
    r = t.rollback(h, a)
    if not refused:
        assert r["ok"] and r["result"]["status"] == "applied", r
        return
    assert not r["ok"] and r["error"]["code"] == "component_not_eligible", r
    assert r["error"]["details"] == {"pointer": "/components"}
    assert t.snapshot(h) == before and len(h.events()) == events


# ------------------------------------------------------------------ ADP-C-076: duplicate or unsorted component ids
def _bad_ids(art: dict, kind: str, where: str) -> dict:
    a = copy.deepcopy(art)
    comps = (a if where == "forward" else a["inverse"])["components"]
    if kind == "duplicate":
        dup = copy.deepcopy(comps[0])
        dup["certificationLevel"] = "certified"
        comps.insert(1, dup)  # same id twice: a map keyed by id would let one shadow the other
    else:
        comps[0], comps[1] = comps[1], comps[0]
    return t.seal(a)


@pytest.mark.parametrize("op", ["plan", "preview", "apply", "rollback"])
@pytest.mark.parametrize("kind", ["duplicate", "unsorted"])
@pytest.mark.parametrize("site_class,where", [("sandbox", "forward"), ("sandbox", "inverse"),
                                              ("production", "forward"), ("production", "inverse")])
def test_adp_c_076_duplicate_or_unsorted_ids_are_refused_before_any_level(h, op, kind, site_class, where):
    _site(h, site_class)
    a = _bad_ids(bound("add-field"), kind, where)  # on production the fixture levels are not eligible either
    before, events = t.snapshot(h), len(h.events())
    if op == "rollback":
        r = t.rollback(h, a)
    elif op == "apply":
        r = h.call("apply", t.ctx(version="0.3.0"), {"idempotencyKey": t.key(), "artifact": a, "planToken": "pln_" + "a" * 40,
                                                     "approvals": {"changeApproved": t.ulid()}})
    else:
        r = t.plan(h, a, op=op)
    if refused_as_unsupported(h, r, before, events):
        return
    assert not r["ok"], r
    assert r["error"]["code"] == "invalid_request"
    assert r["error"]["details"] == {"fields": ["/components" if where == "forward" else "/inverse/components"]}
    assert t.snapshot(h) == before and len(h.events()) == events


def test_an_unknown_site_class_refuses_a_bound_artifact_without_components():
    fake = F.FakeAdapter()
    h = FakeHarness(fake)
    _site(h, "sandbox")
    fake.sites["t_alpha"].site_class = "staging"
    a = copy.deepcopy(bound("add-field"))
    a["components"], a["inverse"]["components"] = [], []
    assert t.code_of(t.plan(h, t.seal(a))) == "component_not_eligible"


@pytest.mark.parametrize("name", ["enable", "configure", "disable", "enable-new-entities"])
def test_adp_c_079_an_adapter_without_0_5_refuses_a_module_artifact(h, name):
    """4.3 since contract 0.5.0 (ADR-0187): at every stated contract version, for the four operations, no effect."""
    t.site_at_rev1(h)
    caps = h.call("capabilities", t.ctx("platform"), {})["result"]
    speaks = any(v.split(".")[:2] == ["0", "5"] for v in caps["contractVersions"])
    assert speaks == ("0.5.0" in caps["artifactSchemaVersions"])
    if speaks:
        return  # it then owes the rest of ADP-C-079 to ADP-C-081
    refuses_modules(h, name)


@pytest.mark.parametrize("name", ["enable", "configure", "disable", "enable-new-entities"])
def test_adp_c_079_the_test_adapter_without_0_5_in_its_lists_refuses_too(name):
    """The lists alone decide: the same code, with the lists it had before 0.5.0."""
    class Before05(F.FakeAdapter):
        contract_versions = F.CONTRACT_VERSIONS[:-1]
        artifact_schemas = F.ARTIFACT_SCHEMA_VERSIONS[:-1]

    h = CheckedHarness(FakeHarness(Before05()))
    t.site_at_rev1(h)
    caps = h.call("capabilities", t.ctx("platform"), {})["result"]
    assert "module" not in caps["exportedProperties"] and not [k for k in caps["stepKinds"] if k["kind"].startswith("module.")]
    refuses_modules(h, name)


def refuses_modules(h, name):
    art = json.loads((BLUEPRINT.parents[1] / "contracts" / "examples" /
                      f"compiled-artifact-v0-5-module-{name}.json").read_text(encoding="utf-8"))
    before, events = t.snapshot(h), len(h.events())
    for version in ("0.5.0", "0.3.0", "0.1.2"):
        for op, body in (("plan", {"artifact": art}), ("preview", {"artifact": art}),
                         ("apply", {"artifact": art, "idempotencyKey": t.key(), "planToken": "x" * 32,
                                    "approvals": {"changeApproved": t.ulid(), "teamReviewed": t.ulid()}}),
                         ("rollback", {"forwardArtifact": art, "idempotencyKey": t.key(), "reason": "owner_request",
                                       "approvals": {"rollbackApproved": t.ulid()}})):
            r = h.call(op, t.ctx(version=version), body)
            assert t.code_of(r) == "unsupported_contract_version", (op, version, r)
    assert t.snapshot(h) == before and len(h.events()) == events
