"""ADP-C-079 (since 0.5.0, engine-adapter.md 9.4 item 8), first part: the three module steps in plan, preview, apply, export
and rollback, what cannot run, the one way to compare two nodes, the read-back and the undo of a failed run.

On the test adapter; most cases take a build of it that lets `manufacturing` through (module_build.py). Synthetic data only."""
import copy
import itertools
import json

import pytest

from adapter import testkit as t
from adapter.fake import FakeAdapter
from adapter.contract import canon
from adapter.fake_backward import named, names_what_is_missing
from adapter.fake_modules import EXPORTED_MODULE, after, bare, refusal
from adapter.harness import FakeHarness
from conftest import CheckedHarness, assert_no_effect
from module_build import KEYS, M, WithCertified, apply, compiled, modules, plan, reasons, revision, rollback, sample, send, site_on
from compiler.backward import step_references  # noqa: E402  (module_build puts the compiler on the path)

SETS = [c for n in range(5) for c in itertools.combinations(KEYS, n) if "marketing" not in c or "crm" in c]  # BP-MOD-019
GATED = ("gated", "storage_not_additive")


def bare_all(nodes):
    return {k: bare(v) for k, v in nodes.items()}


def between(frm, to):
    """(base revision, artifact) of a change from one set of modules to another."""
    base, target = M._with(frm, 1), M._with(to, 2)
    return base, M.between(base, target, valid=False)


def changed(edit, key="crm"):
    """(base revision, artifact) of a configure of one module of the example."""
    base, target = M._example(), M._example()
    target["meta"]["revision"] += 1
    edit(target["modules"][key])
    return base, M.between(base, target)


# ------------------------------------------------------------------ versions and lists
def test_adp_c_079_the_module_kinds_and_key_are_listed_with_the_version_and_only_then(h):
    def listed(harness):
        caps = harness.call("capabilities", t.ctx("platform"), {})["result"]
        kinds = {k["kind"]: k["support"] for k in caps["stepKinds"] if k["kind"].startswith("module.")}
        return ("0.5.0" in caps["artifactSchemaVersions"], any(v.startswith("0.5.") for v in caps["contractVersions"]),
                kinds, caps["exportedProperties"].get("module"))
    schema, contract, kinds, key = listed(h)
    assert schema == contract == bool(kinds) == (key is not None)
    assert listed(CheckedHarness(FakeHarness(FakeAdapter()))) == (
        True, True, {f"module.{k}": "gated" for k in ("enable", "configure", "disable")}, EXPORTED_MODULE)


@pytest.mark.parametrize("version", ["0.4.2", "0.3.0"])
def test_adp_c_079_a_mixed_pair_is_refused_with_no_effect(version):
    art = sample("configure")
    h = site_on(M.revisions("configure")[0], art)
    before = t.snapshot(h)
    for op in ("plan", "preview"):
        assert t.code_of(send(h, op, art, version=version)) == "unsupported_contract_version"
    assert_no_effect(h, "t_alpha", before, 0)


# ------------------------------------------------------------------ the four samples
@pytest.mark.parametrize("name", M.NAMES)
def test_adp_c_079_a_sample_is_planned_applied_read_back_and_rolled_back(name):
    base, target = M.revisions(name)
    art = sample(name)
    h = site_on(base, art)
    before = t.export(h)
    planned = plan(h, art)
    for step, judged in zip(art["steps"], planned["steps"]):
        if step["kind"].startswith("module."):
            assert (judged["disposition"], judged["reasonCode"]) == GATED and judged["ddlImpact"] == step["ddlImpact"]
    assert planned["verdict"] == "needs_gate_approval"
    seen = send(h, "preview", art, includeExport=True)["result"]
    assert t.export(h) == before  # no side effects
    assert apply(h, art)["status"] == "applied"
    now = t.export(h)
    assert now["exportHash"] == seen["predictedExportHash"] and canon(now["export"]) == canon(seen["predictedExport"])
    assert now["export"]["sections"].get("modules", {}) == bare_all(target.get("modules", {}))
    off = [s["pointer"] for s in art["steps"] if s["kind"] == "module.disable"]
    assert [r for r in now["retained"] if r["pointer"].startswith("/modules/")] == [{"pointer": p, "state": "disabled"} for p in off]
    assert rollback(h, art)["status"] == "applied"
    assert canon(t.export(h)["export"]) == canon(before["export"])
    assert not h.dropped_data()


