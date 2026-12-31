"""ADP-C-083 (since 0.5.0, 5.6.6) on the test adapter: before it reports `keptDocuments`, an adapter keeps in its own
record which documents it counted, under the `auditId` of the run; without that record the run reports no number.

The test adapter lists no 0.5.0 yet, so `WithModules` lends it module steps (on and off only). What is under test, the
record and the count, is the test adapter's own code. Always runs on the test adapter, whatever ADAPTER_HARNESS names."""
import copy
import json
import sys
from pathlib import Path

import pytest

from adapter import testkit as t
from adapter.fake import SECTION_OF, FakeAdapter, HooksDisabled
from adapter.harness import FakeHarness
from conftest import CheckedHarness

sys.path += [str(Path(__file__).resolve().parents[1] / "compiler"), str(Path(__file__).resolve().parents[2] / "diff")]
import module_samples as M  # noqa: E402

ENABLE, NEW, DISABLE = ("v0-5-module-" + n for n in ("enable", "enable-new-entities", "disable"))
HUDA = "Order of Huda"  # an id of the engine can hold a person's name


class WithModules(FakeAdapter):
    broken = False

    def _check_contract_version(self, version):
        pass

    def _prechecks(self, op, inp, contract_version):
        pass

    def _judge(self, site, step, split=({}, set())):
        return ("gated", "storage_not_additive", step["ddlImpact"]) if step["kind"].startswith("module.") else super()._judge(site, step, split)

    def _exec(self, site, step):
        if not step["kind"].startswith("module."):
            return super()._exec(site, step)
        key, on = step["subject"]["id"], site.config.setdefault("modules", {})
        if step["kind"] == "module.enable":
            on[key] = copy.deepcopy(step["params"]["definition"])
        else:
            del on[key]
        if not on:
            del site.config["modules"]

    def _export(self, site, config=None):
        doc, on = super()._export(site, config), (config or site.config).get("modules")
        if on:
            doc["sections"]["modules"] = copy.deepcopy(on)
        return doc

    def _evaluate_pc(self, doc, retained, pc):
        if pc["pointer"] == "/modules":  # count_equals, over an object by module key (9.7)
            return len(doc["sections"].get("modules", {})) == pc["expected"]
        return super()._evaluate_pc(doc, retained, pc)

    def _write_kept(self, audit_id, record):
        if self.broken:
            raise OSError("no space left")
        super()._write_kept(audit_id, record)


def sample(name):
    return json.loads((t.EXAMPLES / f"compiled-artifact-{name}.json").read_text(encoding="utf-8"))


def harness(art, applied=None, modules=None):
    """A site on the revision before `art`, or on `applied` when `art` was applied to it."""
    h = CheckedHarness(FakeHarness(WithModules()))
    assert t.provision(h, site_class="sandbox", target=art["engineTarget"], blueprint_id=art["blueprint"]["id"])["ok"]
    site, before = h.adapter.sites["t_alpha"], {"artifactId": "art_" + "0" * 32, "revision": art["blueprint"]["base"]}
    site.history = [before, applied] if applied else [before]
    site.applied, site.applied_ids = copy.deepcopy(site.history[-1]), {a["artifactId"] for a in site.history}
    site.config["roles"] = [copy.deepcopy(s["params"]["definition"]) for s in art["inverse"]["steps"] if s["kind"] == "role.upsert"]
    if modules:
        site.config["modules"] = modules
    return h


def opens(h, *documents):
    """People open these while the next run has its lock."""
    h.on_lock_held(lambda: [h.adapter.open_document("t_alpha", *d) for d in documents])


WORK = [("manufacturing", "WO-2"), ("manufacturing", "WO-1"), ("projects", HUDA), ("manufacturing", "WO-3", True)]  # WO-3 is finished


def test_adp_c_083_the_adapter_can_name_the_documents_it_counted():
    art = sample(ENABLE)
    h = harness(art)
    h.adapter.open_document("t_alpha", "crm", "LEAD-1")  # of a module that this undo did not switch off
    before = t.export(h)["exportHash"]
    opens(h, *WORK)
    h.fault("reconcile")
    resp = t.apply_artifact(h, art)
    out = resp["result"]
    assert out["status"] == "compensated" and out["exportHash"] == before
    assert out["keptDocuments"] == {"manufacturing": 2, "projects": 1}
    record = h.adapter.kept_record(resp["auditId"])
    assert record == {"operationId": out["operationId"], "documents": {"manufacturing": ["WO-1", "WO-2"], "projects": [HUDA]}}
    # the ids stay inside: no response, no event, no line of the audit log
    seen = json.dumps([resp, h.events(), h.audit_log(), t.export(h), t.status(h)])
    assert not [i for i in ("WO-1", "WO-2", "WO-3", HUDA) if i in seen]


