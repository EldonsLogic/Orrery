"""ERP-046: component certification binding in the engine adapter (contracts/engine-adapter.md 4.3, 4.4, 9.4 item 6;
ADP-C-074 to ADP-C-076, ADP-C-075 as a MUST; ADR-0106, Q-297). Offline, on the in-memory adapter (no engine).

The shared suite proves the same items through the harness: run (1) is the whole suite against make_harness (the test
build, refusal off by name), the CI step "Engine adapter conformance suite"; run (2) is test_adp_c_075_run_2 below.

The refusal is on by default in every build, test builds included (ERP-046). A test here switches it off only by name
(make_old_sample_adapter) and only where a pre-binding artifact must reach a production site; production sites
otherwise start from the bound initial build.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from change_engine.adapter import contracts_support as cs
from change_engine.adapter import engine as engine_mod
from change_engine.adapter import frappe_backend as engine_backend
from change_engine.adapter.engine import STEP_KINDS, ChangeEngineAdapter, HooksDisabled
from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver
from change_engine.adapter.harness import (
    ChangeEngineHarness, make_frappe_adapter, make_frappe_harness, make_harness, make_old_sample_adapter,
)
from change_engine.adapter.store_api import StoreRefused
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.tests.erp_046_harness import DurableStandIn, make_refusing_harness
from change_engine.tests.test_bpl_012_engine_adapter import REPO_ROOT, _ctx, _load_example, _make_initial_build, _seal

OPS = ["plan", "preview", "apply", "rollback"]
ULID = "01J00000000000000000000002"
_keys = {"n": 0}


def ctx(tenant="t_alpha", version="0.1.2"):
    return {**_ctx(tenant), "contractVersion": version}


def key() -> str:
    _keys["n"] += 1
    return f"idem_erp046_{_keys['n']:08d}"


def call(a, op, art, tenant="t_alpha", token=None):
    """`op` carrying `art` at the contract version its schema pairs with (4.3); apply and rollback with every approval
    and, unless given, a stand-in plan token: eligibility is checked before the token (4.4 "When")."""
    c = ctx(tenant, "0.3.0" if art.get("artifactSchema") == "0.3.0" else "0.1.2")
    if op in ("plan", "preview"):
        return a.call(op, c, {"artifact": art})
    if op == "apply":
        return a.call(op, c, {"idempotencyKey": key(), "artifact": art, "planToken": token or "pln_" + "a" * 40,
                              "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}})
    return a.call(op, c, {"idempotencyKey": key(), "forwardArtifact": art, "reason": "owner_request",
                          "approvals": {"rollbackApproved": ULID, "gateApproved": ULID}})


def apply(a, art, tenant="t_alpha"):
    plan = call(a, "plan", art, tenant)
    assert plan["ok"], plan
    return call(a, "apply", art, tenant, token=plan["result"]["planToken"])


def provision(a, tenant="t_alpha", site_class="production"):
    r = a.call("provision_site", ctx(tenant), {"idempotencyKey": key(), "countryPack": "sa", "siteClass": site_class,
                                               "engineTarget": {"adapter": "change_engine", "versionSet": "set-example"},
                                               "blueprintId": "example-trading-001"})
    assert r["ok"], r


def at_rev1(a, tenant="t_alpha", site_class="production", initial=None):
    """Rev 1 from the initial build; on a production site the bound (0.3.0) one, which the default build accepts."""
    provision(a, tenant, site_class)
    if initial is None:
        initial = bound_initial() if site_class == "production" else _make_initial_build()
    out = apply(a, initial, tenant)
    assert out["ok"] and out["result"]["status"] == "applied", out


def snapshot(a, tenant="t_alpha"):
    """Section 14 "no effect": export, retained and site status unchanged; events are counted separately."""
    return json.dumps([a.call(op, ctx(tenant), {}).get("result") for op in ("export_config", "site_status")], sort_keys=True)


def pre_binding(name="add-field"):
    return _load_example(f"compiled-artifact-v0-1-{name}.json")


def bound(level="certified", name="add-field"):
    """The 0.3.0 sample, every level (forward and inverse) set to `level` (None keeps the fixture levels)."""
    art = _load_example(f"compiled-artifact-v0-3-{name}.json")
    for comp in art["components"] + art["inverse"]["components"] if level else ():
        comp["certificationLevel"] = level
    return _seal(art)


def bound_initial(level="certified"):
    art = copy.deepcopy(_make_initial_build())
    art["artifactSchema"], art["components"] = "0.3.0", bound(level)["components"]
    return _seal(art)


def with_level(art, idx, level, where="forward"):
    art = copy.deepcopy(art)
    (art if where == "forward" else art["inverse"])["components"][idx]["certificationLevel"] = level
    return _seal(art)


def refused(r, code="component_not_eligible", **details):
    assert not r["ok"], r
    err = r["error"]
    assert (err["code"], err["stage"], err["retryable"], err.get("details")) == (code, "validate", False, details), err


def refused_without_effect(a, op, art, code="component_not_eligible", tenant="t_alpha", **details):
    before, events = snapshot(a, tenant), len(a.events())
    r = call(a, op, art, tenant)
    refused(r, code, **details)
    assert snapshot(a, tenant) == before and len(a.events()) == events, "not without effect"
    return r


# ------------------------------------------------------------------ 4.3: the 0.3 pair (ADP-C-074)
def test_capabilities_list_the_0_3_pair_not_0_2_and_never_the_switch():
    caps = ChangeEngineAdapter(test_hooks=True).call("capabilities", ctx("platform"), {})["result"]
    assert "0.3.0" in caps["artifactSchemaVersions"] and any(v.startswith("0.3.") for v in caps["contractVersions"])
    assert "0.2.0" not in caps["artifactSchemaVersions"] and not any(v.startswith("0.2.") for v in caps["contractVersions"])
    assert "require_binding" not in json.dumps(caps)


@pytest.mark.parametrize("version,shape", [("0.3.0", "pre"), ("0.1.2", "bound"), ("0.2.0", "bound"), ("0.2.0", "pre")])
def test_contract_and_artifact_minors_must_match(version, shape):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox")
    before, events = snapshot(a), len(a.events())
    r = a.call("plan", ctx(version=version), {"artifact": bound() if shape == "bound" else pre_binding()})
    assert not r["ok"] and r["error"]["code"] == "unsupported_contract_version", r
    assert snapshot(a) == before and len(a.events()) == events


# ------------------------------------------------------------------ 4.4: levels (ADP-C-074)
@pytest.mark.parametrize("site_class,level", [("sandbox", None), ("sandbox", "tested"), ("production", "certified"),
                                              ("production", "regulated")])
def test_an_eligible_bound_artifact_applies_and_rolls_back(site_class, level):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class=site_class)
    art = bound(level)
    for op in ("apply", "rollback"):
        out = apply(a, art) if op == "apply" else call(a, op, art)
        assert out["ok"] and out["result"]["status"] == "applied", (op, out)


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("site_class,level,where", [
    ("sandbox", "draft", "forward"), ("sandbox", "draft", "inverse"), ("production", "tested", "forward"),
    ("production", "reviewed", "forward"), ("production", "tested", "inverse"), ("production", "draft", "inverse")])
def test_a_level_below_the_site_class_is_refused(op, site_class, level, where):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class=site_class)
    art = with_level(bound(), 2, level, where)
    r = refused_without_effect(a, op, art, pointer="/components/2" if where == "forward" else "/inverse/components/2")
    text = json.dumps(r)  # details never carry the level or the digest
    assert level not in text and not any(c["manifestDigest"] in text for c in art["components"])


def test_a_bound_component_without_its_level_or_digest_is_refused(monkeypatch):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    missing = copy.deepcopy(bound())
    del missing["components"][0]["certificationLevel"]
    assert call(a, "plan", _seal(missing))["error"]["code"] == "invalid_request"  # the 0.3.0 schema requires both
    monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)  # no schema validator: the check alone fails closed
    for where, drop in (("forward", "certificationLevel"), ("forward", "manifestDigest"), ("inverse", "manifestDigest")):
        art = copy.deepcopy(bound())
        del (art if where == "forward" else art["inverse"])["components"][1][drop]
        refused_without_effect(a, "plan", _seal(art), pointer=("/components/1" if where == "forward" else "/inverse/components/1"))


def test_integrity_and_target_are_checked_first_then_eligibility_before_the_site():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    bad = with_level(bound(), 0, "draft")
    forged = copy.deepcopy(bad)
    forged["artifactId"] = "art_" + "0" * 32
    assert call(a, "plan", forged)["error"]["code"] == "artifact_integrity_failed"
    other = copy.deepcopy(bad)
    other["engineTarget"]["versionSet"] = other["inverse"]["engineTarget"]["versionSet"] = "set-example-2"
    assert call(a, "plan", _seal(other))["error"]["code"] == "unsupported_engine_target"
    foreign = copy.deepcopy(bad)  # another Blueprint and base: eligibility answers before the site checks do
    foreign["blueprint"]["id"] = foreign["inverse"]["blueprint"]["id"] = "other-blueprint-001"
    refused_without_effect(a, "plan", _seal(foreign), pointer="/components/0")


def _set_class(a, tenant, site_class):
    """Through the store: every call reads the site from it."""
    site = a.store.get_site(tenant)
    site.site_class = site_class
    a.store.save_site(site)


@pytest.mark.parametrize("op", OPS)
def test_an_unknown_site_class_allows_nothing(op):
    a = make_old_sample_adapter()  # refusal off by name, so the class alone refuses (also the 0.1.0 artifact below)
    at_rev1(a, site_class="sandbox")
    _set_class(a, "t_alpha", "staging")
    empty = copy.deepcopy(bound())
    empty["components"], empty["inverse"]["components"] = [], []
    for art in (bound(), _seal(empty), pre_binding()):
        if op in ("apply", "rollback"):  # ERP-022: the caller check refuses a change on an unknown class first
            before, events = snapshot(a, "t_alpha"), len(a.events())
            r = call(a, op, art, "t_alpha")
            assert not r["ok"], r
            assert (r["error"]["code"], r["error"]["stage"], r["error"]["retryable"]) == (
                "permission_denied", "authorize", False), r["error"]
            assert snapshot(a, "t_alpha") == before, "not without effect"
            assert [e["type"] for e in a.events()[events:]] == ["permission.denied"]
        else:
            refused_without_effect(a, op, art, pointer="/components")


# ------------------------------------------------------------------ ADP-C-076: ids before any level
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("kind", ["duplicate", "unsorted"])
@pytest.mark.parametrize("where", ["forward", "inverse"])
def test_duplicate_or_unsorted_ids_are_refused_before_any_level(op, kind, where):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)  # production: every `tested` level below would be refused too
    art = copy.deepcopy(bound("tested"))
    comps = (art if where == "forward" else art["inverse"])["components"]
    if kind == "duplicate":
        comps.insert(1, {**comps[0], "certificationLevel": "certified"})
    else:
        comps[0], comps[1] = comps[1], comps[0]
    refused_without_effect(a, op, _seal(art), "invalid_request",
                           fields=["/components" if where == "forward" else "/inverse/components"])


# ------------------------------------------------------------------ ADP-C-075 (MUST): pre-binding artifacts on production
def _refusing_builds():
    return [ChangeEngineAdapter(test_hooks=True), ChangeEngineAdapter(test_hooks=True, require_binding=True),
            ChangeEngineAdapter(environment="dev"), ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"))]


@pytest.mark.parametrize("op", OPS)
def test_pre_binding_artifact_refused_on_production(op):
    for a in _refusing_builds():
        provision(a)
        for art in (pre_binding(), _make_initial_build()):
            refused_without_effect(a, op, art, pointer="/components")


def test_sandbox_keeps_pre_binding_artifacts_when_binding_is_required():
    a = ChangeEngineAdapter(test_hooks=True, require_binding=True)
    at_rev1(a, site_class="sandbox")
    assert apply(a, pre_binding())["result"]["status"] == "applied"


def test_production_configuration_builds_applies_and_rolls_back_bound_artifacts():
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"))
    at_rev1(a, initial=bound_initial())
    assert apply(a, bound())["result"]["status"] == "applied"
    assert call(a, "rollback", bound())["result"]["status"] == "applied"


@pytest.mark.parametrize("site_class,is_refused", [("production", True), ("sandbox", False)])
def test_rollback_of_an_applied_pre_binding_artifact_once_binding_is_required(tmp_path, site_class, is_refused):
    """Contract 4.4 hazard: the forward artifact's schema decides, so a 0.1.0 artifact applied on a production site
    before the refusal can no longer be rolled back through the adapter (the way back is a new bound artifact)."""
    db = str(tmp_path / "adapter.db")
    before_binding = make_old_sample_adapter(db_path=db)  # off by name: stands for an adapter from before the refusal
    at_rev1(before_binding, site_class=site_class, initial=_make_initial_build())
    assert apply(before_binding, pre_binding())["result"]["status"] == "applied"
    a = ChangeEngineAdapter(test_hooks=True, db_path=db)  # the same store, the default build: refusing
    if is_refused:
        refused_without_effect(a, "rollback", pre_binding(), pointer="/components")
    else:
        out = call(a, "rollback", pre_binding())
        assert out["ok"] and out["result"]["status"] == "applied", out


def test_the_refusal_switch_exists_in_test_builds_only():
    assert all(a.require_binding is True for a in _refusing_builds())
    assert make_old_sample_adapter().require_binding is False  # the one named way off, a test build
    for kwargs in ({"environment": "dev"}, {"environment": "test"}, {"test_hooks": False, "environment": "test"},
                   {"environment": "production", "store": DurableStandIn("t_alpha")}):
        with pytest.raises(ValueError):
            ChangeEngineAdapter(require_binding=False, **kwargs)


def test_the_refusal_is_on_by_default_in_every_build(monkeypatch):
    """ERP-046: no argument, a test build, a dev build and the production configuration all refuse; so do the
    factories, except the ADP-C-075 run (1) harnesses, which switch it off by name."""
    monkeypatch.delenv("CHANGE_ENGINE_ENV", raising=False)
    unset = ChangeEngineAdapter(test_hooks=True)
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")  # the offline engine simulator needs dev or test (ERP-027)
    builds = [unset, ChangeEngineAdapter(test_hooks=True, environment="test"),
              ChangeEngineAdapter(environment="dev"), ChangeEngineAdapter(environment="test"),
              ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha")),
              make_frappe_adapter(simulated=True, test_hooks=True), ChangeEngineHarness().adapter]
    assert all(a.require_binding is True for a in builds)
    assert make_harness().requires_binding() is False and make_frappe_harness().requires_binding() is False
    for a in builds[:4]:  # a production site on each non-production build: the pre-binding artifact is refused
        provision(a)
        refused_without_effect(a, "plan", pre_binding(), pointer="/components")


@pytest.mark.parametrize("odd", [None, 0, 0.0, "", "false", "False", "0", [], "off"])
def test_none_and_odd_values_leave_the_refusal_on(monkeypatch, odd):
    """Only the literal False switches it off: any other value, falsy or not, leaves it on in every build."""
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    for a in (ChangeEngineAdapter(test_hooks=True, require_binding=odd),
              ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), require_binding=odd),
              make_frappe_adapter(simulated=True, test_hooks=True, require_binding=odd)):
        assert a.require_binding is True


@pytest.mark.parametrize("env", ["production", "", "  ", "staging", "prod", "unknown"])
def test_the_switch_is_refused_where_the_environment_is_production_or_unknown(monkeypatch, env):
    """Empty or unknown environments count as production (ADR-0041): there test hooks, and so the switch, are refused,
    whether the environment comes as an argument or from CHANGE_ENGINE_ENV."""
    with pytest.raises(StoreRefused):
        ChangeEngineAdapter(test_hooks=True, environment=env, require_binding=False)
    with pytest.raises(StoreRefused):
        make_old_sample_adapter(environment=env)
    with pytest.raises((ValueError, StoreRefused)):
        ChangeEngineAdapter(environment=env, store=DurableStandIn("t_alpha"), require_binding=False)
    monkeypatch.setenv("CHANGE_ENGINE_ENV", env)
    with pytest.raises(StoreRefused):
        make_old_sample_adapter()


@pytest.mark.parametrize("hooks", [False, None, 0])
def test_the_switch_needs_test_hooks(monkeypatch, hooks):
    """A build without test hooks cannot switch it off."""
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    with pytest.raises(ValueError):
        ChangeEngineAdapter(test_hooks=hooks, environment="test", require_binding=False)
    with pytest.raises(ValueError):
        make_frappe_adapter(simulated=True, test_hooks=hooks, require_binding=False)
    monkeypatch.delenv("CHANGE_ENGINE_ENV")
    with pytest.raises(ValueError):  # no hooks, with a production store
        ChangeEngineAdapter(test_hooks=hooks, store=DurableStandIn("t_alpha"), require_binding=False)


def test_harness_reports_the_adapter_flag_and_builds_the_production_instance():
    assert make_harness().requires_binding() is False  # run (1), off by name
    assert make_harness().without_test_hooks().requires_binding() is True
    assert ChangeEngineHarness().requires_binding() is True  # a harness given no adapter gets the default
    h = make_refusing_harness()  # run (2)
    prod = h.without_test_hooks()
    assert h.requires_binding() is True and prod.requires_binding() is True
    provision(prod, "t_beta")
    built = prod.adapter_for("t_beta")
    assert built.test_hooks is False and built.store.bound_tenant == "t_beta" and built.store.production_grade
    refused(call(prod, "plan", pre_binding(), "t_beta"), pointer="/components")
    with pytest.raises(HooksDisabled):
        prod.fault("execute", step_seq=1)


def test_adp_c_075_run_2():
    """Contract ADP-C-075 run (2): only the ADP-C-075 cases of the shared suite, plus ADP-C-069 (no fault hooks on the
    production-like instance), against the refusing build, whose without_test_hooks() instance is the production
    configuration (see erp_046_harness). The shared case's four operations and ADP-C-069 are named: they are the cases
    that run against the engine's build; the other selected ADP-C-075 cases test the suite itself on the fake (Eldon F6)."""
    env = {**os.environ, "ADAPTER_HARNESS": "change_engine.tests.erp_046_harness:make_refusing_harness",
           "PYTHONPATH": os.pathsep.join(str(REPO_ROOT / p) for p in ("services/blueprint", "apps/engine/change_engine"))}
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "-k",
                          "adp_c_075 or adp_c_069", "services/blueprint/tests/adapter"], cwd=REPO_ROOT, env=env,
                         capture_output=True, text=True, timeout=900)
    assert out.returncode == 0, out.stdout[-4000:] + out.stderr[-2000:]
    assert int(re.search(r"(\d+) passed", out.stdout).group(1)) >= 30 and "skipped" not in out.stdout, out.stdout[-2000:]
    passed = set(re.findall(r"^PASSED \S+::(\S+)", out.stdout, re.M))
    named = {f"test_adp_c_075_pre_binding_artifact_on_production[{op}]" for op in OPS}
    assert named | {"test_adp_c_069_no_fault_hooks_in_production"} <= passed, sorted(passed)