@pytest.mark.parametrize("name,change", [("enable", "enable"), ("configure", "replace"), ("disable", "disable")])
def test_adp_c_079_the_preview_says_what_becomes_of_each_module(name, change):
    art = sample(name)
    rows = send(site_on(M.revisions(name)[0], art), "preview", art)["result"]["delta"]
    assert rows == [{"change": change, "pointer": s["pointer"]} for s in art["steps"]]


def test_adp_c_079_the_initial_build_and_the_next_plans_through_the_adapter_alone():
    """No site made by hand: built, two modules on, one off, on again, all with the compiler's artifacts."""
    off, on = revision((), 1), revision(("crm", "projects"), 2)
    less, again = revision(("projects",), 3), revision(("crm", "projects"), 4)
    build = compiled(off)
    h = CheckedHarness(FakeHarness(FakeAdapter()))
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    assert apply(h, build)["status"] == "applied" and modules(h) is None
    for base, target in ((off, on), (on, less), (less, again)):
        change = compiled(target, base)
        restore = target is again
        assert not restore or send(h, "preview", change)["result"]["delta"] == [{"change": "restore", "pointer": "/modules/crm"}]
        assert apply(h, change)["status"] == "applied"
        assert modules(h) == bare_all(target["modules"])
    assert not [r for r in t.export(h)["retained"] if r["pointer"].startswith("/modules/")]


def test_adp_c_079_a_first_build_that_has_modules_is_undone_without_a_stored_inverse():
    """5.6.2: base null has no inverse, so what the run switched on is switched off from the journal."""
    build = compiled(revision(("crm",), 1))
    assert build["inverse"] is None and "module.enable" in [s["kind"] for s in build["steps"]]
    h = CheckedHarness(FakeHarness(FakeAdapter()))
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    before = t.export(h)["exportHash"]
    h.fault("reconcile")
    out = apply(h, build)
    assert out["status"] == "compensated" and out["exportHash"] == before == t.export(h)["exportHash"]
    assert {"pointer": "/modules/crm", "state": "disabled"} in t.export(h)["retained"]
    assert apply(h, build)["status"] == "applied"


# ------------------------------------------------------------------ export
def test_adp_c_079_the_export_has_no_provenance_and_keeps_the_order_of_every_list():
    base, art = between(("crm",), ("crm", "marketing"))
    h = site_on(base, art)
    assert apply(h, art)["status"] == "applied"
    held, node = modules(h)["marketing"], M._example()["modules"]["marketing"]
    assert "provenance" in node and "provenance" not in canon(modules(h)).decode()
    assert [e["id"] for e in held["segments"]] == [e["id"] for e in node["segments"]]
    assert set(held) == set(node) - {"provenance"}


def test_adp_c_079_the_adapter_exports_every_setting_the_blueprint_has_for_a_module():
    defs = json.loads((t.EXAMPLES.parent / "blueprint.schema.json").read_text(encoding="utf-8"))["$defs"]
    settings = {p for key in KEYS for p in defs[key + "Module"]["properties"]}
    assert EXPORTED_MODULE == sorted(settings - {"provenance"})


# ------------------------------------------------------------------ what cannot run
def _alone(base, art, pointer):
    """`art` with only the module step at `pointer`, on both sides."""
    for part in (art, art["inverse"]):
        part["steps"] = [{**s, "seq": 1} for s in part["steps"] if s["pointer"] == pointer]
        part["postConditions"] = [{"id": "pc_001", "pointer": pointer,
                                   "check": "disabled" if part["steps"][0]["kind"] == "module.disable" else "exists"}]
    return base, t.seal(art)


