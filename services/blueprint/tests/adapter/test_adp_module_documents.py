"""The document part of ADP-C-081 (since 0.5.0, engine-adapter.md 5.6.6): which unfinished documents block a switch-off, which are
only counted, and that the undo of a failed run asks neither. And the billing of `projects`, which cannot go off while there are
unbilled hours (Q-1038).

On `WithCertified` (module_build.py), whatever ADAPTER_HARNESS names. Synthetic data only."""
import copy
import functools

import pytest

from adapter import testkit as t
from adapter.fake_documents import MODULE_OF
from conftest import assert_no_effect
from module_build import M, WithCertified, apply, apply_call, plan, reasons, rollback, rollback_call, send, site_on

IN_USE, GATED = ("blocked", "subject_in_use"), ("gated", "storage_not_additive")
WORK_ORDER, TASK = ("work_order", "not_started"), ("task", "working")
WITHOUT = {"manufacturing": (), "projects": (), "crm": (), "marketing": ("crm",)}  # what stays on when this one goes off


def sheet(*hours, status="submitted"):
    """Each hour as (billable, what its invoice is): True is a submitted invoice, False none."""
    return "timesheet", status, [{"billable": billable, "invoice": {True: "submitted", False: None}.get(on, on)} for billable, on in hours]


@functools.lru_cache(maxsize=None)
def _switched(frm, to, bills):
    base, target = M._with(frm, 1), M._with(to, 2)
    for bp in (base, target):
        if bills and "projects" in bp.get("modules", {}):
            # the example has no invoicing component; a module step may only name one that is on the site
            bp["modules"]["projects"]["timesheets"].update(billable=True, invoicingComponent="core.customer")
    art = M.between(base, target, valid=False)
    if bills:
        for part in (art, art["inverse"]):
            part["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)  # 9.5, as the compiler sets them
    return base, target, t.seal(art)


def switched(frm, to, bills=False):
    """(base revision, target revision, artifact) of a change from one set of modules to another."""
    return copy.deepcopy(_switched(tuple(frm), tuple(to), bills))


def opens(h, *documents, prefix="DOC"):
    for n, (kind, status, *hours) in enumerate(documents, 1):
        h.adapter.open_document("t_alpha", kind, f"{prefix}-{n}", status, *hours)


def off_and_on(module, bills=True):
    """(a site that has the module on, the artifact that switches it off), (a site without it, the artifact that switches it on)."""
    rest = WITHOUT[module]
    base, _, off = switched((*rest, module), rest, bills)
    without, _, on = switched(rest, (*rest, module), bills)
    return (site_on(base, off), off), (site_on(without, on), on)


# ------------------------------------------------------------------ which documents
@pytest.mark.parametrize("document,blocks,counted", [
    (WORK_ORDER, True, True),  # submitted, and nobody has started it
    (("work_order", "in_process"), True, True),
    *((("work_order", s), False, False) for s in ("draft", "completed", "stopped", "closed", "cancelled")),
    (sheet((True, False)), True, True),
    (sheet((True, False), status="draft"), True, True),
    (sheet((True, True), (True, False), (True, False)), True, True),  # one timesheet is one document
    (sheet((True, True)), False, False),
    (sheet((False, False), (True, True)), False, False),  # hours that nobody bills block nothing
    (sheet((True, False), status="cancelled"), False, False),
    (sheet((True, "draft")), True, True),  # an invoice that nobody has sent out yet bills nothing
    (sheet((True, "cancelled")), True, True),
    (sheet((True, True), (True, "draft")), True, True),
    (sheet((False, "draft")), False, False),
    (sheet((True, "a word nobody knows")), True, True),
    (("timesheet", "submitted", None), True, True),  # hours that the adapter cannot read
    (("timesheet", "cancelled", None), False, False),
    (sheet(), False, False),
    *((("task", s), False, True) for s in ("open", "working", "pending_review")),
    *((("task", s), False, False) for s in ("completed", "cancelled")),
    (("opportunity", "open"), False, True), (("opportunity", "won"), False, False), (("opportunity", "lost"), False, False),
    (("send", "approved"), False, True), (("send", "sent"), False, False), (("send", "draft"), False, False),
], ids=str)
def test_adp_c_081_what_blocks_a_switch_off_and_what_is_only_counted(document, blocks, counted):
    module = MODULE_OF[document[0]]
    (h, off), (h2, on) = off_and_on(module)
    opens(h, document)
    assert reasons(h, off) == [IN_USE if blocks else GATED]
    assert send(h, "preview", off)["result"]["verdict"] == ("rejected" if blocks else "needs_gate_approval")
    h2.on_lock_held(lambda: opens(h2, document))
    h2.fault("reconcile")
    out = apply(h2, on)
    assert out["status"] == "compensated" and out.get("keptDocuments") == ({module: 1} if counted else None)


def test_adp_c_081_hours_count_only_while_the_module_bills_them():
    (h, off), (h2, on) = off_and_on("projects", bills=False)
    unbilled = sheet((True, False))
    opens(h, unbilled)
    assert reasons(h, off) == [GATED]
    h2.on_lock_held(lambda: opens(h2, unbilled, TASK))
    h2.fault("reconcile")
    assert apply(h2, on)["keptDocuments"] == {"projects": 1}


def test_adp_c_081_only_the_module_of_the_document_is_held():
    """Two modules go off in one plan: the step of the other one is not blocked, and yet nothing happens (5.3)."""
    base, _, off = switched(("manufacturing", "projects"), ())
    h = site_on(base, off)
    opens(h, WORK_ORDER)
    before = t.snapshot(h)
    assert reasons(h, off) == [IN_USE, GATED] and plan(h, off)["verdict"] == "rejected"
    assert_no_effect(h, "t_alpha", before, 0)
    base, _, off = switched(("manufacturing", "projects"), ("manufacturing",))
    h = site_on(base, off)
    opens(h, WORK_ORDER)
    assert reasons(h, off) == [GATED] and apply(h, off)["status"] == "applied"


# ------------------------------------------------------------------ apply and rollback
def _refused(out):
    return out["status"], out["error"]["code"], out["error"]["details"].get("reasonCode")


def test_adp_c_081_a_switch_off_waits_until_the_work_is_finished():
    (h, off), _ = off_and_on("manufacturing")
    planned = plan(h, off)
    opens(h, WORK_ORDER)  # after the plan: `inspect` asks again
    before, events = t.snapshot(h), len(h.events())
    r = send(h, "apply", off, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, off))
    assert _refused(r["result"]) == ("rejected", "plan_rejected", "subject_in_use")
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])
    opens(h, ("work_order", "completed"))
    assert apply(h, off)["status"] == "applied"