# ------------------------------------------------------------------ 9.4 item 6: owed with contract 0.3 (4.3)
def _reorder(order, previous):
    return {"seq": 0, "phase": 6, "kind": "field.reorder", "subject": {"kind": "entity", "id": "customer", "parents": []},
            "pointer": "/entities/customer/fields", "impact": "cosmetic", "ddlImpact": "none", "reversible": True,
            "params": {"order": order, "previousOrder": previous}, "sourceOps": ["/entities/customer/fields"]}


def test_a_reorder_must_list_exactly_the_keys_active_when_it_runs():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox")
    keys = ["customer_name", "vat_number", "phone", "credit_limit"]
    add = pre_binding()
    new = copy.deepcopy(add["steps"][0])  # field.add payment_terms_days, phase 5: active before the phase 6 reorder

    def last(*steps):
        art = copy.deepcopy(add)
        art["steps"], art["postConditions"] = [dict(s, seq=i) for i, s in enumerate(copy.deepcopy(steps), 1)], []
        r = call(a, "plan", _seal(art))
        assert r["ok"], r
        return r["result"]["steps"][-1].get("reasonCode")

    assert last(_reorder(keys[::-1], keys)) != "definition_conflict"
    assert last(new, _reorder(["payment_terms_days"] + keys, keys + ["payment_terms_days"])) != "definition_conflict"
    for steps in ([_reorder(keys[1:], keys)], [_reorder(keys + ["not_there"], keys)], [new, _reorder(keys, keys)]):
        assert last(*steps) == "definition_conflict", steps


def test_option_order_is_keyed_by_value_and_an_unmodelled_site_fails_closed():
    trial = SimpleNamespace(config={"entities": [{"id": "item", "fields": [
        {"id": "unit", "options": [{"value": "piece", "id": 7}, {"value": "carton", "id": 8}]}]}]})
    step = {"kind": "option.reorder", "pointer": "/entities/item/fields/unit/options", "params": {"order": ["carton", "piece"]}}
    assert ChangeEngineAdapter._order_is_active(trial, step) is True
    assert ChangeEngineAdapter._order_is_active(trial, dict(step, params={"order": ["8", "7"]})) is False
    assert ChangeEngineAdapter._order_is_active(None, step) is False


# ------------------------------------------------------------------ RULES 42 fix round 1: the artifact checked is the one run
_ART_KEY = {"plan": "artifact", "preview": "artifact", "apply": "artifact", "rollback": "forwardArtifact"}


@pytest.fixture(params=["schema", "schemaless"])
def build(request, monkeypatch):
    """Both builds: with the schema validator, and without it (the engine image has no jsonschema)."""
    if request.param == "schemaless":
        monkeypatch.setattr(cs, "_validator_for", lambda _ref: None)
    else:  # the schema build must really validate, or it would pass as the schema-less one
        assert cs._validator_for(cs.schema_urn(cs.SCHEMA_OF["rollback"][0]) + "#/$defs/" + cs.SCHEMA_OF["rollback"][1])
    return request.param


def _production_at_rev2():
    """The production configuration (no hooks, binding required) with the bound sample applied."""
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"))
    at_rev1(a, initial=bound_initial())
    assert apply(a, bound())["result"]["status"] == "applied"
    return a