CASES = {
    "configure of a module that is off": (lambda: changed(lambda n: n["lostReasons"].pop()), ("projects",), "subject_missing"),
    "disable of a module that is off": (lambda: between(("projects",), ()), (), "subject_missing"),
    "enable of a module that is on": (lambda: between((), ("projects",)), ("projects",), "subject_exists"),
    "marketing while crm is off": (lambda: between(("crm",), ("crm", "marketing")), (), "subject_missing"),
    "crm off while marketing stays": (lambda: _alone(*between(("crm", "marketing"), ()), "/modules/crm"), ("crm", "marketing"), "subject_in_use"),
}


@pytest.mark.parametrize("name", CASES)
def test_adp_c_079_a_module_step_that_cannot_run_is_blocked_with_no_effect(name):
    make, on, reason = CASES[name]
    base, art = make()
    h = site_on({**base, "modules": M._with(on, 1).get("modules", {})}, art)
    before = t.snapshot(h)
    assert plan(h, art)["verdict"] == "rejected" and reasons(h, art) == [("blocked", reason)]
    out = apply(h, art)
    assert out["status"] == "rejected" and out["error"]["details"] == {"stepSeq": 1, "reasonCode": reason}
    assert_no_effect(h, "t_alpha", before, 0, ["blueprint.apply_failed"])


def test_adp_c_079_crm_and_marketing_go_off_and_come_on_in_one_plan():
    for frm, to in ((("crm", "marketing"), ()), ((), ("crm", "marketing"))):
        base, art = between(frm, to)
        h = site_on(base, art)
        assert [s["pointer"] for s in art["steps"]][-2:] == ["/modules/crm", "/modules/marketing"]
        assert set(reasons(h, art)) == {GATED} and apply(h, art)["status"] == "applied"


@pytest.mark.parametrize("gone,edit", [
    ("/components/gone.core", lambda n: n.update(component="gone.core")),
    ("/components/gone.core", lambda n: n["timesheets"].update(invoicingComponent="gone.core")),
    ("/entities/gone_task", lambda n: n["entities"].update(task="gone_task")),
    *(("/roles/gone_role", lambda n, part=part: n["roles"].update({part: ["owner", "gone_role"]})) for part in ("manage", "work", "view")),
    ("/roles/gone_role", lambda n: n["views"][0].update(visibleToRoles=["gone_role"])),
    ("/roles/gone_role", lambda n: n.update(segments=[{"visibleToRoles": ["gone_role"]}])),
    ("/locations/gone_place", lambda n: n.update(warehouses={"workInProgress": "gone_place"})),
])
def test_adp_c_079_an_element_that_a_module_names_has_to_be_there(gone, edit):
    base, art = between((), ("projects",))
    site, step = site_on(base, art).adapter.sites["t_alpha"], copy.deepcopy(art["steps"][-1])
    assert not names_what_is_missing(site, step)
    edit(step["params"]["definition"])
    for s in (step, {**step, "kind": "module.configure", "params": {"before": {}, "after": step["params"]["definition"]}}):
        assert gone in named(s) and names_what_is_missing(site, s)
    assert not names_what_is_missing(site, {**step, "kind": "module.disable"})  # what goes off names nothing


def test_adp_c_079_a_module_that_names_a_role_the_site_lacks_is_missing_it():
    base, art = between((), ("projects",))
    h = site_on({**base, "roles": []}, art)
    assert reasons(h, art) == [("blocked", "subject_missing")]


def test_adp_c_079_the_names_a_module_step_has_are_the_compilers():
    for name in M.NAMES:
        for step in [*sample(name)["steps"], *sample(name)["inverse"]["steps"]]:
            if step["kind"].startswith("module."):
                assert named(step) == step_references(step)
    base, art = between((), KEYS)
    assert [named(s) for s in art["steps"]] == [step_references(s) for s in art["steps"]]


# ------------------------------------------------------------------ one way to compare
def _provenance_only(node):
    node["provenance"] = {"source": "interview", "humanEdited": True}
    for part in ("emailTemplates", "abTests"):
        for entry in node.get(part, []):
            entry["provenance"] = {"source": "interview", "humanEdited": True}


