"""ADP-C-085 (since 0.5.0, 5.6.6 and 9.4 item 8): one plan switches a module on and gives a role more on an entity that is on
the site and whose mapping entry went with that module. The compiler makes the artifact (`test_cmp_modules.py`), so the
adapter's `plan` is what refuses it. An adapter that lists 0.5.0 has to pass the case itself; the test adapter does not list it,
so `RoleCheck` below lends it the module steps and the check, and the case is red without the check."""
import copy
import sys
from pathlib import Path

import pytest

from adapter import testkit as t
from adapter.harness import FakeHarness
from conftest import CheckedHarness
from test_fake_kept_documents import WithModules

sys.path += [str(Path(__file__).resolve().parents[1] / "compiler"), str(Path(__file__).resolve().parents[2] / "diff")]
import module_samples as M  # noqa: E402
import cmp_helpers as H  # noqa: E402
from compiler import compile_blueprint  # noqa: E402

LISTS = ["0.3.0", "0.4.0", "0.5.0"]


class RoleCheck(WithModules):
    """The rule of 5.6.6 as code: `role_refusal`, asked of the site as each step finds it."""
    bound = M.gone_entries(M.mapping_for(M._example()), M.mapping_for(M._with((), 1)))  # entity -> the module its entry goes with

    def _evaluate(self, site, artifact):
        self.there, self.waits = {e["id"] for e in site.config["entities"]}, {}  # an entity that this plan adds is not concerned
        result = super()._evaluate(site, artifact)
        for step in result["steps"]:
            if step["seq"] in self.waits:
                step["moduleOff"] = self.waits[step["seq"]]
        return result

    def _judge(self, site, step, split=({}, set())):
        if step["kind"] == "role.upsert":
            gone = {e: m for e, m in self.bound.items() if e in self.there and m not in site.config.get("modules", {})}
            before = next((r for r in site.config["roles"] if r["id"] == step["subject"]["id"]), None)
            if refused := M.role_refusal(before, step["params"]["definition"], gone):
                self.waits[step["seq"]] = refused[1]
                return "blocked", refused[0], step["ddlImpact"]
        return super()._judge(site, step, split)


def _permission(bp, entity="bom"):
    return next(p for p in bp["roles"][0]["permissions"] if p["entity"] == entity)


def _compiled(target, base=None):
    r = compile_blueprint(target, H.registry(M.manifests()), M.mapping_for(target), environment="sandbox", base=base,
                          base_mapping=M.mapping_for(base) if base else None, artifact_schemas=LISTS,
                          adapter_features={"splitLinkCycles": True})
    assert r.ok, [str(i) for i in r.errors]
    return r.artifact


def _send(h, op, artifact, **more):
    return h.call(op, t.ctx(version=artifact["artifactSchema"]), {"artifact": artifact, **more})


def _apply(h, artifact, planned):
    return _send(h, "apply", artifact, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, artifact))


def _applied(h, artifact):
    planned = _send(h, "plan", artifact)
    assert planned["ok"], planned
    out = _apply(h, artifact, planned["result"])
    assert out["ok"] and out["result"]["status"] == "applied", out


def _revisions():
    """bom is on the site and manufacturing is off; it is switched on; the owner may submit a bill of materials."""
    off, on = M._with((), 1), M._with(("manufacturing",), 2)
    for bp in (off, on):
        _permission(bp)["actions"].remove("submit")
    more = copy.deepcopy(on)
    _permission(more)["actions"].append("submit")
    return off, on, more


def right_too_early(h):
    off, on, more = _revisions()
    build = _compiled(off)
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    _applied(h, build)
    both = _compiled(more, off)
    assert [s["kind"] for s in both["steps"]] == ["role.upsert", "module.enable"]
    before, events = t.snapshot(h), len(h.events())
    planned = _send(h, "plan", both)
    assert planned["ok"], planned
    planned = planned["result"]
    role = planned["steps"][0]
    assert planned["verdict"] == "rejected" and (role["disposition"], role.get("reasonCode")) == ("blocked", "module_off")
    assert role["moduleOff"] == [{"role": "owner", "entity": "bom", "module": "manufacturing"}]
    refused = _apply(h, both, planned)["result"]
    assert refused["status"] == "rejected" and refused["error"]["details"]["reasonCode"] == "module_off"
    assert t.snapshot(h) == before
    assert {e["type"] for e in h.events()[events:]} <= {"blueprint.apply_failed"}
    # the way out: the module in a plan of its own, and the right in the next one
    alone = _compiled(on, off)
    if [s.get("reasonCode") for s in _send(h, "plan", alone)["result"]["steps"]] == ["unsupported_value_type"]:
        return False  # 9.4 item 8: no adapter can switch manufacturing on before BPL-058
    _applied(h, alone)
    _applied(h, _compiled({**more, "meta": {**more["meta"], "revision": 3}}, on))
    return True


@pytest.mark.usefixtures("module_steps")
def test_adp_c_085_a_right_does_not_come_with_the_module_it_waits_for(h):
    right_too_early(h)


def test_adp_c_085_the_reference_passes_and_without_the_check_it_does_not():
    assert right_too_early(CheckedHarness(FakeHarness(RoleCheck())))
    with pytest.raises(AssertionError, match="needs_gate_approval"):
        right_too_early(CheckedHarness(FakeHarness(WithModules())))


def test_adp_c_085_a_right_taken_away_or_on_an_entity_that_the_plan_adds_passes():
    """Beside a switch-on: what is taken away ends at once, and an entity that is new in this plan had no entry to lose."""
    off, on, more = _revisions()
    less = copy.deepcopy(on)
    _permission(less)["actions"].remove("update")
    for base, target in ((off, less), M.revisions("enable-new-entities")):
        h = CheckedHarness(FakeHarness(RoleCheck()))
        build = _compiled(base)
        assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
        _applied(h, build)
        change = _compiled(target, base)
        assert {"role.upsert", "module.enable"} <= {s["kind"] for s in change["steps"]}
        _applied(h, change)