def _inputs(op, art, version="0.3.0"):
    c = ctx(version=version)
    if op in ("plan", "preview"):
        return c, {"artifact": art}
    if op == "apply":
        return c, {"idempotencyKey": key(), "artifact": art, "planToken": "pln_" + "a" * 40,
                   "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}}
    return c, {"idempotencyKey": key(), "forwardArtifact": art, "reason": "owner_request",
               "approvals": {"rollbackApproved": ULID, "gateApproved": ULID}}


def _refused_raw(a, op, c, inp, code, **details):
    before, events, applied = snapshot(a), len(a.events()), a.store.get_site("t_alpha").applied
    r = a.call(op, c, inp)
    assert not r["ok"], r
    err = r["error"]
    assert (err["code"], err["stage"], err["retryable"], err.get("details")) == (code, "validate", False, details or None), err
    assert snapshot(a) == before and len(a.events()) == events and a.store.get_site("t_alpha").applied == applied


def _tampered(art):
    """The applied artifact's id kept, its content hash wrong and its inverse level `draft`: nothing may run it."""
    bad = copy.deepcopy(art)
    bad["inverse"]["components"][0]["certificationLevel"] = "draft"
    bad["integrity"]["contentHash"] = "sha256:" + "0" * 64
    return bad


def test_rollback_with_a_valid_decoy_artifact_never_runs_a_tampered_forward_artifact(build):
    """RULES 42 H1: rollback runs `forwardArtifact`; a valid `artifact` next to it was checked instead in a build
    without the schema validator. Both builds now give the same refusal, with no effect."""
    a = _production_at_rev2()
    c, inp = _inputs("rollback", _tampered(bound()))
    _refused_raw(a, "rollback", c, {**inp, "artifact": bound()}, "invalid_request", fields=["/input/artifact"])


@pytest.mark.parametrize("op", OPS)
def test_the_other_artifact_key_is_refused_on_every_operation(build, op):
    a = _production_at_rev2()
    c, inp = _inputs(op, bound())
    other = "artifact" if op == "rollback" else "forwardArtifact"
    _refused_raw(a, op, c, {**inp, other: bound()}, "invalid_request", fields=[f"/input/{other}"])


def test_a_tampered_forward_artifact_alone_is_refused_on_rollback(build):
    a = _production_at_rev2()
    _refused_raw(a, "rollback", *_inputs("rollback", _tampered(bound())), "artifact_integrity_failed")


@pytest.mark.parametrize("op", OPS)
def test_the_inverse_engine_target_is_checked_too(build, op):
    """Rollback runs the inverse, so its engine target is checked like the forward's, on every operation."""
    a = _production_at_rev2()
    art = copy.deepcopy(bound())
    art["inverse"]["engineTarget"]["versionSet"] = "set-example-2"
    _refused_raw(a, op, *_inputs(op, _seal(art)), "unsupported_engine_target")


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("value", [None, {}, "art", [], 7])
def test_an_artifact_that_is_not_an_object_is_refused_as_invalid(build, op, value):
    """Never skipped as falsy: an empty object has no schema version (4.3 answers first), anything else is invalid."""
    a = _production_at_rev2()
    c, inp = _inputs(op, bound())
    r = a.call(op, c, {**inp, _ART_KEY[op]: value})
    assert not r["ok"] and not r["error"]["retryable"], r
    if value == {}:
        assert r["error"]["code"] == "unsupported_contract_version", r
    else:
        assert r["error"]["code"] == "invalid_request" and f"/input/{_ART_KEY[op]}" in r["error"]["details"]["fields"], r


@pytest.mark.parametrize("op", OPS)
def test_a_missing_input_key_or_an_unknown_one_is_refused(build, op):
    a = _production_at_rev2()
    c, inp = _inputs(op, bound())
    for drop in [k for k in inp if k != _ART_KEY[op]]:
        _refused_raw(a, op, c, {k: v for k, v in inp.items() if k != drop}, "invalid_request", fields=["/input"])
    _refused_raw(a, op, c, {**inp, "extra": 1}, "invalid_request", fields=["/input/extra"])


def test_a_malformed_artifact_is_invalid_not_retryable(build):
    """RULES 42 L4 (part): a missing integrity block or an inverse that is not an object is refused as invalid_request,
    never as the retryable engine_unavailable."""
    a = _production_at_rev2()
    no_integrity = copy.deepcopy(bound())
    del no_integrity["integrity"]
    odd_inverse = copy.deepcopy(bound())
    odd_inverse["inverse"] = "x"
    digest, odd_inverse["artifactId"] = cs.artifact_hashes(odd_inverse)  # sealed as it stands: integrity passes
    odd_inverse["integrity"]["contentHash"] = digest
    for art in (no_integrity, odd_inverse):
        r = a.call("plan", *_inputs("plan", art))
        assert not r["ok"] and r["error"]["code"] == "invalid_request" and not r["error"]["retryable"], r


def test_the_fallback_input_keys_are_the_request_schemas():
    """The keys the build without a validator allows and requires are those of the request schemas."""
    for op, (required, allowed) in cs.ARTIFACT_OP_INPUT_KEYS.items():
        doc = json.loads((REPO_ROOT / "contracts" / "engine-adapter" / f"{op}.schema.json").read_text(encoding="utf-8"))
        spec = doc["$defs"][cs.SCHEMA_OF[op][1]]["properties"]["input"]
        assert (set(spec["required"]), set(spec["properties"]), spec["additionalProperties"]) == (required, allowed, False)
    assert set(cs.ARTIFACT_OP_INPUT_KEYS) == set(OPS)


# ------------------------------------------------------------------ RULES 42 L1, L2
def test_the_per_tenant_harness_builds_no_adapter_for_an_invalid_tenant_id():
    prod = make_refusing_harness().without_test_hooks()
    for bad in ("../x", "t_A", "t_" + "a" * 70):
        r = prod.call("site_status", ctx(bad), {})
        assert not r["ok"] and r["error"]["code"] == "invalid_request", r
        assert bad not in prod._adapters


def test_the_binding_switch_cannot_be_changed_after_construction():
    for a in _refusing_builds() + [ChangeEngineAdapter(test_hooks=True)]:
        before = a.require_binding
        with pytest.raises(AttributeError):
            a.require_binding = not before
        assert a.require_binding is before


# ------------------------------------------------------------------ Eldon F5: the 0.2.0 leg
@pytest.mark.parametrize("op", OPS)
def test_a_0_2_0_artifact_is_refused_on_production_even_when_0_2_is_listed(op, build, monkeypatch):
    """0.2.0 is unlisted, so today the version check refuses it first. With the 0.2 pair forced into both lists for
    this test, a 0.2.0 (pre-binding) artifact still reaches the eligibility check and is refused on a production site
    by every refusing build, without effect (4.4, ADP-C-075)."""
    monkeypatch.setattr(engine_mod, "CONTRACT_VERSIONS", [*engine_mod.CONTRACT_VERSIONS, "0.2.0"])
    monkeypatch.setattr(engine_mod, "ARTIFACT_SCHEMA_VERSIONS", [*engine_mod.ARTIFACT_SCHEMA_VERSIONS, "0.2.0"])
    art = copy.deepcopy(pre_binding())
    art["artifactSchema"] = art["inverse"]["artifactSchema"] = "0.2.0"
    art = _seal(art)
    for a in _refusing_builds():
        provision(a)
        before, events = snapshot(a), len(a.events())
        refused(a.call(op, *_inputs(op, art, version="0.2.0")), pointer="/components")
        assert snapshot(a) == before and len(a.events()) == events, "not without effect"


# ------------------------------------------------------------------ Eldon F4: a step execute cannot run never plans
_OPTS = "/entities/customer/fields/customer_type/options"


def _at_rev1_with_options(a, values=("company", "individual", "government")):
    """A sandbox site whose customer has a select field: options are keyed by `value` and carry no `id` (9.3)."""
    init = copy.deepcopy(_make_initial_build())
    init["steps"][0]["params"]["definition"]["fields"].append(
        {"id": "customer_type", "type": "select", "labels": {"ar": "x", "en": "Customer type"},
         "options": [{"value": v, "labels": {"ar": v, "en": v}} for v in values]})
    at_rev1(a, site_class="sandbox", initial=_seal(init))


def _option_add():
    return {"seq": 1, "phase": 5, "kind": "option.add", "subject": {"kind": "option", "id": "zz_new", "parents": [
        {"kind": "entity", "id": "customer"}, {"kind": "field", "id": "customer_type"}]}, "pointer": _OPTS + "/zz_new",
        "impact": "config", "ddlImpact": "none", "reversible": True,
        "params": {"definition": {"value": "zz_new", "labels": {"ar": "x", "en": "New"}}}, "sourceOps": [_OPTS + "/zz_new"]}


def _option_reorder(order, derived=False):
    step = {"seq": 2, "phase": 6, "kind": "option.reorder", "subject": {"kind": "field", "id": "customer_type",
            "parents": [{"kind": "entity", "id": "customer"}]}, "pointer": _OPTS, "impact": "config", "ddlImpact": "none",
            "reversible": True, "params": {"order": order, "previousOrder": order}, "sourceOps": [] if derived else [_OPTS]}
    if derived:
        step["derivedFrom"] = [_OPTS + "/zz_new"]
    return step


def _option_variant(*steps):
    """The bound sample with these steps (the shapes the compiler emits for an added option, checked against it)."""
    art = copy.deepcopy(bound())
    art["steps"], art["postConditions"] = [dict(s, seq=i) for i, s in enumerate(copy.deepcopy(steps), 1)], []
    return _seal(art)


def _option_values(a):
    export = a.call("export_config", ctx(), {})["result"]["export"]["sections"]
    field = next(f for f in next(e for e in export["entities"] if e["id"] == "customer")["fields"]
                 if f["id"] == "customer_type")
    return [o["value"] for o in field["options"]]


@pytest.mark.parametrize("steps,expected", [
    # BPL-050 slice 1: the in-memory adapter keys options by `value`, so option steps plan and apply there (before, they
    # were refused here because execute sorted and looked options up by an `id` they do not have)
    ((_option_reorder(["government", "individual", "company"]),), ["government", "individual", "company"]),
    ((_option_add(),), ["company", "individual", "government", "zz_new"]),
    ((_option_add(), _option_reorder(["zz_new", "company", "individual", "government"], derived=True)),
     ["zz_new", "company", "individual", "government"]),
], ids=["option_reorder", "option_add", "option_add_and_derived_reorder"])
def test_the_in_memory_adapter_runs_option_steps_keyed_by_value(steps, expected, build):
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    art = _paired(_option_variant(*steps))
    for op in ("plan", "preview"):
        r = call(a, op, art)
        assert r["ok"] and r["result"]["verdict"] != "rejected", r
    out = apply(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _option_values(a) == expected


@pytest.mark.parametrize("order", [["government", "individual"], ["government", "individual", "company", "ghost"]],
                         ids=["a_key_missing", "an_unknown_key"])
def test_an_option_reorder_must_list_exactly_the_active_values(order, build):
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a)
    art = _option_variant(_option_reorder(order))
    first = call(a, "plan", art)["result"]
    assert (first["steps"][0]["disposition"], first["steps"][0]["reasonCode"]) == ("blocked", "definition_conflict"), first
    before = snapshot(a)
    out = call(a, "apply", art, token=first["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected" and snapshot(a) == before, out


def _paired(art):
    """BPL-050: a forward reorder needs an inverse reorder at its pointer (the compiler emits one both ways, derived
    or not); each one gets it here, its order the forward's with the added keys last (they leave in a later phase), and
    the inverse keeps the contract's phase order."""
    art = copy.deepcopy(art)
    added = {s["pointer"].rsplit("/", 1)[1] for s in art["steps"] if s["kind"] in ("field.add", "option.add")}
    for s in art["steps"]:
        if s["kind"] in ("field.reorder", "option.reorder"):
            order = s["params"]["order"]
            back = [k for k in order if k not in added] + [k for k in order if k in added]
            art["inverse"]["steps"].append({**copy.deepcopy(s), "seq": len(art["inverse"]["steps"]) + 1,
                                            "params": {"order": back, "previousOrder": order}})
    # in the contract's phase order (9.4 item 2), as the compiler sorts it
    ordered = sorted(art["inverse"]["steps"], key=lambda step: step["phase"])
    art["inverse"]["steps"] = [dict(step, seq=i) for i, step in enumerate(ordered, 1)]
    return _seal(art)


def test_a_field_add_with_its_derived_reorder_still_applies():
    """In memory, the compiler's shape for an added field (field.add, then a derived field.reorder) plans and applies; on
    the engine too since BPL-033 slice 5 B (test_on_the_engine_backend_a_field_reorder_...)."""
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox")
    art = copy.deepcopy(bound())
    add = next(s for s in art["steps"] if s["kind"] == "field.add")
    keys = ["customer_name", "vat_number", "phone", "credit_limit", add["subject"]["id"]]
    reorder = {"seq": 2, "phase": 6, "kind": "field.reorder", "subject": {"kind": "entity", "id": "customer",
               "parents": []}, "pointer": "/entities/customer/fields", "impact": "cosmetic", "ddlImpact": "none",
               "reversible": True, "params": {"order": keys, "previousOrder": keys}, "sourceOps": [],
               "derivedFrom": [add["pointer"]]}
    art["steps"], art["postConditions"] = [dict(add, seq=1), reorder], []
    out = apply(a, _paired(art))
    assert out["ok"] and out["result"]["status"] == "applied", out


# ------------------------------------------------------------------ Eldon F4, fix round 2: the engine backend path
# A kind the engine backend has no branch for (and that is not on its named no-write list) is refused at plan on the
# engine adapter and by `execute_step` itself, so it never reports `applied` (`make_frappe_adapter(simulated=True)` is
# the real backend on the simulated runtime).
# BPL-050: the option kinds have an engine write, in every environment since their bench proof.
# BPL-033 slice 5 B: `field.reorder` writes the type's field order now; no listed kind is left without a branch.
_REFUSED_ON_ENGINE: tuple[str, ...] = ()
_OPTION_KINDS = ("option.add", "option.reorder", "option.quarantine")


@pytest.fixture
def engine_env(monkeypatch):
    """The simulated runtime is refused outside dev and test builds (ERP-027)."""
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")


def _engine():
    return make_frappe_adapter(simulated=True, test_hooks=True)


@pytest.mark.parametrize("values,steps", [
    ((), (_option_add(),)),  # Fable 5.2 fix-check Medium: no option to key by, so the add planned and "applied"
    (("company", "individual", "government"), (_option_add(),)),
    (("company", "individual", "government"),
     (_option_add(), _option_reorder(["company", "individual", "government", "zz_new"], derived=True))),
    (("company", "individual", "government"), (_option_reorder(["government", "individual", "company"]),)),
], ids=["option_add_empty", "option_add", "option_add_and_derived_reorder", "option_reorder"])
def test_on_the_engine_backend_an_option_step_on_a_native_field_never_applies(values, steps, build, engine_env):
    """BPL-050 slice 2a: `customer_type` is the engine's own select field on Customer, so the backend never rewrites its
    options (`protected_subject`); an add with no reorder of its list is refused before the first step. No effect."""
    a = _engine()
    _at_rev1_with_options(a, values)
    art = _option_variant(*steps)
    first = call(a, "plan", art)["result"]
    before = snapshot(a)
    out = call(a, "apply", art, token=first["planToken"])
    assert first["verdict"] == "rejected", first  # BPL-050 L3: refused at plan, never approved and then refused by apply
    assert out["ok"] and out["result"]["status"] == "rejected", out
    reason = "definition_conflict" if len(steps) == 1 and steps[0]["kind"] == "option.add" else "protected_subject"
    assert out["result"]["error"]["details"]["reasonCode"] == reason, out
    assert snapshot(a) == before and a.store.get_site("t_alpha").state == "ready"
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        assert f.db.get_value("Property Setter", {"property": "options"}) is None  # no options written anywhere


def test_the_in_memory_adapter_still_plans_an_option_add_on_an_empty_list():
    """In memory the adapter's document is the whole system, so the add is really done there; only the engine refuses."""
    a = ChangeEngineAdapter(test_hooks=True)
    _at_rev1_with_options(a, ())
    out = apply(a, _option_variant(_option_add()))
    assert out["ok"] and out["result"]["status"] == "applied", out


def _bare_backend(sim):
    return FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={"t_alpha": "alpha.localhost"}),
                                frappe_factory=lambda: sim, auto_create_sites=True, offline_ddl_simulator=True)


@pytest.mark.parametrize("kind", [*_REFUSED_ON_ENGINE, "binding.add", "made.up"])
def test_execute_step_refuses_a_kind_it_does_not_run_before_any_session(kind, monkeypatch, engine_env):
    sim = SimulatedFrappeRuntime()
    sim.ensure_site("alpha.localhost")
    backend = _bare_backend(sim)

    def no_session(*_a, **_k):
        raise AssertionError("a session was opened for a kind the backend does not run")

    monkeypatch.setattr(backend, "_site_session", no_session)
    step = {"seq": 1, "kind": kind, "pointer": _OPTS + "/zz_new", "subject": {"kind": "option", "id": "zz_new"},
            "params": {"definition": {"value": "zz_new"}, "order": ["zz_new"]}}
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", step)
    assert (err.value.code, err.value.details, err.value.side_effect_free) == (
        "plan_rejected", {"reasonCode": "unsupported_step_kind"}, True)
    assert sim.local.site is None and list(sim.sites) == ["alpha.localhost"]


def test_every_listed_kind_has_an_engine_branch_or_is_named_as_a_known_limit(engine_env):
    """The kinds the engine backend accepts with no engine write are a fixed, named list (a known limit, not a default):
    a kind added to STEP_KINDS is refused on the engine until it gets a branch."""
    backend = _bare_backend(SimulatedFrappeRuntime())
    listed = {k for k, v in STEP_KINDS.items() if v != "unsupported"}
    accepted = {k for k in listed if backend.accepts_step_kind(k)}
    assert listed - accepted == set(_REFUSED_ON_ENGINE) and set(_OPTION_KINDS) <= accepted
    assert set(engine_backend.ENGINE_OPTION_KINDS) == set(_OPTION_KINDS)
    assert set(engine_backend.ENGINE_NO_WRITE_KINDS) == {
        "component.enable", "component.configure", "component.disable", "entity.set_property",
        "approval.upsert", "approval.disable"}
    assert not backend.accepts_step_kind("made.up") and not backend.accepts_step_kind("binding.add")


@pytest.mark.parametrize("inverse", [{}, [], 0, ""])
def test_rollback_never_runs_the_forward_artifact_in_place_of_a_missing_inverse(inverse):
    """Eldon's note on #674: `_run` took the forward artifact when the inverse was falsy. The checks refuse such an
    inverse first today; `_run` must refuse it on its own too (no_inverse, not retryable, nothing run)."""
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox")
    fwd = pre_binding()
    assert apply(a, fwd)["result"]["status"] == "applied"
    broken = dict(copy.deepcopy(fwd), inverse=inverse)
    before = snapshot(a)
    inp = {"idempotencyKey": key(), "forwardArtifact": broken, "reason": "owner_request",
           "approvals": {"rollbackApproved": ULID, "gateApproved": ULID}}
    out, _replayed = a._op_rollback(ctx(), inp, a._get_or_hydrate_site("t_alpha"), {})
    assert out["status"] == "rejected" and [s["status"] for s in out["steps"]] == ["not_run"], out
    err = out["error"]
    assert (err["code"], err["retryable"], err["stage"], err["details"]) == (
        "rollback_not_possible", False, "inspect", {"reasonCode": "no_inverse"}), err
    assert snapshot(a) == before and a.store.get_site("t_alpha").state == "ready"


def _field_steps(shape):
    """The compiler's 0.3.0 shape for an added field (field.add, then a derived field.reorder), or a reorder alone."""
    art = _one_step_each(bound())
    add = next(s for s in art["steps"] if s["kind"] == "field.add")
    keys = ["customer_name", "vat_number", "phone", "credit_limit"]
    order = keys + [add["subject"]["id"]] if shape == "add_and_derived_reorder" else keys[::-1]
    reorder = {"seq": 2, "phase": 6, "kind": "field.reorder", "subject": {"kind": "entity", "id": "customer",
               "parents": []}, "pointer": "/entities/customer/fields", "impact": "cosmetic", "ddlImpact": "none",
               "reversible": True, "params": {"order": order, "previousOrder": order}, "sourceOps": []}
    if shape == "add_and_derived_reorder":
        reorder["derivedFrom"] = [add["pointer"]]
        art["steps"] = [dict(add, seq=1), reorder]
    else:
        art["steps"] = [dict(reorder, seq=1, sourceOps=["/entities/customer/fields"])]
    art["postConditions"] = []
    return _paired(art)


@pytest.mark.parametrize("shape", ["reorder_alone", "add_and_derived_reorder"])
def test_on_the_engine_backend_a_field_reorder_plans_applies_and_the_engine_order_follows(shape, build, engine_env):
    """BPL-033 slice 5 B (until then: never planned): the engine writes the type's field order; the rest of its proof
    is in test_bpl_033_slice5b_field_order and the real-bench class."""
    a = _engine()
    at_rev1(a, site_class="sandbox")
    art = _field_steps(shape)
    first = call(a, "plan", art)["result"]
    assert first["verdict"] != "rejected", first
    out = call(a, "apply", art, token=first["planToken"])
    assert out["ok"] and out["result"]["status"] == "applied", out
    order = next(s for s in art["steps"] if s["kind"] == "field.reorder")["params"]["order"]
    want = [k if k == "customer_name" else "custom_" + k for k in order]
    with a.frappe_backend._site_session("t_alpha") as (f, _):
        names = [df.fieldname for df in f.get_meta("Customer").fields]
    assert [n for n in names if n in want] == want


# ------------------------------------------------------------------ Eldon's lock (#674 item 9, 2026-12-10 and 2026-12-16)
# Six kinds have no engine write yet: outside dev and test the engine adapter refuses each at plan and `execute_step`
# refuses it before any session, so no real site can report one `applied` (an unset, empty or unknown environment counts
# as production). Test builds keep running them.
_NO_WRITE = ("component.enable", "component.configure", "component.disable", "approval.upsert", "approval.disable",
             "entity.set_property")
_NO_WRITE_POINTER = {"component": "/components/core.widget", "approval": "/approvals/widget", "entity": "/entities/customer"}
_NO_WRITE_PHASE = {"component.enable": 2, "component.configure": 2, "component.disable": 18, "approval.upsert": 9,
                   "approval.disable": 12, "entity.set_property": 6}


def _no_write_step(kind, seq=1):
    section = kind.split(".")[0]
    pointer = _NO_WRITE_POINTER[section]
    if kind == "component.configure":
        params = {"property": "/parameters/limit", "before": None, "after": 2}
    elif kind.endswith((".configure", ".set_property")):
        params = {"property": "/labels", "before": None, "after": {"en": "W", "ar": "W"}}
    else:
        params = {"definition": {"id": pointer.rsplit("/", 1)[1], "labels": {"en": "W", "ar": "W"}}}
    return {"seq": seq, "phase": _NO_WRITE_PHASE[kind], "kind": kind,
            "subject": {"kind": section, "id": pointer.rsplit("/", 1)[1], "parents": []}, "pointer": pointer,
            "impact": "config", "ddlImpact": "none", "reversible": True, "params": params, "sourceOps": [pointer]}


def _one_step_each(art):
    """The sample with its field step only: without the reorder the compiler derives for it, and without its check."""
    for part in (art, art["inverse"]):
        part["steps"] = [dict(s, seq=i) for i, s in enumerate((s for s in part["steps"] if not s.get("derivedFrom")), 1)]
        part["postConditions"] = [c for c in part["postConditions"] if c["check"] != "order_equals"]
    return art


def _no_write_artifact(kind, inverse_kind=None):
    """The bound 0.3.0 sample carrying one no-write step (forward), or its field.add with a no-write inverse."""
    art = _one_step_each(bound())
    part = art["inverse"] if inverse_kind else art
    part["steps"], part["postConditions"] = [_no_write_step(inverse_kind or kind)], []
    # a component step's own component, and one the site runs, stands in each part's list, as on every production
    # artifact (4.4)
    for each in (art, art["inverse"]):
        each["components"].append({**each["components"][0], "id": "core.widget"})
    return _seal(art)


def _with_derived_reorder(art):
    """BPL-050: the forward's field.add followed by the reorder the compiler derives for it (the added key last)."""
    art = copy.deepcopy(art)
    add = next(s for s in art["steps"] if s["kind"] == "field.add")
    keys = ["customer_name", "vat_number", "phone", "credit_limit", add["subject"]["id"]]
    art["steps"].append({"seq": len(art["steps"]) + 1, "phase": 6, "kind": "field.reorder",
                         "subject": {"kind": "entity", "id": "customer", "parents": []},
                         "pointer": "/entities/customer/fields", "impact": "cosmetic", "ddlImpact": "none",
                         "reversible": True, "params": {"order": keys, "previousOrder": keys[:-1]}, "sourceOps": [],
                         "derivedFrom": [add["pointer"]]})
    return _seal(art)


def _seed_widgets(a, tenant="t_alpha"):
    """Through the store: a component and an approval to configure or disable (only the adapter's document holds them)."""
    site = a.store.get_site(tenant)
    for section, wid in (("components", "core.widget"), ("approvals", "widget")):
        site.config[section].append({"id": wid, "labels": {"en": "W", "ar": "W"}})
    a.store.save_site(site)


def _engine_backend():
    return make_frappe_adapter(simulated=True).frappe_backend  # built in a test environment (engine_env)


_PRODUCTION_BUILDS = {
    "production": lambda b: ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"), frappe_backend=b),
    "unknown": lambda b: ChangeEngineAdapter(environment="staging", store=DurableStandIn("t_alpha"), frappe_backend=b),
    "empty": lambda b: ChangeEngineAdapter(environment="", store=DurableStandIn("t_alpha"), frappe_backend=b),
}


@pytest.mark.parametrize("kind", _NO_WRITE)
@pytest.mark.parametrize("env", [*_PRODUCTION_BUILDS, "unset"])
def test_outside_dev_and_test_the_engine_adapter_refuses_each_no_write_kind(kind, env, engine_env, monkeypatch):
    """The plan guard reads the adapter's own environment; the backend here was built in a test environment, so only the
    adapter's lock stands between the step and `applied`."""
    backend = _engine_backend()
    if env == "unset":
        monkeypatch.delenv(engine_backend.ENGINE_ENV_VAR)
        a = ChangeEngineAdapter(store=DurableStandIn("t_alpha"), frappe_backend=backend)
    else:
        a = _PRODUCTION_BUILDS[env](backend)
    at_rev1(a, initial=bound_initial())
    _seed_widgets(a)
    art = _no_write_artifact(kind)
    first = call(a, "plan", art)["result"]
    assert first["verdict"] == "rejected", first
    assert (first["steps"][0]["disposition"], first["steps"][0]["reasonCode"]) == ("unsupported", "unsupported_step_kind")
    before, events = snapshot(a), len(a.events())
    out = call(a, "apply", art, token=first["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert out["result"]["error"]["code"] == "unsupported_step_kind" and out["result"]["error"]["details"]["stepSeq"] == 1
    assert snapshot(a) == before and a.store.get_site("t_alpha").state == "ready"
    assert [e for e in a.events()[events:] if e.get("type") == "change_applied"] == []


@pytest.mark.parametrize("kind", _NO_WRITE)
@pytest.mark.parametrize("environment", [None, "dev", "test"])
def test_in_dev_and_test_builds_the_no_write_kinds_still_plan_and_apply(kind, environment, engine_env):
    """Partner decision 10 b: test harnesses stay in test mode, and the conformance cases keep running these kinds."""
    backend = _engine_backend()
    a = (ChangeEngineAdapter(test_hooks=True, frappe_backend=backend) if environment is None
         else ChangeEngineAdapter(environment=environment, frappe_backend=backend))
    at_rev1(a, initial=bound_initial())
    _seed_widgets(a)
    out = apply(a, _no_write_artifact(kind))
    assert out["ok"] and out["result"]["status"] == "applied", out


@pytest.mark.parametrize("kind", _NO_WRITE)
@pytest.mark.parametrize("value", [None, "", "production", "staging", " Prod "])
def test_execute_step_refuses_a_no_write_kind_outside_dev_and_test_before_any_session(kind, value, monkeypatch):
    if value is None:
        monkeypatch.delenv(engine_backend.ENGINE_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, value)
    sim = SimulatedFrappeRuntime()
    backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={"t_alpha": "alpha.localhost"}),
                                   frappe_factory=lambda: sim, auto_create_sites=True)

    def no_session(*_a, **_k):
        raise AssertionError("a session was opened for a kind the backend may not run here")

    monkeypatch.setattr(backend, "_site_session", no_session)
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, "test")  # read once, when the backend is built: no later unlock
    assert not backend.accepts_step_kind(kind)
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", _no_write_step(kind))
    assert (err.value.code, err.value.details, err.value.side_effect_free) == (
        "plan_rejected", {"reasonCode": "unsupported_step_kind"}, True)