def _another_value(node):
    node["component"] = "other.core"


@pytest.mark.parametrize("edit,reason", [(_provenance_only, None), (_another_value, "definition_conflict")])
def test_adp_c_079_a_module_that_the_site_holds_otherwise_blocks_the_step(edit, reason):
    judged = ("blocked", reason) if reason else GATED
    for base, art in (changed(lambda n: n["lostReasons"].pop()), changed(lambda n: n["segments"].pop(), "marketing"),
                      between(("projects",), ())):
        h = site_on(base, art)
        edit(h.adapter.sites["t_alpha"].config["modules"][art["steps"][0]["subject"]["id"]])
        assert reasons(h, art) == [judged]


@pytest.mark.parametrize("edit,reason", [(_provenance_only, None), (_another_value, "definition_conflict")])
def test_adp_c_079_a_module_that_was_switched_off_comes_back_only_as_it_was(edit, reason):
    base, art = between(("crm",), ("crm", "marketing"))
    h = site_on(base, art)
    assert apply(h, art)["status"] == rollback(h, art)["status"] == "applied"
    edit(h.adapter.sites["t_alpha"].retained["/modules/marketing"]["definition"])
    assert reasons(h, art) == [("blocked", reason) if reason else GATED]


def test_adp_c_079_a_number_and_a_yes_are_two_values():
    base, art = changed(lambda n: n["lostReasons"].pop())
    h = site_on(base, art)
    h.adapter.sites["t_alpha"].config["modules"]["crm"]["campaignLink"] = 1
    assert reasons(h, art) == [("blocked", "definition_conflict")]


@pytest.mark.parametrize("node", [{"emailTemplates": "text"}, {"emailTemplates": ["text", 1, None]}, {"abTests": {"a": 1}}, {}])
def test_adp_c_079_a_node_of_a_shape_no_compiler_makes_is_still_compared(node):
    assert canon(bare({**node, "provenance": {}})) == canon(node)


# ------------------------------------------------------------------ data and read-back
def test_adp_c_079_values_are_kept_when_a_stage_is_dropped_or_the_module_goes_off():
    base, art = changed(lambda n: n["pipeline"]["stages"].pop(1))
    h = site_on(base, art)
    pointer = next(f"/entities/opportunity/fields/{f['id']}" for e in base["entities"] if e["id"] == "opportunity" for f in e["fields"])
    h.data_probe(pointer, "proposal")
    assert apply(h, art)["status"] == "applied" and h.data_probe(pointer) == "proposal"
    assert rollback(h, art)["status"] == "applied" and h.data_probe(pointer) == "proposal"
    base, art = between(("crm",), ())
    h = site_on(base, art)
    h.data_probe(pointer, "proposal")
    assert apply(h, art)["status"] == "applied" and h.data_probe(pointer) == "proposal"
    assert not h.dropped_data()


class LosesASetting(WithCertified):
    """Writes the module, but one setting does not arrive: `exists` and the count of modules see nothing of it."""
    kinds, once = (), True

    def _exec(self, site, step):
        super()._exec(site, step)
        if site is self.sites["t_alpha"] and self.once and step["kind"] in self.kinds:
            self.once = False
            site.config["modules"][step["subject"]["id"]]["component"] = "other.core"


@pytest.mark.parametrize("name", ["enable", "configure"])
def test_adp_c_079_a_setting_that_did_not_arrive_fails_the_run(name):
    art = sample(name)
    adapter = LosesASetting()
    adapter.kinds = ("module." + name,)
    h = site_on(M.revisions(name)[0], art, adapter)
    before = t.export(h)["exportHash"]
    out = apply(h, art)
    assert all(pc["passed"] for pc in out["postConditions"])  # they do not prove it
    assert out["status"] == "compensated" and out["exportHash"] == before == t.export(h)["exportHash"]
    assert out["error"]["code"] == "postcondition_failed"
    assert out["error"]["details"] == {"stepSeq": 1, "pointer": art["steps"][0]["pointer"]}
    assert [s for s in out["stages"] if s["stage"] == "reconcile"] == [{"stage": "reconcile", "status": "failed"}]


