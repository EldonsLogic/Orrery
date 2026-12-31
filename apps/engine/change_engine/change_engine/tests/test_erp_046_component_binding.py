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
    return _load_example(f"compiled-artifact-{name}.json")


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
    art = copy.deepcopy(bound())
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
_NO_WRITE_POINTER = {"component": "/components/widget", "approval": "/approvals/widget", "entity": "/entities/customer"}
_NO_WRITE_PHASE = {"component.enable": 2, "component.configure": 2, "component.disable": 18, "approval.upsert": 9,
                   "approval.disable": 12, "entity.set_property": 6}


def _no_write_step(kind, seq=1):
    section = kind.split(".")[0]
    if kind.endswith((".configure", ".set_property")):
        params = {"property": "/labels", "before": None, "after": {"en": "W", "ar": "W"}}
    else:
        params = {"definition": {"id": "widget", "labels": {"en": "W", "ar": "W"}}}
    pointer = _NO_WRITE_POINTER[section]
    return {"seq": seq, "phase": _NO_WRITE_PHASE[kind], "kind": kind,
            "subject": {"kind": section, "id": pointer.rsplit("/", 1)[1], "parents": []}, "pointer": pointer,
            "impact": "config", "ddlImpact": "none", "reversible": True, "params": params, "sourceOps": [pointer]}


def _no_write_artifact(kind, inverse_kind=None):
    """The bound 0.3.0 sample carrying one no-write step (forward), or its field.add with a no-write inverse."""
    art = copy.deepcopy(bound())
    if inverse_kind:
        art["inverse"]["steps"], art["inverse"]["postConditions"] = [_no_write_step(inverse_kind)], []
    else:
        art["steps"], art["postConditions"] = [_no_write_step(kind)], []
    return _seal(art)


def _seed_widgets(a, tenant="t_alpha"):
    """Through the store: a component and an approval to configure or disable (only the adapter's document holds them)."""
    site = a.store.get_site(tenant)
    for section in ("components", "approvals"):
        site.config[section].append({"id": "widget", "labels": {"en": "W", "ar": "W"}})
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
    art = _no_write_artifact(None, inverse_kind="component.disable")
    assert apply(a, art)["result"]["status"] == "applied"  # the forward is a field add the engine writes
    before, events = snapshot(a), len(a.events())
    out = call(a, "rollback", art)
    assert out["ok"] and out["result"]["status"] == "rejected", out
    err = out["result"]["error"]
    assert (err["code"], err["stage"], err["retryable"], err["details"]) == (
        "plan_rejected", "inspect", False, {"stepSeq": 1, "reasonCode": "unsupported_step_kind"}), err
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