@pytest.mark.parametrize("value", ["dev", "development", "test", " TEST "])
def test_the_engine_backend_accepts_the_no_write_kinds_in_dev_and_test(value, monkeypatch):
    monkeypatch.setenv(engine_backend.ENGINE_ENV_VAR, value)
    backend = FrappeRuntimeBackend(frappe_factory=lambda: SimulatedFrappeRuntime())
    assert all(backend.accepts_step_kind(k) for k in _NO_WRITE)


def test_in_production_the_engine_backend_runs_only_the_kinds_it_writes(monkeypatch):
    """The production counterpart of the pinned list: only kinds with an engine branch, never the six."""
    monkeypatch.delenv(engine_backend.ENGINE_ENV_VAR, raising=False)
    backend = FrappeRuntimeBackend(frappe_factory=lambda: SimulatedFrappeRuntime())
    listed = {k for k, v in STEP_KINDS.items() if v != "unsupported"}
    assert {k for k in listed if backend.accepts_step_kind(k)} == (
        listed - set(_REFUSED_ON_ENGINE) - set(_NO_WRITE))  # BPL-050: the option kinds run in production since their bench proof
    assert set(_NO_WRITE) == set(engine_backend.ENGINE_NO_WRITE_KINDS)


def test_a_backend_that_does_not_say_is_judged_by_the_production_list(engine_env):
    """`_engine_runs` falls back to the engine backend's own lists for a backend without `accepts_step_kind`: the
    production view, so a test double cannot widen the lock by leaving the method out."""
    a = ChangeEngineAdapter(test_hooks=True, frappe_backend=SimpleNamespace())
    assert not any(a._engine_runs(k) for k in _NO_WRITE) and a._engine_runs("field.add")


def test_on_production_a_rollback_whose_inverse_carries_a_no_write_kind_is_refused(engine_env):
    """Eldon's Low on #674: the inverse direction of the same lock (here `component.disable`), before any step runs."""
    a = _PRODUCTION_BUILDS["production"](_engine_backend())
    at_rev1(a, initial=bound_initial())
    _seed_widgets(a)
    # BPL-050: in production a new field on a held type comes with its derived reorder, as the compiler emits it
    art = _paired(_with_derived_reorder(_no_write_artifact(None, inverse_kind="component.disable")))
    assert apply(a, art)["result"]["status"] == "applied"  # the forward is a field add the engine writes
    before, events = snapshot(a), len(a.events())
    out = call(a, "rollback", art)
    assert out["ok"] and out["result"]["status"] == "rejected", out
    err = out["result"]["error"]
    assert (err["code"], err["stage"], err["retryable"], err["details"]) == (
        "plan_rejected", "inspect", False, {"stepSeq": 2, "reasonCode": "unsupported_step_kind"}), err
    assert all(s["status"] == "not_run" for s in out["result"]["steps"]), out
    assert snapshot(a) == before and a.store.get_site("t_alpha").state == "ready"


@pytest.mark.parametrize("kind", _NO_WRITE)
def test_the_second_line_in_execute_step_refuses_a_no_write_kind_in_production(kind, monkeypatch, engine_env):
    """Behind the check before the session: even if that check were bypassed, the branch chain refuses in production
    (the session needs the offline simulator, so the backend is built in test and then marked production)."""
    sim = SimulatedFrappeRuntime()
    sim.ensure_site("alpha.localhost")
    backend = _bare_backend(sim)
    monkeypatch.setattr(backend, "_production", True)
    monkeypatch.setattr(backend, "accepts_step_kind", lambda _kind: True)
    with pytest.raises(FrappeBackendError) as err:
        backend.execute_step("t_alpha", _no_write_step(kind))
    assert (err.value.code, err.value.details) == ("plan_rejected", {"reasonCode": "unsupported_step_kind"})


@pytest.mark.parametrize("kind", _NO_WRITE)
def test_when_only_the_backend_is_production_the_step_is_refused_at_plan_not_mid_apply(kind, engine_env, monkeypatch):
    """A hooks-on build with the variable unset counts as test at the adapter (the F3 limit) while a backend built there
    counts as production: the plan asks the backend, so nothing reaches `execute_step`."""
    backend = _engine_backend()
    a = ChangeEngineAdapter(test_hooks=True, frappe_backend=backend)
    at_rev1(a, initial=bound_initial())
    _seed_widgets(a)
    monkeypatch.setattr(backend, "_production", True)
    art = _no_write_artifact(kind)
    first = call(a, "plan", art)["result"]
    assert (first["steps"][0]["disposition"], first["steps"][0]["reasonCode"]) == ("unsupported", "unsupported_step_kind")
    before = snapshot(a)
    out = call(a, "apply", art, token=first["planToken"])
    assert out["ok"] and out["result"]["status"] == "rejected", out
    assert out["result"]["error"]["code"] == "unsupported_step_kind" and snapshot(a) == before
    assert a.store.get_site("t_alpha").state == "ready"


_OFF_LINE = "the pre-binding refusal is switched off in this test build"


def _off_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == engine_mod.__name__ and r.levelname == "WARNING" and _OFF_LINE in r.getMessage()]