def test_adp_c_079_a_module_that_stayed_on_fails_the_run_also_without_a_post_condition_for_it():
    class StaysOn(WithCertified):
        def _exec(self, site, step):
            on = site.config["modules"]
            super()._exec(site, step)
            if site is self.sites["t_alpha"] and step["kind"] == "module.disable":
                site.config["modules"] = on
    base, art = between(("crm", "projects"), ("projects",))
    art["postConditions"] = [{"id": "pc_001", "check": "exists", "pointer": "/modules/projects"}]
    out = apply(site_on(base, t.seal(art), StaysOn()), art)
    assert out["error"]["code"] == "postcondition_failed" and out["error"]["details"] == {"stepSeq": 1, "pointer": "/modules/crm"}


@pytest.mark.parametrize("to,expected", [((), 1), (("projects",), 0), (("projects",), 2)])
def test_adp_c_079_a_wrong_number_of_modules_fails_the_run(to, expected):
    base, art = between(("projects",) if not to else (), to)
    count = next(pc for pc in art["postConditions"] if pc["check"] == "count_equals")
    assert count["pointer"] == "/modules" and count["expected"] == len(to)
    count["expected"] = expected
    h = site_on(base, t.seal(art))
    out = apply(h, art)
    assert out["status"] == "compensated" and out["error"]["details"] == {"postConditionId": count["id"]}


# ------------------------------------------------------------------ the undo of a failed run
@pytest.mark.parametrize("frm", SETS, ids="-".join)
def test_adp_c_079_every_failed_run_between_two_sets_of_modules_ends_on_its_base(frm):
    """Each way from this set to another, stopped at each step and at `reconcile`; and a rollback of it, stopped in the same way."""
    for to in (s for s in SETS if s != frm):
        base, art = between(frm, to)
        h = site_on(base, art)
        before = t.export(h)["exportHash"]
        for stage, seq in [*(("execute", s["seq"]) for s in art["steps"]), ("reconcile", None)]:
            h.fault(stage, step_seq=seq)
            assert apply(h, art)["status"] == "compensated" and t.export(h)["exportHash"] == before, (to, stage, seq)
        h = site_on(M._with(to, 2), art, applied=True)
        before = t.export(h)["exportHash"]
        for stage, seq in [*(("execute", s["seq"]) for s in art["inverse"]["steps"]), ("reconcile", None)]:
            h.fault(stage, step_seq=seq)
            assert rollback(h, art)["status"] == "compensated" and t.export(h)["exportHash"] == before, (to, stage, seq)


def test_adp_c_079_the_undo_goes_through_a_state_that_a_plan_refuses():
    """marketing on while crm is off: the only refusal that a run meets on its own way back, and it does not stop it."""
    met = set()
    for frm, to in itertools.permutations(SETS, 2):
        steps, undo = (M.module_steps([o for o in M.bpdiff.diff(a, b)["ops"] if o["path"][0] == "modules"], a, b)
                       for a, b in itertools.permutations((M._with(frm, 1), M._with(to, 1))))
        now = M._with(to, 1).get("modules", {})
        for step in reversed(steps):
            back = next(s for s in undo if s["pointer"] == step["pointer"])
            if code := refusal(now, back, undo):
                met.add((step["pointer"], {"crm", "marketing"} <= set(frm) - set(to), code))
            now = after(now, back)
        assert now == M._with(frm, 1).get("modules", {})
    assert met == {("/modules/marketing", True, "subject_missing")}


def test_adp_c_079_an_undo_that_does_not_end_on_the_base_is_not_called_undone():
    class LosesAStage(WithCertified):
        def _exec(self, site, step):
            super()._exec(site, step)
            if site is self.sites["t_alpha"] and step["kind"] == "module.enable":
                site.config["modules"][step["subject"]["id"]].pop("pipeline", None)
    base, art = between(("crm", "marketing"), ())
    h = site_on(base, art, LosesAStage())
    h.fault("reconcile")
    assert apply(h, art)["status"] == "recovery_required" and t.status(h)["state"] == "recovery_required"