def test_adp_c_081_the_rollback_of_a_switch_on_waits_too():
    """5.7: a rollback runs `plan` on the inverse, which switches the module off."""
    base, _, on = switched((), ("manufacturing",))
    h = site_on(base, on)
    before = t.export(h)["exportHash"]
    assert apply(h, on)["status"] == "applied"
    opens(h, WORK_ORDER)
    assert reasons(h, on["inverse"]) == [IN_USE]
    out = rollback(h, on)
    assert _refused(out) == ("rejected", "plan_rejected", "subject_in_use") and "keptDocuments" not in out
    opens(h, ("work_order", "stopped"))
    assert rollback(h, on)["status"] == "applied" and t.export(h)["exportHash"] == before


@pytest.mark.parametrize("how", ["apply", "rollback"])
def test_adp_c_081_work_that_somebody_opens_while_the_run_goes_stops_the_switch_off(how):
    """9.4 item 8: the refusals hold for the forward part of a run as well, and the run is undone to its end."""
    frm, to = (("manufacturing", "projects"), ()) if how == "apply" else ((), ("manufacturing", "projects"))
    base, _, art = switched(frm, to)
    h = site_on(base, art)
    if how == "rollback":
        assert apply(h, art)["status"] == "applied"
    before = t.export(h)["exportHash"]
    h.on_lock_held(lambda: opens(h, WORK_ORDER))
    out = apply(h, art) if how == "apply" else rollback(h, art)
    assert _refused(out) == ("compensated", "plan_rejected", "subject_in_use") and out["error"]["stage"] == "execute"
    assert [s["status"] for s in out["steps"]] == ["failed", "not_run"] and "keptDocuments" not in out
    assert t.export(h)["exportHash"] == before and t.status(h)["state"] == "ready"


# ------------------------------------------------------------------ the billing of `projects` goes off, and the module stays on
UNBILLED = sheet((True, False))
WAYS = {"not billable": lambda n: n["timesheets"].update(billable=False),
        "nor a component": lambda n: (n["timesheets"].pop("billable"), n["timesheets"].pop("invoicingComponent")),
        "no hours at all": lambda n: n.update(timesheets={"enabled": False}),
        "no block": lambda n: n.pop("timesheets")}