def test_switching_the_refusal_off_is_logged_once_and_never_when_on(caplog, monkeypatch):
    """ERP-046: a build that switches the refusal off says so once, as a warning, naming no tenant and no store path;
    a build that keeps it on, and a build that is refused, say nothing."""
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    caplog.set_level("WARNING", logger=engine_mod.__name__)
    for a in (ChangeEngineAdapter(test_hooks=True), ChangeEngineAdapter(test_hooks=True, require_binding=None),
              ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"))):
        assert a.require_binding is True
    assert _off_lines(caplog) == []
    with pytest.raises((ValueError, StoreRefused)):
        ChangeEngineAdapter(require_binding=False, environment="dev")
    with pytest.raises(StoreRefused):
        ChangeEngineAdapter(test_hooks=True, environment="production", require_binding=False)
    assert _off_lines(caplog) == []
    off = make_old_sample_adapter()
    provision(off)
    call(off, "plan", pre_binding())
    lines = _off_lines(caplog)
    assert off.require_binding is False and len(lines) == 1
    assert "t_alpha" not in lines[0] and ":memory:" not in lines[0]


# ------------------------------------------------------------------ 4.4: components a step puts to work (ERP-046)
_LISTED = ["compliance.zatca_sa", "core.customer", "core.item", "core.sales_invoice", "core.sales_order"]
_NEW = "sales.price_list"  # a real component id that the 0.3.0 sample does not list


def _step(kind, phase, subject, pointer, params, ddl="none"):
    return {"seq": 1, "phase": phase, "kind": kind, "subject": subject, "pointer": pointer, "impact": "config",
            "ddlImpact": ddl, "reversible": True, "params": params, "sourceOps": [pointer]}


def _comp(cid):
    return {"kind": "component", "id": cid, "parents": []}


def _bind(cid, entity="customer"):
    return {"kind": "binding", "id": cid, "parents": [{"kind": "entity", "id": entity}]}


_COMPLIANCE = {"kind": "compliance", "id": None, "parents": []}

# One step builder per way a step can name a component (adds, enables, configures or binds it).
_NAMING = {
    "component.enable": lambda c: _step("component.enable", 2, _comp(c), f"/components/{c}",
                                        {"definition": {"id": c, "versionRange": "^1.0.0"}}),
    "component.configure": lambda c: _step("component.configure", 2, _comp(c), f"/components/{c}",
                                           {"property": "/parameters/limit", "before": 1, "after": 2}),
    "binding.add": lambda c: _step("binding.add", 5, _bind(c), f"/entities/customer/components/{c}",
                                   {"definition": {"component": c, "mode": "extends"}}),
    "binding.set_property": lambda c: _step("binding.set_property", 6, _bind(c), f"/entities/customer/components/{c}",
                                            {"property": "/mode", "before": "extends", "after": "implements"}),
    "entity.add": lambda c: _step("entity.add", 4, {"kind": "entity", "id": "widget", "parents": []}, "/entities/widget",
                                  {"definition": {"id": "widget", "labels": {"en": "W", "ar": "W"}, "fields": [],
                                                  "components": [{"component": c, "mode": "implements"}]}},
                                  ddl="additive"),
    "entity.set_property": lambda c: _step("entity.set_property", 6, {"kind": "entity", "id": "customer", "parents": []},
                                           "/entities/customer", {"property": "/components", "before": [],
                                                                  "after": [{"component": c, "mode": "extends"}]}),
    "settings.set e-invoicing": lambda c: _step("settings.set", 1, _COMPLIANCE, "/compliance", {
        "property": "/eInvoicing", "before": None, "after": {"mode": "zatca_phase2", "componentId": c}}),
    "settings.set e-invoicing component": lambda c: _step("settings.set", 1, _COMPLIANCE, "/compliance", {
        "property": "/eInvoicing/componentId", "before": None, "after": c}),
}
# Removals: they put no component to work.
_REMOVING = {
    "component.disable": lambda c: _step("component.disable", 18, _comp(c), f"/components/{c}",
                                         {"definition": {"id": c, "versionRange": "^1.0.0"}}),
    "binding.disable": lambda c: _step("binding.disable", 15, _bind(c), f"/entities/customer/components/{c}",
                                       {"definition": {"component": c, "mode": "extends"}}),
    "entity.quarantine": lambda c: _step("entity.quarantine", 16, {"kind": "entity", "id": "widget", "parents": []},
                                         "/entities/widget", {"definition": {"id": "widget", "components": [
                                             {"component": c, "mode": "implements"}]}}),
}


def _with_steps(forward=None, inverse=None, comps=None, inv_comps=None):
    """The bound 0.3.0 sample with `forward` / `inverse` as the only steps of that part (None keeps the sample's) and
    each part's component list replaced (None keeps the sample's)."""
    art = copy.deepcopy(bound())
    for part, steps, listed in ((art, forward, comps), (art["inverse"], inverse, inv_comps)):
        if steps is not None:
            part["steps"], part["postConditions"] = steps, []
        if listed is not None:
            part["components"] = [c for c in part["components"] if c["id"] in listed]
    return _seal(art)


def _reaches_a_handler(r):
    """The call went on to a handler (it may still refuse there, for its own reasons)."""
    assert r["ok"] or r["error"]["code"] != "component_not_eligible", r


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("listed", [[], [c for c in _LISTED if c != "core.customer"]], ids=["empty", "incomplete"])
@pytest.mark.parametrize("where", ["forward", "inverse", "both"])
@pytest.mark.parametrize("kind", sorted(_NAMING))
def test_a_step_naming_a_component_its_part_does_not_list_is_refused_on_production(kind, where, listed, op):
    """ERP-046 (4.4): on a production site every component a step adds, enables, configures or binds stands in that
    part's list; otherwise `component_not_eligible` with the step's pointer, before any handler, for every operation."""
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    bad = _NAMING[kind]("core.customer")
    art = _with_steps(forward=[bad] if where != "inverse" else None, inverse=[bad] if where != "forward" else None,
                      comps=listed if where != "inverse" else None, inv_comps=listed if where != "forward" else None)
    refused_without_effect(a, op, art, pointer="/inverse/steps/0" if where == "inverse" else "/steps/0")


@pytest.mark.parametrize("where", ["forward", "inverse"])
@pytest.mark.parametrize("kind", sorted(_NAMING))
def test_a_step_naming_a_listed_component_still_plans(kind, where):
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    step = _NAMING[kind]("core.customer")
    art = _with_steps(forward=[step] if where == "forward" else None, inverse=[step] if where == "inverse" else None)
    for op in ("plan", "preview"):
        _reaches_a_handler(call(a, op, art))


@pytest.mark.parametrize("kind", sorted(_NAMING))
def test_a_component_missing_from_the_list_is_refused_even_when_others_are_listed(kind):
    """A list that names other components does not cover one it leaves out."""
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    art = _with_steps(forward=[_NAMING[kind](_NEW)])
    assert _NEW not in [c["id"] for c in art["components"]] and len(art["components"]) == len(_LISTED)
    refused_without_effect(a, "plan", art, pointer="/steps/0")


@pytest.mark.parametrize("kind", sorted(_NAMING))
def test_on_a_sandbox_site_component_steps_still_plan(kind):
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a, site_class="sandbox")
    art = _with_steps(forward=[_NAMING[kind]("core.customer")], inverse=[_NAMING[kind]("core.customer")],
                      comps=[], inv_comps=[])
    for op in ("plan", "preview"):
        _reaches_a_handler(call(a, op, art))


def test_a_blueprint_without_components_still_plans_on_production():
    """A Blueprint may name no component (contract 1)."""
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    for art in (_with_steps(forward=[], inverse=[], comps=[], inv_comps=[]),
                _with_steps(comps=[], inv_comps=[])):  # the sample's own field steps, from such a Blueprint
        for op in ("plan", "preview"):
            _reaches_a_handler(call(a, op, art))


@pytest.mark.parametrize("kind", sorted(_REMOVING))
def test_a_change_that_removes_a_component_still_plans(kind):
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    gone = _REMOVING[kind](_NEW)
    for art in (_with_steps(forward=[gone], comps=[]), _with_steps(inverse=[gone], inv_comps=[])):
        _reaches_a_handler(call(a, "plan", art))


_UNREADABLE = {
    "component id missing": _step("component.enable", 2, {"kind": "component", "id": None, "parents": []},
                                  "/components/x", {"definition": {"versionRange": "^1.0.0"}}),
    "binding component of another kind": _step("binding.add", 5, _bind("core.customer"),
                                               "/entities/customer/components/core.customer",
                                               {"definition": {"component": ["core.customer"], "mode": "extends"}}),
    "entity bindings not a list": _step("entity.add", 4, {"kind": "entity", "id": "widget", "parents": []},
                                        "/entities/widget", {"definition": {"id": "widget", "components": "core.customer"}},
                                        ddl="additive"),
    "entity binding without its component": _step("entity.add", 4, {"kind": "entity", "id": "widget", "parents": []},
                                                  "/entities/widget", {"definition": {"id": "widget", "components": [
                                                      {"mode": "implements"}]}}, ddl="additive"),
    "entity bindings changed below one binding": _step("entity.set_property", 6,
                                                       {"kind": "entity", "id": "customer", "parents": []},
                                                       "/entities/customer", {"property": "/components/0/mode",
                                                                              "before": "extends", "after": "implements"}),
    "e-invoicing not an object": _step("settings.set", 1, _COMPLIANCE, "/compliance",
                                       {"property": "/eInvoicing", "before": None, "after": "core.customer"}),
    "e-invoicing component not text": _step("settings.set", 1, _COMPLIANCE, "/compliance",
                                            {"property": "/eInvoicing/componentId", "before": None, "after": 7}),
}


@pytest.mark.parametrize("case", sorted(_UNREADABLE))
def test_a_component_reference_that_cannot_be_read_is_refused(case):
    """Fail closed: a reference of the wrong shape is refused with the step's pointer, never skipped."""
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    refused_without_effect(a, "plan", _with_steps(forward=[_UNREADABLE[case]]), pointer="/steps/0")


_M = "/modules/crm"


@pytest.mark.parametrize(("step", "named"), [
    ({"kind": "module.enable", "pointer": _M, "params": {"definition": {"component": "crm.core"}}}, ["crm.core"]),
    ({"kind": "module.enable", "pointer": _M, "params": {"definition": {
        "component": "projects.core", "timesheets": {"invoicingComponent": "core.sales_invoice"}}}},
     ["core.sales_invoice", "projects.core"]),
    ({"kind": "module.configure", "pointer": _M, "params": {"before": {"component": "crm.old"},
                                                           "after": {"component": "crm.core"}}}, ["crm.core"]),
    ({"kind": "module.enable", "pointer": _M, "params": {"definition": "crm.core"}}, None),
    ({"kind": "module.enable", "pointer": _M, "params": {"definition": {"roles": {}}}}, None),
    ({"kind": "module.configure", "pointer": _M, "params": {"after": {"roles": {}}}}, None),
    ({"kind": "module.enable", "pointer": _M, "params": {"definition": {"component": "projects.core",
                                                                        "timesheets": "x"}}}, None),
    ({"kind": "module.disable", "pointer": _M, "params": {"definition": {"component": "crm.core"}}}, []),
    ({"kind": "settings.set", "pointer": "/company", "params": {"property": "/legalName", "after": {"en": "X"}}}, []),
    ({"kind": "settings.set", "pointer": "/compliance", "params": {"property": "/eInvoicing/componentId",
                                                                 "after": "compliance.zatca_sa"}},
     ["compliance.zatca_sa"]),
    ({"kind": "settings.set", "pointer": "/compliance/eInvoicing", "params": {"property": "/componentId",
                                                                            "after": "compliance.zatca_sa"}}, None),
    ({"kind": "settings.set", "pointer": "/compliance", "params": {"property": "/eInvoicing"}}, []),
    ({"kind": "component.configure", "pointer": "/components/core.item", "subject": _comp("core.customer"),
      "params": {"property": "/parameters/limit", "after": 2}}, ["core.customer", "core.item"]),
    ({"kind": "component.configure", "pointer": "/components", "subject": _comp("core.customer"),
      "params": {"property": "/parameters/limit", "after": 2}}, None),
    ({"kind": "component.configure", "pointer": "/entities/customer", "subject": _comp("core.customer"),
      "params": {"property": "/parameters/limit", "after": 2}}, None),
    ({"kind": "component.enable", "pointer": "/components/core.customer", "subject": _comp("core.customer"),
      "params": {"definition": {"id": "core.item"}}}, None),
    ({"kind": "component.enable", "pointer": "/components/core.customer", "subject": _comp("core.customer"),
      "params": {"definition": {"id": "core.customer"}}}, ["core.customer", "core.customer", "core.customer"]),
    ({"kind": "component.configure", "pointer": "/components/core.item", "subject": _comp("core.item"),
      "params": {"property": "/id", "after": "core.item"}}, None),
    ({"kind": "binding.set_property", "pointer": "/entities/customer/components/core.item",
      "subject": _bind("core.customer"), "params": {"property": "/component", "after": "core.sales_order"}},
     ["core.customer", "core.item", "core.sales_order"]),
    ({"kind": "binding.set_property", "pointer": "/entities/customer/components/core.item",
      "subject": _bind("core.item"), "params": {"property": "/component/x", "after": "y"}}, None),
    ({"kind": "binding.set_property", "pointer": "/entities/customer/fields/core.item", "subject": _bind("core.item"),
      "params": {"property": "/mode", "after": "extends"}}, None),
    ({"kind": "entity.set_property", "pointer": "/entities/customer/components", "subject": None,
      "params": {"property": "", "after": [{"component": "core.item"}]}}, None),
    ({"kind": "entity.set_property", "pointer": "/entities/customer", "subject": None,
      "params": {"property": "/components", "after": [{"component": "core.item"}]}}, ["core.item"]),
    ({"kind": "entity.add", "pointer": "/entities/customer/components/core.item", "params": {"definition": {}}}, None),
    ({"kind": "field.add", "pointer": "/entities/customer/components/core.item", "params": {"definition": {}}}, None),
    ({"kind": "location.upsert", "pointer": "/components/core.item", "params": {"definition": {}}}, None),
    ({"kind": "settings.set", "pointer": "/components", "params": {"property": "/x", "after": 1}}, None),
    ({"kind": "field.add", "pointer": "/entities/customer/fields/x", "params": {"definition": {}}}, []),
    ({"kind": "location.upsert", "pointer": "/entities", "params": {"definition": [
        {"id": "w", "components": [{"component": "core.item"}]}]}}, None),
    ({"kind": "option.add", "pointer": "/entities/customer", "params": {"definition": {"id": "customer"}}}, None),
    ({"kind": "entity.add", "pointer": "/entities/customer", "params": {"definition": {"id": "vendor"}}}, None),
    ({"kind": "binding.add", "pointer": "/entities/customer/components/core.item", "subject": _bind("core.item"),
      "params": {"definition": {"component": "core.customer", "mode": "extends"}}}, None),
    ({"kind": "module.enable", "pointer": "/components/core.item",
      "params": {"definition": {"component": "core.item"}}}, None),
    ({"kind": "field.add", "params": {"definition": {}}}, None),
    ({"kind": "a.kind_nobody_knows", "pointer": "/entities/customer", "params": {}}, None),
])
def test_what_each_step_names(step, named):
    """Each id is read where the step runner writes it, plus the pointer and the subject; module steps (0.5.0, not taken
    by this adapter yet) from the node they put in place; a shape the check does not take is refused (None)."""
    got = engine_mod._named_components(step)
    assert (sorted(got) if got is not None else None) == named


