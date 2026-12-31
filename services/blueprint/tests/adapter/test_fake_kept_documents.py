"""ADP-C-083 (since 0.5.0, 5.6.6) on the test adapter: before it reports `keptDocuments`, an adapter keeps in its own
record which documents it counted, under the `auditId` of the run; without that record the run reports no number.

An adapter that lists 0.5.0 has to pass the first case itself, through the harness. The others run on `WithCertified`, a build of the
test adapter with the 0.5 pair in its lists that lets manufacturing through (module_build.py), whatever ADAPTER_HARNESS names."""
import json

import pytest

from adapter import testkit as t
from adapter.fake import FakeAdapter, HooksDisabled
from adapter.harness import FakeHarness
from conftest import CheckedHarness, optional
from module_build import (M, WithCertified, apply_call, compiled, gives_mapping, plan, revision, rollback_call, sample, send,
                          site_on)

@pytest.mark.usefixtures("module_steps")
def test_adp_c_083_any_adapter_names_the_documents_it_counted(h):
    documents_stay(h)


def test_adp_c_083_the_reference_passes_through_the_harness():
    documents_stay(CheckedHarness(FakeHarness(WithCertified())))


def documents_stay(h):
    """Two opportunities, and one that is won before the undo; nothing but the harness is asked."""
    none, crm = revision((), 1), revision(("crm",), 2)
    for bp in (none, crm):
        gives_mapping(h, bp)
    build = compiled(none)
    assert t.provision(h, site_class="sandbox", target=build["engineTarget"], blueprint_id=build["blueprint"]["id"])["ok"]
    assert apply_call(h, build)["result"]["status"] == "applied"
    art = compiled(crm, none)
    assert send(h, "plan", art)["ok"]
    optional(h.on_lock_held, lambda: [optional(h.open_document, "opportunity", *d) for d in (
        ("OPP-1", "open"), ("OPP-2", "open"), ("OPP-3", "open"), ("OPP-3", "won"))])
    h.fault("reconcile")
    resp = apply_call(h, art)
    assert resp["result"]["status"] == "compensated" and resp["result"]["keptDocuments"] == {"crm": 2}
    record = optional(h.kept_record, resp["auditId"])
    assert record == {"operationId": resp["result"]["operationId"], "documents": {"crm": ["OPP-1", "OPP-2"]}}
    assert "OPP-" not in json.dumps([resp, h.events(), h.audit_log(), t.export(h)])


ENABLE, NEW, DISABLE = "enable", "enable-new-entities", "disable"
HUDA = "Order of Huda"  # an id of the engine can hold a person's name


class NoSpace(WithCertified):
    broken = False

    def _write_kept(self, audit_id, record):
        if self.broken:
            raise OSError("no space left")
        super()._write_kept(audit_id, record)


def harness(name, applied=False):
    """A site on the revision before the sample, or on the one after it."""
    return site_on(M.revisions(name)[int(applied)], sample(name), NoSpace(), applied)


def opens(h, *documents):
    """People open these while the next run has its lock."""
    h.on_lock_held(lambda: [h.adapter.open_document("t_alpha", *d) for d in documents])


WORK = [("work_order", "WO-2", "in_process"), ("work_order", "WO-1", "not_started"), ("task", HUDA, "open"),
        ("work_order", "WO-3", "completed"), ("work_order", "WO-4", "draft")]  # the last two are not counted


def test_adp_c_083_the_adapter_can_name_the_documents_it_counted():
    art = sample(ENABLE)
    h = harness(ENABLE)
    h.adapter.open_document("t_alpha", "opportunity", "OPP-1", "open")  # of a module that this undo did not switch off
    before = t.export(h)["exportHash"]
    opens(h, *WORK)
    h.fault("reconcile")
    resp = apply_call(h, art)
    out = resp["result"]
    assert out["status"] == "compensated" and out["exportHash"] == before
    assert out["keptDocuments"] == {"manufacturing": 2, "projects": 1}
    record = h.adapter.kept_record(resp["auditId"])
    assert record == {"operationId": out["operationId"], "documents": {"manufacturing": ["WO-1", "WO-2"], "projects": [HUDA]}}
    # the ids stay inside: no response, no event, no line of the audit log
    seen = json.dumps([resp, h.events(), h.audit_log(), t.export(h), t.status(h)])
    assert not [i for i in ("WO-1", "WO-2", "WO-3", "WO-4", "OPP-1", HUDA) if i in seen]