def test_adp_c_083_a_replay_repeats_the_numbers_and_writes_no_second_record():
    art = sample(ENABLE)
    h = harness(art)
    opens(h, *WORK)
    h.fault("reconcile")
    planned = t.plan(h, art)["result"]
    inp = {"idempotencyKey": t.key(), "artifact": art, "planToken": planned["planToken"], "approvals": t.approvals_for(planned, art)}
    first = h.call("apply", t.ctx(), inp)
    h.adapter.open_document("t_alpha", "manufacturing", "WO-1", True)  # finished after the run
    again = h.call("apply", t.ctx(), inp)
    assert again["replayed"] and again["result"] == first["result"] and again["result"]["keptDocuments"]["manufacturing"] == 2
    assert again["auditId"] != first["auditId"] and h.adapter.kept_record(again["auditId"]) is None
    assert h.adapter.kept_record(first["auditId"])["operationId"] == again["result"]["operationId"]


def test_adp_c_083_documents_on_an_entity_that_the_undo_quarantines_are_named_too():
    art = sample(NEW)
    h, base = harness(art), M.revisions(NEW.removeprefix("v0-5-module-"))[0]
    h.adapter.sites["t_alpha"].config.update({s: base.get(s, []) for s in SECTION_OF.values()})  # its steps name what is there
    opens(h, ("projects", "TS-1"))
    h.fault("reconcile")
    resp = t.apply_artifact(h, art)
    assert resp["result"]["keptDocuments"] == {"projects": 1}
    assert {"pointer": "/entities/timesheet", "state": "quarantined"} in t.export(h)["retained"]
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"projects": ["TS-1"]}


def test_adp_c_083_without_the_record_the_run_gives_no_number_and_blocks_the_site():
    art = sample(ENABLE)
    h = harness(art)
    before = t.export(h)["exportHash"]
    opens(h, *WORK)
    h.fault("reconcile")
    h.adapter.broken = True
    resp = t.apply_artifact(h, art)
    out = resp["result"]
    assert out["status"] == "recovery_required" and "keptDocuments" not in out
    assert out["error"]["code"] == "recovery_required" and out["stages"][-1] == {"stage": "compensate", "status": "failed"}
    assert h.adapter.kept_record(resp["auditId"]) is None
    assert [e["type"] for e in h.events()] == ["blueprint.apply_failed"]
    # the undo ran to its end first, and nothing was lost
    assert t.export(h)["exportHash"] == before and [s["status"] for s in out["steps"]] == ["compensated", "compensated"]
    assert set(h.adapter.sites["t_alpha"].documents) == {d[:2] for d in WORK}
    # blocked until a person has looked, also once the record could be written again
    h.adapter.broken = False
    assert t.status(h)["state"] == "recovery_required" and t.plan(h, art)["result"]["verdict"] == "rejected"


@pytest.mark.parametrize("documents", [[], [("manufacturing", "WO-3", True)]])
def test_adp_c_083_nothing_unfinished_leaves_the_field_and_the_record_out(documents):
    art = sample(ENABLE)
    h = harness(art)
    h.adapter.broken = True  # there is nothing to write, so nothing can fail
    opens(h, *documents)
    h.fault("reconcile")
    resp = t.apply_artifact(h, art)
    assert resp["result"]["status"] == "compensated" and "keptDocuments" not in resp["result"]
    assert h.adapter.kept_record(resp["auditId"]) is None


def test_adp_c_083_only_a_module_that_this_undo_switched_off_is_counted():
    art = sample(ENABLE)
    h = harness(art)
    opens(h, ("manufacturing", "WO-1"), ("projects", "TASK-0"))  # projects never came on: its step failed
    h.fault("execute", step_seq=2)
    resp = t.apply_artifact(h, art)
    assert resp["result"]["keptDocuments"] == {"manufacturing": 1}
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"manufacturing": ["WO-1"]}
    done = t.apply_artifact(h, art)  # and the next run, which passes, counts nothing
    assert done["result"]["status"] == "applied" and h.adapter.kept_record(done["auditId"]) is None


def test_adp_c_083_a_failed_rollback_that_had_switched_the_module_on_counts_too():
    art = sample(DISABLE)
    other = {"projects": {"component": "projects.core"}}  # any other module that is on, for the count of the post-condition
    h = harness(art, {"artifactId": art["artifactId"], "revision": art["blueprint"]["target"]}, other)
    opens(h, ("manufacturing", "WO-1"), ("projects", "TASK-1"))
    h.fault("reconcile")
    resp = t.rollback(h, art, approvals={"rollbackApproved": t.ulid(), "gateApproved": t.ulid()})
    assert resp["result"]["status"] == "compensated" and resp["result"]["keptDocuments"] == {"manufacturing": 1}
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"manufacturing": ["WO-1"]}


def test_adp_c_083_a_production_build_has_no_door_to_the_record():
    for call in (lambda a: a.kept_record("aud_000000000001"), lambda a: a.open_document("t_alpha", "crm", "LEAD-1")):
        with pytest.raises(HooksDisabled):
            call(FakeAdapter(test_hooks=False))