_CONTRACTS = REPO_ROOT / "contracts"
# Where each step kind's params come from in the Blueprint (the definition, or the value below the subject).
_KIND_NODES = {
    "settings": ["/properties/company", "/properties/compliance", "/properties/i18n"],
    "component": ["/$defs/componentUse"], "location": ["/$defs/location"], "entity": ["/$defs/entity"],
    "field": ["/$defs/field"], "option": ["/$defs/field/properties/options/items"], "relation": ["/$defs/relation"],
    "binding": ["/$defs/entity/properties/components/items"], "role": ["/$defs/role"], "workflow": ["/$defs/workflow"],
    "approval": ["/$defs/approvalRule"], "report": ["/$defs/report"], "module": ["/$defs/modules"],
}


def test_every_step_kind_that_can_name_a_component_is_checked_or_a_removal():
    """Walks the artifact contract's step kinds and the Blueprint's component references: a new kind, or a kind whose
    Blueprint node starts to carry a component id, fails here until the adapter reads it (ERP-046, 4.4)."""
    art_schema = json.loads((_CONTRACTS / "compiled-artifact.schema.json").read_text(encoding="utf-8"))
    bp = json.loads((_CONTRACTS / "blueprint.schema.json").read_text(encoding="utf-8"))

    def at(pointer):
        node = bp
        for part in pointer.strip("/").split("/"):
            node = node[part]
        return node

    def names_component(node, seen):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if ref == "#/$defs/componentId":
                return True
            if isinstance(ref, str) and ref.startswith("#/") and ref not in seen:
                seen.add(ref)
                if names_component(at(ref[1:]), seen):
                    return True
            return any(names_component(v, seen) for k, v in node.items() if k != "$ref")
        if isinstance(node, list):
            return any(names_component(v, seen) for v in node)
        return False

    kinds = art_schema["$defs"]["stepKind"]["enum"]
    known = engine_mod.COMPONENT_NAMING_KINDS | engine_mod.COMPONENT_REMOVAL_KINDS | engine_mod.COMPONENT_FREE_KINDS
    assert set(kinds) == known, "a step kind the adapter's component check does not know"
    carrying = {k for k in kinds if any(names_component(at(p), set()) for p in _KIND_NODES[k.split(".")[0]])}
    assert carrying - engine_mod.COMPONENT_REMOVAL_KINDS <= engine_mod.COMPONENT_NAMING_KINDS
    assert not carrying & engine_mod.COMPONENT_FREE_KINDS
    assert {"component", "entity", "binding", "settings", "module"} == {k.split(".")[0] for k in carrying}


_POINTED = {
    "component configured under another id": _step("component.configure", 2, _comp("core.customer"),
                                                   f"/components/{_NEW}", {"property": "/parameters/limit",
                                                                           "before": 1, "after": 2}),
    "binding changed under another id": _step("binding.set_property", 6, _bind("core.customer"),
                                              f"/entities/customer/components/{_NEW}",
                                              {"property": "/mode", "before": "extends", "after": "implements"}),
    "binding moved to another component": _step("binding.set_property", 6, _bind("core.customer"),
                                                "/entities/customer/components/core.customer",
                                                {"property": "/component", "before": "core.customer", "after": _NEW}),
    "field step pointed at a binding": _step("field.add", 5, {"kind": "field", "id": _NEW,
                                                               "parents": [{"kind": "entity", "id": "customer"}]},
                                             f"/entities/customer/components/{_NEW}",
                                             {"definition": {"component": _NEW, "mode": "extends"}}),
}


@pytest.mark.parametrize("case", sorted(_POINTED))
def test_a_component_named_by_the_pointer_is_checked_like_the_subject(case):
    """The adapter acts on the step's pointer: a component it names there must be listed too (4.4)."""
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    refused_without_effect(a, "plan", _with_steps(forward=[_POINTED[case]]), pointer="/steps/0")


# ------------------------------------------------------------------ 4.4: each part also lists what the site runs
_RUNS = ["core.customer", "core.item"]
_REST = [c for c in _LISTED if c != "core.item"]


def _entry(cid, level="certified"):
    return {**bound()["components"][0], "id": cid, "certificationLevel": level}


def _list(part, ids, levels=None):
    part["components"] = [_entry(c, (levels or {}).get(c, "certified")) for c in sorted(set(ids))]


def _held(a, tenant="t_alpha"):
    return sorted(c["id"] for c in a.store.get_site(tenant).config["components"])


def _running(a, ids=tuple(_RUNS), site_class="production", tenant="t_alpha"):
    """A site whose first build enabled `ids`: its record then holds them."""
    provision(a, tenant, site_class)
    art = copy.deepcopy(bound_initial())
    art["steps"] = [_NAMING["component.enable"](c) for c in ids] + art["steps"]
    for seq, step in enumerate(art["steps"], 1):
        step["seq"] = seq
    _list(art, set(ids) | {c["id"] for c in art["components"]})
    out = apply(a, _seal(art), tenant)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a, tenant) == sorted(ids)


def _change(forward=None, inverse=None, comps=tuple(_LISTED), inv_comps=tuple(_LISTED), levels=None):
    """The bound 0.3.0 sample as the next change: `forward` / `inverse` as each part's steps (None keeps the sample's
    field steps), each part listing exactly `comps` / `inv_comps` (at `levels`, else certified)."""
    art = copy.deepcopy(bound())
    for part, steps, ids in ((art, forward, comps), (art["inverse"], inverse, inv_comps)):
        if steps is not None:
            part["steps"], part["postConditions"] = steps, []
        _list(part, ids, levels)
    return _seal(art)


def _first_build(comps=("core.customer",), binds=True):
    """The bound first build (no base, no inverse) listing exactly `comps`; its one step adds an entity that binds
    `core.customer`, or (binds=False) one with no binding and an empty list."""
    art = copy.deepcopy(bound_initial())
    if not binds:
        for step in art["steps"]:
            step["params"]["definition"].pop("components", None)
        comps = ()
    _list(art, comps)
    return _seal(art)


def _off(cid):
    return _REMOVING["component.disable"](cid)


def _on(cid):
    return _NAMING["component.enable"](cid)


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("listed", [[], _REST], ids=["empty", "without one"])
@pytest.mark.parametrize("where", ["forward", "inverse", "both"])
def test_a_part_that_leaves_out_a_component_the_site_runs_is_refused_on_production(where, listed, op):
    """ERP-046 (4.4): on a production site each part also lists every component the site's record holds that the part
    does not disable; otherwise `component_not_eligible` with that part's list as pointer, before any handler."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change(comps=listed if where != "inverse" else _LISTED, inv_comps=listed if where != "forward" else _LISTED)
    refused_without_effect(a, op, art, pointer="/inverse/components" if where == "inverse" else "/components")


def test_a_change_that_disables_a_component_the_site_runs_applies_and_rolls_back():
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change(forward=[_off("core.item")], inverse=[_on("core.item")], comps=_REST)
    out = apply(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a) == ["core.customer"]
    _reaches_a_handler(call(a, "plan", art))  # asked again on the record that already moved
    back = call(a, "rollback", art)
    assert back["ok"] and back["result"]["status"] != "rejected", back
    assert _held(a) == _RUNS
    _reaches_a_handler(call(a, "rollback", art))  # and once more after the record moved back


def test_an_undo_that_takes_out_what_the_change_added_applies_and_rolls_back():
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change(forward=[_on(_NEW)], inverse=[_off(_NEW)], comps=_LISTED + [_NEW])
    out = apply(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a) == sorted(_RUNS + [_NEW])
    _reaches_a_handler(call(a, "plan", art))  # asked again on the record that already moved
    back = call(a, "rollback", art)
    assert back["ok"] and back["result"]["status"] != "rejected", back
    assert _held(a) == _RUNS


def test_a_rollback_on_a_record_holding_a_component_its_artifact_does_not_list_is_refused():
    """The record stands at the artifact it rolls back: the check reads it there too."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change()
    out = apply(a, art)
    assert out["ok"] and out["result"]["status"] == "applied", out
    _seed_widgets(a)
    refused_without_effect(a, "rollback", art, pointer="/components")


def _keyed(a, art):
    """Plan, then apply with a key of its own; returns the apply input (to send again) and the answer."""
    plan = call(a, "plan", art)
    assert plan["ok"], plan
    inp = {"idempotencyKey": key(), "artifact": art, "planToken": plan["result"]["planToken"],
           "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}}
    return inp, a.call("apply", ctx(version="0.3.0"), copy.deepcopy(inp))


def _on_top(prev, art, mark):
    """`art` as the change after `prev` (its base is `prev`'s target)."""
    art = copy.deepcopy(art)
    art["blueprint"]["base"] = copy.deepcopy(prev["blueprint"]["target"])
    art["blueprint"]["target"] = {"revision": prev["blueprint"]["target"]["revision"] + 1, "hash": "sha256:" + mark * 64}
    return _seal(art)


def test_a_retry_with_the_same_key_after_the_record_moved_on_gets_its_stored_outcome():
    """A retry is answered from the idempotency record (ADR-0041); once a later change applied, the same artifact with a
    new key is refused without effect for every operation."""
    adds = _change(forward=[_on(_NEW)], inverse=[_off(_NEW)], comps=_LISTED + [_NEW])
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change()
    first, done = _keyed(a, art)
    assert done["ok"] and done["result"]["status"] == "applied", done
    _, later = _keyed(a, _on_top(art, adds, "3"))
    assert later["ok"] and later["result"]["status"] == "applied", later
    assert _held(a) == sorted(_RUNS + [_NEW])
    before = snapshot(a)
    again = a.call("apply", ctx(version="0.3.0"), copy.deepcopy(first))
    assert again["ok"] and again.get("replayed") and again["result"] == done["result"], again
    for op in OPS:
        r = call(a, op, art)
        assert not r["ok"] or r["result"]["status"] == "rejected", r
        assert r["ok"] or r["error"]["code"] != "component_not_eligible", r
    assert snapshot(a) == before

    b = ChangeEngineAdapter(test_hooks=True)
    _running(b)
    off = _change(forward=[_off("core.item")], inverse=[_on("core.item")], comps=_REST)
    _, done = _keyed(b, off)
    assert done["ok"] and done["result"]["status"] == "applied", done
    undo = {"idempotencyKey": key(), "forwardArtifact": off, "reason": "owner_request",
            "approvals": {"rollbackApproved": ULID, "gateApproved": ULID}}
    undone = b.call("rollback", ctx(version="0.3.0"), copy.deepcopy(undo))
    assert undone["ok"] and undone["result"]["status"] != "rejected", undone
    _, later = _keyed(b, adds)
    assert later["ok"] and later["result"]["status"] == "applied", later
    assert _held(b) == sorted(_RUNS + [_NEW])
    before = snapshot(b)
    again = b.call("rollback", ctx(version="0.3.0"), copy.deepcopy(undo))
    assert again["ok"] and again.get("replayed") and again["result"] == undone["result"], again
    assert snapshot(b) == before


def test_an_undo_that_keeps_what_the_change_added_lists_it():
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    added = _LISTED + [_NEW]
    refused_without_effect(a, "plan", _change(forward=[_on(_NEW)], inverse=[], comps=added), pointer="/inverse/components")
    _reaches_a_handler(call(a, "plan", _change(forward=[_on(_NEW)], inverse=[], comps=added, inv_comps=added)))


@pytest.mark.parametrize("pointer", ["/entities/core.item", "/components/core.item/x"])
def test_a_disable_that_does_not_point_at_a_component_takes_nothing_out(pointer):
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    off = {**_off("core.item"), "pointer": pointer}
    refused_without_effect(a, "plan", _change(forward=[off], comps=_REST), pointer="/components")


def test_a_site_that_holds_no_component_still_plans():
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    for op in ("plan", "preview"):
        out = call(a, op, _first_build())
        assert out["ok"], out
    b = ChangeEngineAdapter(test_hooks=True)
    at_rev1(b, initial=_first_build(binds=False))  # built, with no component enabled or bound
    assert _held(b) == []
    out = apply(b, _change(comps=[], inv_comps=[]))
    assert out["ok"] and out["result"]["status"] == "applied", out


def test_a_sandbox_site_still_plans():
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a, site_class="sandbox")
    out = apply(a, _change(comps=[], inv_comps=[]))
    assert out["ok"] and out["result"]["status"] == "applied", out
    _damage(a, "no list")
    _reaches_a_handler(call(a, "plan", _change(comps=[], inv_comps=[])))


_DAMAGED = {
    "no list": lambda cfg: cfg.pop("components"),
    "not a list": lambda cfg: cfg.update(components="core.item"),
    "entry not an object": lambda cfg: cfg.update(components=["core.item"]),
    "id not text": lambda cfg: cfg.update(components=[{"id": 7}]),
    "entry without id": lambda cfg: cfg.update(components=[{"labels": {"en": "I", "ar": "I"}}]),
}