def test_adp_c_083_a_replay_repeats_the_numbers_and_writes_no_second_record():
    art = sample(ENABLE)
    h = harness(ENABLE)
    opens(h, *WORK)
    h.fault("reconcile")
    planned = plan(h, art)
    inp = {"idempotencyKey": t.key(), "planToken": planned["planToken"], "approvals": t.approvals_for(planned, art)}
    first = send(h, "apply", art, **inp)
    h.adapter.open_document("t_alpha", "work_order", "WO-1", "completed")  # finished after the run
    again = send(h, "apply", art, **inp)
    assert again["replayed"] and again["result"] == first["result"] and again["result"]["keptDocuments"]["manufacturing"] == 2
    assert again["auditId"] != first["auditId"] and h.adapter.kept_record(again["auditId"]) is None
    assert h.adapter.kept_record(first["auditId"])["operationId"] == again["result"]["operationId"]


def test_adp_c_083_documents_on_an_entity_that_the_undo_quarantines_are_named_too():
    art = sample(NEW)
    h = harness(NEW)
    opens(h, ("task", "TASK-1", "open"))
    h.fault("reconcile")
    resp = apply_call(h, art)
    assert resp["result"]["keptDocuments"] == {"projects": 1}
    assert {"pointer": "/entities/timesheet", "state": "quarantined"} in t.export(h)["retained"]
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"projects": ["TASK-1"]}


def test_adp_c_083_without_the_record_the_run_gives_no_number_and_blocks_the_site():
    art = sample(ENABLE)
    h = harness(ENABLE)
    before = t.export(h)["exportHash"]
    opens(h, *WORK)
    h.fault("reconcile")
    h.adapter.broken = True
    resp = apply_call(h, art)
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
    assert t.status(h)["state"] == "recovery_required" and plan(h, art)["verdict"] == "rejected"


@pytest.mark.parametrize("documents", [[], [("work_order", "WO-3", "completed"), ("work_order", "WO-4", "draft")]])
def test_adp_c_083_nothing_unfinished_leaves_the_field_and_the_record_out(documents):
    art = sample(ENABLE)
    h = harness(ENABLE)
    h.adapter.broken = True  # there is nothing to write, so nothing can fail
    opens(h, *documents)
    h.fault("reconcile")
    resp = apply_call(h, art)
    assert resp["result"]["status"] == "compensated" and "keptDocuments" not in resp["result"]
    assert h.adapter.kept_record(resp["auditId"]) is None


def test_adp_c_083_only_a_module_that_this_undo_switched_off_is_counted():
    art = sample(ENABLE)
    h = harness(ENABLE)
    opens(h, ("work_order", "WO-1", "in_process"), ("task", "TASK-0", "open"))  # projects never came on: its step failed
    h.fault("execute", step_seq=2)
    resp = apply_call(h, art)
    assert resp["result"]["keptDocuments"] == {"manufacturing": 1}
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"manufacturing": ["WO-1"]}
    done = apply_call(h, art)  # and the next run, which passes, counts nothing
    assert done["result"]["status"] == "applied" and h.adapter.kept_record(done["auditId"]) is None


def test_adp_c_083_a_failed_rollback_that_had_switched_the_module_on_counts_too():
    art = sample(DISABLE)
    h = harness(DISABLE, applied=True)
    opens(h, ("work_order", "WO-1", "in_process"), ("task", "TASK-1", "open"))
    h.fault("reconcile")
    resp = rollback_call(h, art)
    assert resp["result"]["status"] == "compensated" and resp["result"]["keptDocuments"] == {"manufacturing": 1}
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"manufacturing": ["WO-1"]}


def test_adp_c_083_a_production_build_has_no_door_to_the_record():
    for call in (lambda a: a.kept_record("aud_000000000001"), lambda a: a.open_document("t_alpha", "opportunity", "OPP-1", "open")):
        with pytest.raises(HooksDisabled):
            call(FakeAdapter(test_hooks=False))