def _billing(way="not billable", on=False, adapter=None):
    """(site, artifact): `projects` stops billing hours, or starts with `on`. By hand, as the example has no certified component for it."""
    base, target = M._with(("projects",), 1), M._with(("projects",), 2)
    for bp in (base, target):
        bp["modules"]["projects"]["timesheets"].update(billable=True, invoicingComponent="core.customer")
    WAYS[way]((base if on else target)["modules"]["projects"])
    art = M.between(base, target, valid=False)
    for part in (art, art["inverse"]):
        part["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
    assert [s["kind"] for s in art["steps"]] == ["module.configure"]
    return site_on(base, t.seal(art), adapter), art


@pytest.mark.parametrize("way", WAYS)
def test_adp_c_081_billing_does_not_go_off_while_hours_are_unbilled(way):
    h, art = _billing(way)
    opens(h, UNBILLED)
    before, events = t.snapshot(h), len(h.events())
    assert reasons(h, art) == [IN_USE] and _refused(apply(h, art)) == ("rejected", "plan_rejected", "subject_in_use")
    assert_no_effect(h, "t_alpha", before, events, ["blueprint.apply_failed"])


@pytest.mark.parametrize("document", [sheet((True, "draft")), sheet((True, "cancelled")), ("timesheet", "draft", None)], ids=str)
def test_adp_c_081_billing_stays_on_while_the_invoice_is_a_draft_or_cancelled_or_nobody_can_count(document):
    h, art = _billing()
    opens(h, document)
    before = t.snapshot(h)
    assert reasons(h, art) == [IN_USE] and _refused(apply(h, art)) == ("rejected", "plan_rejected", "subject_in_use")
    assert t.snapshot(h) == before


@pytest.mark.parametrize("document", [sheet((True, True)), sheet((False, False)), sheet((True, False), status="cancelled"), sheet(), TASK, WORK_ORDER], ids=str)
def test_adp_c_081_billed_hours_and_hours_marked_as_not_billable_let_billing_go_off(document):
    h, art = _billing()
    opens(h, UNBILLED)
    assert reasons(h, art) == [IN_USE]
    opens(h, document) if document[0] == "timesheet" else (opens(h, sheet((True, True))), opens(h, document, prefix="MORE"))
    assert reasons(h, art) == [GATED] and apply(h, art)["status"] == "applied"


def test_adp_c_081_unbilled_hours_stop_no_other_setting():
    base, target = M._with(("projects",), 1), M._with(("projects",), 2)
    for bp in (base, target):
        bp["modules"]["projects"]["timesheets"].update(billable=True, invoicingComponent="core.customer")
    target["modules"]["projects"]["taskStatuses"][0]["labels"]["en"] = "Later"
    art = M.between(base, target, valid=False)
    for part in (art, art["inverse"]):
        part["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
    h = site_on(base, t.seal(art))
    opens(h, UNBILLED)
    assert reasons(h, art) == [GATED]
    h, art = _billing(on=True)
    opens(h, UNBILLED)
    assert reasons(h, art) == [GATED]  # nor that billing comes on


def test_adp_c_081_the_rollback_of_billing_on_waits_for_the_hours_too():
    h, art = _billing(on=True)
    before = t.export(h)["exportHash"]
    assert apply(h, art)["status"] == "applied"
    opens(h, UNBILLED)
    assert reasons(h, art["inverse"]) == [IN_USE]
    assert _refused(rollback(h, art)) == ("rejected", "plan_rejected", "subject_in_use")
    opens(h, sheet((True, True)))
    assert rollback(h, art)["status"] == "applied" and t.export(h)["exportHash"] == before


def test_adp_c_081_the_undo_of_a_failed_billing_on_runs_to_its_end():
    h, art = _billing(on=True)
    before = t.export(h)["exportHash"]
    h.on_lock_held(lambda: opens(h, UNBILLED))
    h.fault("reconcile")
    out = apply(h, art)
    assert out["status"] == "compensated" and out["exportHash"] == before == t.export(h)["exportHash"]


def test_adp_c_081_hours_that_somebody_books_while_the_run_goes_keep_billing_on():
    h, art = _billing()
    before = t.export(h)["exportHash"]
    h.on_lock_held(lambda: opens(h, UNBILLED))
    out = apply(h, art)
    assert _refused(out) == ("compensated", "plan_rejected", "subject_in_use") and out["error"]["stage"] == "execute"
    assert t.export(h)["exportHash"] == before


# ------------------------------------------------------------------ the undo of a failed run
def _everything(h, prefix="NEW"):
    opens(h, WORK_ORDER, ("work_order", "draft"), sheet((True, False)), TASK, prefix=prefix)


@pytest.mark.parametrize("stage", ["execute", "reconcile"])
def test_adp_c_081_work_that_blocks_a_plan_does_not_stop_the_undo_of_a_failed_run(stage):
    """The work order and the unbilled hours would refuse a `module.disable`; the undo runs to its end, keeps and counts them."""
    base, _, on = switched((), ("manufacturing", "projects"), bills=True)
    h = site_on(base, on)
    before = t.export(h)["exportHash"]
    h.on_lock_held(lambda: _everything(h))
    h.fault(stage, step_seq=2 if stage == "execute" else None)
    out = apply(h, on)
    assert out["status"] == "compensated" and out["exportHash"] == before == t.export(h)["exportHash"]
    assert out["keptDocuments"] == ({"manufacturing": 1, "projects": 2} if stage == "reconcile" else {"manufacturing": 1})
    assert len(h.adapter.sites["t_alpha"].documents) == 4 and t.status(h)["state"] == "ready"
    assert apply(h, on)["status"] == "applied"  # the site is free, and the work goes on where it was


def test_adp_c_081_the_undo_of_a_failed_rollback_runs_past_open_work_too():
    base, target, off = switched(("manufacturing", "projects"), ("projects",), bills=True)
    h = site_on(target, off, applied=True)
    before = t.export(h)["exportHash"]
    h.on_lock_held(lambda: _everything(h))
    h.fault("reconcile")
    out = rollback(h, off)  # it switches manufacturing on, fails, and switches it off again; projects stays on
    assert out["status"] == "compensated" and out["keptDocuments"] == {"manufacturing": 1}
    assert t.export(h)["exportHash"] == before


def test_adp_c_081_a_first_build_that_fails_counts_what_stays():
    """5.6.2: no stored inverse. The modules go off from the journal, and the hours were billed by the module as the run had it."""
    base, _, on = switched((), ("manufacturing", "projects"), bills=True)
    on["inverse"], on["blueprint"]["base"], on["blueprint"]["diffHash"] = None, None, None
    h = site_on(base, on)
    h.adapter.sites["t_alpha"].applied = None
    h.on_lock_held(lambda: _everything(h))
    h.fault("reconcile")
    out = apply(h, t.seal(on))
    assert out["status"] == "compensated" and out["keptDocuments"] == {"manufacturing": 1, "projects": 2}


def test_adp_c_081_an_undo_that_leaves_the_module_on_counts_nothing():
    base, _, off = switched(("crm", "projects"), ())
    h = site_on(base, off)
    opens(h, ("opportunity", "open"), TASK)
    h.fault("reconcile")
    resp = apply_call(h, off)
    assert resp["result"]["status"] == "compensated" and "keptDocuments" not in resp["result"]
    assert h.adapter.kept_record(resp["auditId"]) is None


def test_adp_c_081_a_document_of_a_kind_nobody_knows_cannot_be_opened():
    h = site_on(*switched((), ("crm",))[::2])
    with pytest.raises(ValueError):
        h.adapter.open_document("t_alpha", "invoice", "X-1", "draft")


# ------------------------------------------------------------------ what stays when the run ends `applied`
class Between(WithCertified):
    """People go on working: `then` runs right after a module step of the run did, so after the last look before it."""
    then = None

    def _exec(self, site, step):
        super()._exec(site, step)
        if self.then and site is self.sites["t_alpha"] and step["kind"].startswith("module."):
            now, self.then = self.then, None
            now()


ONLY_COUNTED = [("projects", TASK, ("task", "completed")), ("crm", ("opportunity", "open"), ("opportunity", "won")),
                ("marketing", ("send", "approved"), ("send", "sent"))]


@pytest.mark.parametrize("module,stays,done", ONLY_COUNTED, ids=[m for m, *_ in ONLY_COUNTED])
@pytest.mark.parametrize("how", ["apply", "rollback"])
def test_adp_c_083_a_run_that_switches_a_module_off_says_what_stays_in_it(how, module, stays, done):
    """A switch-off by a plan, and by the rollback of a switch-on. An approved send that has not gone out needs a new approval."""
    (h, art), (h2, on) = off_and_on(module)
    if how == "rollback":
        h, art = h2, on
        assert apply(h, on)["status"] == "applied"
    opens(h, stays, done)
    resp = (apply_call if how == "apply" else rollback_call)(h, art)
    assert (resp["result"]["status"], resp["result"]["keptDocuments"]) == ("applied", {module: 1})
    assert h.adapter.kept_record(resp["auditId"]) == {"operationId": resp["result"]["operationId"], "documents": {module: ["DOC-1"]}}


@pytest.mark.parametrize("module,stays,done", ONLY_COUNTED, ids=[m for m, *_ in ONLY_COUNTED])
def test_adp_c_083_a_run_that_switches_a_module_off_with_nothing_open_says_nothing(module, stays, done):
    (h, off), (h2, on) = off_and_on(module)
    opens(h, done)
    opens(h2, stays)
    for resp in (apply_call(h, off), apply_call(h2, on)):  # the second run switches it on, and the work goes on
        assert resp["result"]["status"] == "applied" and "keptDocuments" not in resp["result"]


def test_adp_c_083_work_opened_after_the_last_look_before_the_switch_off_is_counted():
    base, _, off = switched(("manufacturing", "projects"), (), bills=True)
    h = site_on(base, off, Between())
    h.adapter.then = lambda: opens(h, WORK_ORDER)
    out = apply(h, off)
    assert out["status"] == "applied" and out["keptDocuments"] == {"manufacturing": 1}


@pytest.mark.parametrize("how", ["apply", "rollback"])
def test_adp_c_083_hours_booked_after_the_last_look_before_the_billing_went_off_are_counted(how):
    """`projects` stays on, so its tasks are not counted: only the timesheets whose hours nobody bills any more."""
    h, art = _billing(on=how == "rollback", adapter=Between())
    if how == "rollback":
        assert apply(h, art)["status"] == "applied"
    h.adapter.then = lambda: opens(h, UNBILLED, TASK, sheet((True, True)), sheet((False, False)))
    resp = (apply_call if how == "apply" else rollback_call)(h, art)
    assert (resp["result"]["status"], resp["result"]["keptDocuments"]) == ("applied", {"projects": 1})
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"projects": ["DOC-1"]}


def test_adp_c_083_the_undo_of_a_failed_billing_on_counts_the_hours_booked_in_between():
    h, art = _billing(on=True)
    h.on_lock_held(lambda: opens(h, UNBILLED, TASK))
    h.fault("reconcile")
    resp = apply_call(h, art)
    assert (resp["result"]["status"], resp["result"]["keptDocuments"]) == ("compensated", {"projects": 1})
    assert h.adapter.kept_record(resp["auditId"])["documents"] == {"projects": ["DOC-1"]}


def test_adp_c_083_a_switch_off_that_a_person_has_to_finish_says_what_stays_too():
    (h, off), _ = off_and_on("crm")
    opens(h, ("opportunity", "open"))
    h.fault("finalize")
    out = apply(h, off)
    assert out["status"] == "recovery_required" and out["keptDocuments"] == {"crm": 1}


@pytest.mark.parametrize("how", ["apply", "rollback"])
def test_adp_c_083_a_switch_off_whose_record_cannot_be_written_does_not_stand(how):
    """No number without the record: the run undoes itself, the module is on again, and it can be tried again."""
    class NoSpace(WithCertified):
        broken = True

        def _write_kept(self, audit_id, record):
            if self.broken:
                raise OSError("no space left")
            super()._write_kept(audit_id, record)
    frm, to = (("crm",), ()) if how == "apply" else ((), ("crm",))
    base, _, art = switched(frm, to)
    h = site_on(base, art, NoSpace())
    if how == "rollback":
        assert apply(h, art)["status"] == "applied"
    before = t.export(h)["exportHash"]
    opens(h, ("opportunity", "open"))
    call = apply_call if how == "apply" else rollback_call
    out = call(h, art)["result"]
    assert (out["status"], out["error"]["code"], out["error"]["stage"]) == ("compensated", "engine_unavailable", "reconcile")
    assert "keptDocuments" not in out and t.export(h)["exportHash"] == before and t.status(h)["state"] == "ready"
    h.adapter.broken = False
    assert call(h, art)["result"]["keptDocuments"] == {"crm": 1}


# ------------------------------------------------------------------ a role that somebody got in between
def test_adp_c_081_a_role_that_somebody_got_while_the_run_goes_is_not_disabled():
    """The same last look as for documents, right before the step."""
    base, target = M._with((), 1), M._with((), 2)
    extra = copy.deepcopy(base["roles"][1])
    extra.update(id="helper")
    base["roles"].append(extra)
    art = M.between(base, target)
    assert [s["kind"] for s in art["steps"]] == ["role.disable"]
    h = site_on(base, art)
    before = t.export(h)["exportHash"]
    member = {"memberRef": "m_aaaaaaaa", "roleIds": ["helper"], "status": "active"}
    h.on_lock_held(lambda: h.adapter.sites["t_alpha"].members.update({"m_aaaaaaaa": member}))
    out = apply(h, art)
    assert _refused(out) == ("compensated", "plan_rejected", "subject_in_use") and out["error"]["stage"] == "execute"
    assert t.export(h)["exportHash"] == before