def _damage(a, case, tenant="t_alpha"):
    """Through the store: the site's record of components cannot be read."""
    site = a.store.get_site(tenant)
    if case == "record not an object":
        site.config = ["components"]
    else:
        _DAMAGED[case](site.config)
    a.store.save_site(site)


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("case", sorted(_DAMAGED) + ["record not an object"])
def test_a_production_site_whose_record_of_components_cannot_be_read_is_refused(case, op):
    """Fail closed: a record of components that cannot be read is refused."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    _damage(a, case)
    refused_without_effect(a, op, _change(), pointer="/components")


@pytest.mark.parametrize("case", sorted(_DAMAGED) + ["record not an object"])
def test_a_provisioned_site_plans_its_initial_build(case):
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    _damage(a, case)
    _reaches_a_handler(call(a, "plan", _first_build()))


@pytest.mark.parametrize("mark", ["applied", "history", "applied ids"])
def test_a_record_of_components_that_cannot_be_read_is_refused_whatever_the_site_holds(mark):
    a = ChangeEngineAdapter(test_hooks=True)
    provision(a)
    site = a.store.get_site("t_alpha")
    done = {"artifactId": "art_" + "0" * 32, "revision": {"revision": 1, "hash": "sha256:" + "0" * 64}}
    if mark == "applied":
        site.applied = done
    elif mark == "history":
        site.history = [done]
    else:
        site.applied_ids = {done["artifactId"]}
    a.store.save_site(site)
    _damage(a, "no list")
    refused_without_effect(a, "plan", _change(comps=[], inv_comps=[]), pointer="/components")


def test_when_a_component_the_site_runs_loses_its_level_a_change_that_keeps_it_is_refused():
    """The level is the artifact's claim (4.4): a lower one for a component the site runs refuses every change that keeps
    the component, whether it lists it (at its entry) or leaves it out (at the list). A change that disables it still
    applies."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    low, at = {"core.item": "reviewed"}, _LISTED.index("core.item")
    refused_without_effect(a, "plan", _change(levels=low), pointer=f"/components/{at}")
    refused_without_effect(a, "plan", _change(comps=_REST, inv_comps=_REST), pointer="/components")
    # an undo stamped with the lower level is refused by the level rule itself
    refused_without_effect(a, "plan", _change(forward=[_off("core.item")], inverse=[_on("core.item")], comps=_REST,
                                              levels=low), pointer=f"/inverse/components/{at}")
    out = apply(a, _change(forward=[_off("core.item")], inverse=[_on("core.item")], comps=_REST))
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a) == ["core.customer"]


def _our_compiler():
    from change_engine.tests import test_bpl_008_blueprint_rollback as bpl008
    root = bpl008.SERVICES_BP_DIR
    if not (root / "tests" / "compiler" / "cmp_helpers.py").is_file():
        pytest.skip("services/blueprint compiler not in this checkout")
    for p in (root, root / "diff", root / "tests" / "compiler"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import cmp_helpers  # type: ignore[import-not-found]
    from compiler import compile_blueprint  # type: ignore[import-not-found]
    return cmp_helpers, compile_blueprint


def _settle(a, art, side, tenant="t_alpha"):
    """Through the store: the site's record as it stands at `art`'s base (before) or target (after an apply)."""
    site = a.store.get_site(tenant)
    part = art if side == "target" else art.get("inverse")
    site.config["components"] = [{"id": c["id"]} for c in (part["components"] if part else [])]
    rev = art["blueprint"][side]
    if rev is not None:
        site.applied = {"artifactId": art["artifactId"] if side == "target" else "art_" + "1" * 32, "revision": rev}
        site.history.append(copy.deepcopy(site.applied))
        site.applied_ids.add(site.applied["artifactId"])
    a.store.save_site(site)


def _compiled_chain():
    """Our compiler's production artifacts from the trading fixture without its attachment field (a value type this
    adapter does not write yet): the initial build, a field label change, the removal of one component with its
    bindings and its return."""
    h, compile_blueprint = _our_compiler()
    bp, reg, mp = h.production_inputs()
    for ent in bp["entities"]:
        ent["fields"] = [f for f in ent["fields"] if f.get("type") != "attachment"]

    def made(to, base=None):
        r = compile_blueprint(to, reg, mp, environment="production", base=base, artifact_schemas=["0.3.0"])
        assert r.ok, r.errors[:3]
        return r.artifact

    gone = "sales.delivery_note"
    without = copy.deepcopy(bp)
    without["meta"]["revision"] += 1
    without["components"] = [c for c in without["components"] if c["id"] != gone]
    for ent in without["entities"]:
        ent["components"] = [b for b in ent.get("components", []) if b["component"] != gone]
    again = copy.deepcopy(bp)
    again["meta"]["revision"] = without["meta"]["revision"] + 1
    relabelled = copy.deepcopy(bp)
    relabelled["meta"]["revision"] += 1
    fld = next(f for f in relabelled["entities"][0]["fields"] if "labels" in f)
    fld["labels"] = {k: v + " 2" for k, v in fld["labels"].items()}
    return bp, {"initial build": made(bp), "field change": made(relabelled, bp), "remove": made(without, bp),
                "add": made(again, without)}


def _provisioned_for(art, bp):
    a = ChangeEngineAdapter(test_hooks=True)
    r = a.call("provision_site", ctx(), {"idempotencyKey": key(), "countryPack": "sa", "siteClass": "production",
                                         "engineTarget": art["engineTarget"], "blueprintId": bp["meta"]["id"]})
    assert r["ok"], r
    return a


@pytest.mark.parametrize("change", ["initial build", "add", "remove", "field change"])
def test_what_our_compiler_makes_for_production_passes_the_component_check(change):
    """Our compiler lists the target's components forward and the base's in the inverse, so the check answers none of
    them. Initial build and field change plan; add and remove carry binding steps, which this adapter does not run
    yet: their plan says so (`unsupported_step_kind`), not the component check."""
    bp, arts = _compiled_chain()
    art = arts[change]
    assert art["components"] and (change == "initial build" or art["inverse"]["components"])
    a = _provisioned_for(art, bp)
    if change in ("field change", "remove"):  # on the record the applied initial build left
        assert apply(a, arts["initial build"])["result"]["status"] == "applied"
    else:
        _settle(a, art, "base")
    assert call(a, "preview", art)["ok"]
    out = call(a, "plan", art)
    assert out["ok"], out
    if change in ("add", "remove"):
        assert out["result"]["verdict"] == "rejected", out["result"]
        assert {s.get("reasonCode") for s in out["result"]["steps"] if s.get("disposition") == "unsupported"} == {
            "unsupported_step_kind"}, out["result"]["steps"]
    else:
        assert out["result"]["verdict"] in ("auto_approved", "needs_gate_approval"), out["result"]
    if art.get("inverse"):
        _settle(a, art, "target")
        _reaches_a_handler(call(a, "rollback", art))


def test_our_compilers_initial_build_and_field_change_apply_and_roll_back_on_a_production_site():
    bp, arts = _compiled_chain()
    first, change = arts["initial build"], arts["field change"]
    a = _provisioned_for(first, bp)
    out = apply(a, first)
    assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a) == sorted(c["id"] for c in first["components"])
    for step in ("apply", "rollback", "apply"):
        out = apply(a, change) if step == "apply" else call(a, "rollback", change)
        assert out["ok"] and out["result"]["status"] == "applied", out
    assert _held(a) == sorted(c["id"] for c in change["components"])


# ------------------------------------------------------------------ 4.4: each step is read as the step runner writes it
_MARK = "zz.unlisted"
_WRITES = {
    "configure step": lambda: _step("component.configure", 2, _comp("core.customer"), "/components/core.customer",
                                    {"property": "/id", "before": "core.customer", "after": _MARK}),
    "settings step": lambda: _step("settings.set", 1, _COMPLIANCE, "/compliance/x",
                                   {"property": "/eInvoicing/componentId", "before": None, "after": _MARK}),
}
_BUILDS = {
    "test build": lambda: ChangeEngineAdapter(test_hooks=True),
    "production build": lambda: _PRODUCTION_BUILDS["production"](_engine_backend()),
}


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("where", ["forward", "inverse"])
@pytest.mark.parametrize("case", sorted(_WRITES))
@pytest.mark.parametrize("build", sorted(_BUILDS))
def test_a_step_is_read_where_the_step_runner_writes_it(build, case, where, op, engine_env):
    """ERP-046 (4.4): the component a step writes into the site's record is read at the place the step runner writes
    it; one not listed in its part is refused at the step, before any handler, on both builds."""
    a = _BUILDS[build]()
    at_rev1(a, initial=bound_initial())
    step = _WRITES[case]()
    art = _with_steps(forward=[step] if where == "forward" else None, inverse=[step] if where == "inverse" else None)
    refused_without_effect(a, op, art, pointer="/inverse/steps/0" if where == "inverse" else "/steps/0")


_PLACES_IN = [
    "/components/core.customer", "/components/core.customer/x", "/compliance", "/compliance/x", "/entities/customer",
    "/entities/customer/components", "/entities/customer/components/core.customer", "/locations/main", "/x"]
_PROPERTIES_IN = ["/id", "/component", "/components", "/eInvoicing", "/eInvoicing/componentId", "x/component", "x/id",
                  "/parameters/a", "/componentId", "/components/0/component"]
_VALUES_IN = [_MARK, {"id": _MARK}, {"component": _MARK}, {"componentId": _MARK}, [{"component": _MARK}],
              {"components": [{"component": _MARK, "mode": "extends"}]}, {"eInvoicing": {"componentId": _MARK}},
              {"id": "widget", "components": [{"component": _MARK, "mode": "extends"}]}]


def _seeded_record():
    from change_engine.adapter.storage import SiteRecord
    site = SiteRecord("t_alpha", {"siteClass": "production", "engineTarget": {"adapter": "change_engine",
                                  "versionSet": "set-example"}, "blueprintId": "b", "countryPack": "sa"})
    site.config["components"] = [{"id": "core.customer", "versionRange": "^1.0.0"}]
    site.config["entities"] = [{"id": "customer", "fields": [], "components": [{"component": "core.customer",
                                                                                 "mode": "extends"}]}]
    site.config["settings"] = {"compliance": {"eInvoicing": {"componentId": "core.customer"}}}
    site.config["locations"] = [{"id": "main"}]
    return site


def test_wherever_the_step_runner_puts_a_component_the_check_names_it_or_refuses():
    """Each naming and component-free kind, at each pointer, property and value shape: when the step runner leaves a
    component id in the record (or a component place it cannot read), the check named that id or refused the step."""
    a = ChangeEngineAdapter(test_hooks=True)
    kinds = sorted(engine_mod.COMPONENT_NAMING_KINDS | engine_mod.COMPONENT_FREE_KINDS)
    checked = 0
    for kind in kinds:
        form = engine_mod._write_form(kind)
        for pointer in _PLACES_IN:
            for prop in (_PROPERTIES_IN if form in ("settings", "property") else [None]):
                for value in _VALUES_IN:
                    params = {"property": prop, "before": None, "after": value} if prop else {"definition": value}
                    step = _step(kind, 1, {"kind": kind.split(".")[0], "id": "core.customer", "parents": []},
                                 pointer, params)
                    named = engine_mod._named_components(step)
                    site = _seeded_record()
                    try:
                        a._exec(site, copy.deepcopy(step), persist_storage=False)
                    except Exception:  # the step runner refuses this shape itself
                        continue
                    refs = engine_mod._held_components(site)
                    checked += 1
                    if refs is None or _MARK in refs.values():
                        assert named is None or _MARK in named, (kind, pointer, prop, value, named)
    assert checked > 500


_POINTERS_ALL = ["", "/components", "/components/core.customer", "/components/core.customer/x", "/entities",
                 "/entities/customer", "/entities/customer/fields", "/entities/customer/components",
                 "/entities/customer/components/core.customer", "/entities/customer/components/core.bound",
                 "/entities/#1", "/entities/1", "/compliance", "/compliance/eInvoicing", "/settings",
                 "/settings/compliance", "/locations/main", "/modules/x", "/x"]


def _record_with_three_places():
    """The seeded record with a different id in each component place, so a place taken out shows; one more entity
    without an id binds its own component."""
    site = _seeded_record()
    site.config["entities"][0]["components"][0]["component"] = "core.bound"
    site.config["entities"].append({"fields": [], "components": [{"component": "core.keyless", "mode": "extends"}]})
    site.config["settings"]["compliance"]["eInvoicing"]["componentId"] = "core.einv"
    return site


def test_what_the_check_takes_as_run_after_a_step_covers_what_the_step_runner_leaves():
    """Every kind, removal and reorder kinds too, at each pointer: when the check takes a step and the step runner runs
    it, each component the record then holds is one the check counted as run after that step."""
    a = ChangeEngineAdapter(test_hooks=True)
    kinds = sorted(engine_mod.COMPONENT_NAMING_KINDS | engine_mod.COMPONENT_FREE_KINDS
                   | engine_mod.COMPONENT_REMOVAL_KINDS)
    checked = 0
    for kind in kinds:
        form = engine_mod._write_form(kind)
        for pointer in _POINTERS_ALL:
            for prop in (["/id", "/component", "/eInvoicing", "/parameters/a"] if form in ("settings", "property")
                         else [None]):
                last = pointer.rsplit("/", 1)[-1]
                for value in [_MARK, None, {"id": last}, {"component": last}, {"id": "core.customer"},
                              {"component": "core.customer"}, {"id": last, "component": last}]:
                    params = ({"property": prop, "before": None, "after": value} if prop else
                              {"definition": value, "order": ["core.customer"]})
                    step = _step(kind, 1, {"kind": kind.split(".")[0], "id": "core.customer", "parents": []},
                                 pointer, params)
                    if engine_mod._named_components(step) is None:
                        continue  # refused at the step
                    site = _record_with_three_places()
                    try:
                        counted = engine_mod._components_after(engine_mod._held_components(site), [step])
                    except Exception:  # the check turns this into a refusal
                        continue
                    try:
                        a._exec(site, copy.deepcopy(step), persist_storage=False)
                    except Exception:  # the step runner refuses this shape itself
                        continue
                    left = engine_mod._held_components(site)
                    checked += 1
                    assert left is not None and set(left.values()) <= set(counted.values()), (
                        kind, pointer, prop, value, left, counted)
    assert checked > 400


def _runs_bound(a, cid=_NEW, where="binding"):
    """Through the store: the site's record binds `cid` (an entity binding, or the e-invoicing component) without it
    standing in the record's component list."""
    site = a.store.get_site("t_alpha")
    if where == "binding":
        site.config["entities"].append({"id": "widget", "fields": [], "components": [{"component": cid,
                                                                                      "mode": "extends"}]})
    else:
        site.config["settings"].setdefault("compliance", {})["eInvoicing"] = {"componentId": cid}
    a.store.save_site(site)


@pytest.mark.parametrize("where", ["binding", "e-invoicing"])
def test_a_component_the_record_binds_is_one_the_site_runs(where):
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    _runs_bound(a, where=where)
    refused_without_effect(a, "plan", _change(), pointer="/components")
    _reaches_a_handler(call(a, "plan", _change(comps=_LISTED + [_NEW], inv_comps=_LISTED + [_NEW])))


@pytest.mark.parametrize("damage", ["binding id not text", "e-invoicing id not text", "entities not a list",
                                    "entity not an object", "binding with a key"])
def test_a_record_whose_bindings_cannot_be_read_is_refused(damage):
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    site = a.store.get_site("t_alpha")
    if damage == "binding id not text":
        site.config["entities"].append({"id": "widget", "fields": [], "components": [{"component": 7}]})
    elif damage == "e-invoicing id not text":
        site.config["settings"]["compliance"] = {"eInvoicing": {"componentId": ["core.item"]}}
    elif damage == "entities not a list":
        site.config["entities"] = {"customer": {}}
    elif damage == "binding with a key":
        site.config["entities"].append({"id": "widget", "fields": [], "components": [
            {"component": "core.item", "id": "core.item", "mode": "extends"}]})
    else:
        site.config["entities"].append(None)
    a.store.save_site(site)
    refused_without_effect(a, "plan", _change(), pointer="/components")


def test_a_change_that_drops_a_bound_component_with_its_bindings_still_plans():
    """Removing the entity that binds a component, or moving e-invoicing to another one, takes that reference out."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a, ids=(*_RUNS, _NEW))
    _runs_bound(a)
    gone = _step("entity.quarantine", 16, {"kind": "entity", "id": "widget", "parents": []}, "/entities/widget",
                 {"definition": {"id": "widget"}})
    back = _step("entity.add", 4, {"kind": "entity", "id": "widget", "parents": []}, "/entities/widget",
                 {"definition": {"id": "widget", "fields": [], "components": [{"component": _NEW, "mode": "extends"}]}},
                 ddl="additive")
    with_new = _LISTED + [_NEW]
    _reaches_a_handler(call(a, "plan", _change(forward=[gone, _off(_NEW)], inverse=[_on(_NEW), back],
                                               inv_comps=with_new)))
    b = ChangeEngineAdapter(test_hooks=True)
    _running(b, ids=(*_RUNS, _NEW))
    _runs_bound(b, where="e-invoicing")
    move = _step("settings.set", 1, _COMPLIANCE, "/compliance", {"property": "/eInvoicing/componentId",
                                                                 "before": _NEW, "after": "core.customer"})
    undo = _step("settings.set", 1, _COMPLIANCE, "/compliance", {"property": "/eInvoicing/componentId",
                                                                 "before": "core.customer", "after": _NEW})
    _reaches_a_handler(call(b, "plan", _change(forward=[move, _off(_NEW)], inverse=[undo, _on(_NEW)],
                                               inv_comps=with_new)))


def test_a_same_key_retry_gets_its_stored_outcome_first():
    """ADR-0041: a finished apply sent again with the same key and input is answered from its stored outcome, whatever
    the record holds now; another input, a run still in progress or a new key are checked as usual."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change()
    short = _on_top(art, _change(comps=_REST, inv_comps=_REST), "5")
    early = {"idempotencyKey": key(), "artifact": short, "planToken": "pln_" + "a" * 40,
             "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}}
    first = a.call("apply", ctx(version="0.3.0"), copy.deepcopy(early))
    assert first["ok"] and first["result"]["status"] == "rejected", first
    _, done = _keyed(a, art)
    assert done["ok"] and done["result"]["status"] == "applied", done
    again = a.call("apply", ctx(version="0.3.0"), copy.deepcopy(early))  # the record now stands at its base
    assert again["ok"] and again.get("replayed") and again["result"] == first["result"], again

    b = ChangeEngineAdapter(test_hooks=True)
    _running(b)
    inp, done = _keyed(b, art)
    assert done["ok"] and done["result"]["status"] == "applied", done
    _damage(b, "no list")
    again = b.call("apply", ctx(version="0.3.0"), copy.deepcopy(inp))
    assert again["ok"] and again.get("replayed") and again["result"] == done["result"], again
    other = {**copy.deepcopy(inp), "artifact": _change(forward=[_off("core.item")], inverse=[_on("core.item")],
                                                       comps=_REST)}
    refused(b.call("apply", ctx(version="0.3.0"), other), pointer="/components")
    refused(call(b, "apply", art), pointer="/components")


def test_a_run_still_in_progress_is_checked_as_usual():
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    art = _change()
    inp = {"idempotencyKey": key(), "artifact": art, "planToken": "pln_" + "a" * 40,
           "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}}
    status, _ = a.store.acquire_operation("t_alpha", "apply", inp["idempotencyKey"], engine_mod.sha(inp), "op_erp046",
                                          {}, {}, lock=False, lease_seconds=600)
    assert status == "acquired"
    _damage(a, "no list")
    refused(a.call("apply", ctx(version="0.3.0"), copy.deepcopy(inp)), pointer="/components")


@pytest.mark.parametrize("op", ["plan", "preview", "apply", "rollback"])
def test_only_a_finished_apply_or_rollback_counts_as_answered(op):
    """The stored outcome is looked up for apply and rollback only; a plan or a preview is always checked."""
    a = ChangeEngineAdapter(test_hooks=True)
    _running(a)
    inp = {"idempotencyKey": key(), "artifact": _change()}
    a.store.idem_put("t_alpha", op, inp["idempotencyKey"], engine_mod.sha(inp), {"ok": True})
    assert a._answered_before("t_alpha", op, inp) is (op in ("apply", "rollback"))


# ------------------------------------------------------------------ a bound document type names its component (4.4)
def _posting_definition(entity_id, components):
    """A minimal definition of `entity_id`; `components` is put as its binding list unless it is `...` (no key)."""
    defn = {"id": entity_id, "labels": {"ar": "v", "en": entity_id},
            "fields": [{"id": "note_text", "type": "string", "labels": {"ar": "n", "en": "Note"}}]}
    if components is not ...:
        defn["components"] = components
    return defn


def _entity_change(entity_id="sales_invoice", components=..., where="forward"):
    """The bound sample with one `entity.add` of `entity_id` in place of its field step (and the entity's quarantine as
    its undo); `where="inverse"` swaps them, so the stored inverse carries the `entity.add`."""
    art = copy.deepcopy(bound())
    add = {"seq": 1, "phase": 4, "kind": "entity.add", "subject": {"kind": "entity", "id": entity_id, "parents": []},
           "pointer": f"/entities/{entity_id}", "impact": "data_shape", "ddlImpact": "additive", "reversible": True,
           "params": {"definition": _posting_definition(entity_id, components)}, "sourceOps": [f"/entities/{entity_id}"]}
    drop = dict(copy.deepcopy(add), phase=16, kind="entity.quarantine", impact="destructive", ddlImpact="none")
    art["steps"], art["inverse"]["steps"] = ([add], [drop]) if where == "forward" else ([drop], [add])
    art["postConditions"], art["inverse"]["postConditions"] = [], []
    return _seal(art)


POSTING = ["sales_invoice", "purchase_invoice", "delivery_note", "purchase_receipt"]


def test_the_document_types_that_post_are_the_ones_the_mapping_contract_says_post():
    posting = set()
    for path in sorted((REPO_ROOT / "contracts" / "examples").glob("engine-mapping-*.json")):
        mapping = json.loads(path.read_text(encoding="utf-8"))
        posting |= {e["blueprintEntity"] for e in mapping.get("entities", []) if e.get("ledgerEffect", "none") != "none"}
    assert posting >= set(POSTING)
    assert engine_mod.POSTING_ENTITY_IDS == frozenset(posting)


@pytest.mark.parametrize("op", ["plan", "preview", "apply"])  # a rollback runs the inverse: the test below
@pytest.mark.parametrize("entity_id", POSTING)
def test_on_a_production_site_a_document_type_that_posts_needs_a_binding_that_names_its_component(entity_id, op):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    refused_without_effect(a, op, _entity_change(entity_id), pointer="/steps/0")


@pytest.mark.parametrize("entity_id", ["sales__invoice", "sales_invoice_", "stock_entry", "payment_entry",
                                       "stock_reconciliation", "journal_entry"])
def test_an_id_is_judged_by_the_engine_type_it_resolves_to(entity_id):
    """Another spelling of a type that posts, and engine types that post which no mapping example names yet."""
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    refused_without_effect(a, "plan", _entity_change(entity_id), pointer="/steps/0")


@pytest.mark.parametrize("components", [[], None, "core.sales_invoice", [{"mode": "implements"}],
                                        [{"component": "", "mode": "implements"}], [{"component": 7}], ["core.sales_invoice"]])
def test_a_binding_list_that_names_no_component_is_refused_as_none(components):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    refused_without_effect(a, "plan", _entity_change(components=components), pointer="/steps/0")


def test_the_stored_inverse_is_judged_too():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    for op in OPS:
        refused_without_effect(a, op, _entity_change(where="inverse"), pointer="/inverse/steps/0")


def test_a_binding_that_names_its_component_passes_the_check():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    art = _entity_change(components=[{"component": "core.sales_invoice", "mode": "implements"}])
    r = call(a, "plan", art)
    assert r["ok"], r


@pytest.mark.parametrize("entity_id", ["supplier", "widget"])
def test_a_document_type_that_does_not_post_needs_no_binding(entity_id):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    r = call(a, "plan", _entity_change(entity_id))
    assert r["ok"], r


def test_a_sandbox_site_on_a_test_adapter_is_not_judged():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a, site_class="sandbox", initial=bound_initial())
    r = call(a, "plan", _entity_change())
    assert r["ok"], r


def test_a_production_adapter_judges_every_site_class():
    a = ChangeEngineAdapter(environment="production", store=DurableStandIn("t_alpha"))
    at_rev1(a, site_class="sandbox", initial=bound_initial())
    refused_without_effect(a, "plan", _entity_change(), pointer="/steps/0")


def test_an_entity_id_that_cannot_be_read_is_refused():
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    art = copy.deepcopy(_entity_change())
    art["steps"][0]["subject"]["id"] = 7
    assert engine_mod._unbound_posting_steps(art["steps"]) == [0]
    art["steps"][0]["subject"]["id"], art["steps"][0]["pointer"] = "sales_invoice", None
    assert engine_mod._unbound_posting_steps(art["steps"]) == [0]
    art["steps"][0]["pointer"], art["steps"][0]["params"] = "/entities/sales_invoice", []
    assert engine_mod._unbound_posting_steps(art["steps"]) == [0]


def test_a_finished_run_sent_again_gets_its_stored_outcome(monkeypatch):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    art = _entity_change()
    monkeypatch.setattr(engine_mod, "POSTING_ENTITY_IDS", frozenset())  # as a run finished before the check
    plan = call(a, "plan", art)["result"]
    inp = {"idempotencyKey": key(), "artifact": art, "planToken": plan["planToken"],
           "approvals": {"changeApproved": ULID, "gateApproved": ULID, "teamReviewed": ULID}}
    first = a.call("apply", ctx(version="0.3.0"), inp)
    assert first["ok"], first
    monkeypatch.undo()
    again = a.call("apply", ctx(version="0.3.0"), inp)
    assert again["ok"] and again["result"] == first["result"], again
    refused_without_effect(a, "plan", _entity_change("purchase_invoice"), pointer="/steps/0")


# ------------------------------------------------------------------ fix round 1: a rollback judges the part that runs
@pytest.mark.parametrize("entity_id", POSTING)
def test_on_a_rollback_the_check_judges_the_inverse_the_part_that_runs(entity_id):
    """The forward's `entity.add` of a type that posts with no binding does not run on a rollback (its inverse, the
    quarantine, does), so the binding check does not refuse it there; plan, preview and apply still judge both parts."""
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    r = call(a, "rollback", _entity_change(entity_id))
    assert not (r.get("ok") is False and r["error"]["code"] == "component_not_eligible"), r
    for op in ("plan", "preview", "apply"):
        refused_without_effect(a, op, _entity_change(entity_id), pointer="/steps/0")


@pytest.mark.parametrize("entity_id", POSTING)
def test_a_rollback_whose_inverse_adds_a_type_that_posts_with_no_binding_is_still_refused(entity_id):
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    refused_without_effect(a, "rollback", _entity_change(entity_id, where="inverse"), pointer="/inverse/steps/0")


def test_a_rollback_with_no_usable_inverse_is_refused_before_the_check():
    """The schema refuses an empty or missing inverse first; the check's own guard (as `_run` picks the part) stays."""
    a = ChangeEngineAdapter(test_hooks=True)
    at_rev1(a)
    for inverse in ({}, None):
        art = copy.deepcopy(_entity_change())
        art["inverse"] = inverse
        refused_without_effect(a, "rollback", art, code="invalid_request", fields=["/input/forwardArtifact/inverse"])


def test_a_step_where_only_the_subject_s_id_posts_is_judged():
    """Pointer and definition name a type that does not post; the subject names one: fail closed (`any` of the three)."""
    art = copy.deepcopy(_entity_change("sales_invoice"))
    step = art["steps"][0]
    step["pointer"], step["params"]["definition"]["id"] = "/entities/supplier", "supplier"
    assert engine_mod._unbound_posting_steps(art["steps"]) == [0]
    step["subject"]["id"] = "supplier"
    assert engine_mod._unbound_posting_steps(art["steps"]) == []
