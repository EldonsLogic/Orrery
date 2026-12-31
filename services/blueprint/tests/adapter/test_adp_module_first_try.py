"""ADP-C-088 (since 0.5.0, engine-adapter.md 5.6): a module whose first switch-on was undone may come on with corrected settings, and
only when nothing on the site can hold what the settings of the undone tries meant. Else the restore rule holds: as it was.

The compiler makes the artifacts; the cases run on `WithCertified` (module_build.py). Synthetic data only."""
import copy

import pytest

from adapter import testkit as t
from adapter.fake import FakeAdapter
from module_build import M, apply, compiled, judged, next_plan, plan, revision, rollback, send, through

CONFLICT = "definition_conflict"


def _corrected(on, key, number=2):
    """The same revision with one setting mended."""
    out = copy.deepcopy(on)
    out["meta"]["revision"] = number
    node = out["modules"][key]
    if key == "crm":
        node["pipeline"]["stages"][0]["probabilityPercent"] = 25
        node["lostReasons"].append({"id": "timing", "labels": {"ar": "التوقيت", "en": "Timing"}})
    elif key == "projects":
        node["taskStatuses"][0]["labels"]["en"] = "Open"
    elif key == "manufacturing":
        node["bom"] = {**node.get("bom", {}), "multiLevel": not node.get("bom", {}).get("multiLevel", False)}
    else:
        node["leadSources" if "leadSources" in node else "segments"].pop()
    return out


def _undone(key="crm", frm=(), stage="reconcile", adapter=None):
    """(site on revision 1 on which the first switch-on failed and was undone, revision 1, the revision that failed, its artifact)."""
    off, on = revision(frm, 1), revision((*frm, key), 2)
    for other in frm:  # as it was: a new link to what `key` brings could not be undone, and stands in no plan with a switch-on
        on["modules"][other] = copy.deepcopy(off["modules"][other])
    h, _ = through(off, adapter=adapter)
    art = next_plan(h, off, on)
    h.fault(stage, step_seq=None)
    assert apply(h, art)["status"] == "compensated"
    return h, off, on, art


def _blocked(h, art, key="crm"):
    assert judged(h, art) == {("module.enable", "/modules/" + key): CONFLICT}
    before = t.snapshot(h)
    assert apply(h, art)["status"] == "rejected" and t.snapshot(h) == before


@pytest.mark.parametrize("key", ["crm", "projects"])
@pytest.mark.parametrize("build", [None, FakeAdapter])
def test_adp_c_088_a_first_switch_on_that_was_undone_comes_on_with_corrected_settings(key, build):
    h, off, on, _ = _undone(key, adapter=build and build())
    before = t.export(h)["export"]
    mended = _corrected(on, key)
    art = next_plan(h, off, mended)
    assert judged(h, art) == {} and apply(h, art)["status"] == "applied"
    held = t.export(h)["export"]["sections"]["modules"][key]
    assert held == {k: v for k, v in mended["modules"][key].items() if k != "provenance"}
    assert rollback(h, art)["status"] == "applied" and t.export(h)["export"] == before


def test_adp_c_088_and_again_after_a_second_try_that_was_undone():
    h, off, on, _ = _undone()
    second = next_plan(h, off, _corrected(on, "crm"))
    h.fault("reconcile")
    assert apply(h, second)["status"] == "compensated"
    third = _corrected(on, "crm")
    third["modules"]["crm"]["leadSources"].pop()
    assert apply(h, next_plan(h, off, third))["status"] == "applied"


def test_adp_c_088_a_run_that_failed_before_the_switch_on_changes_nothing():
    """The module step never ran in the second run: what the first one left still counts, and the first try is still one."""
    h, off, on, _ = _undone()
    second = next_plan(h, off, _corrected(on, "crm"))
    h.fault("execute", step_seq=1)
    assert apply(h, second)["status"] == "compensated"
    h.adapter.open_document("t_alpha", "opportunity", "d1", "lost")
    _blocked(h, second)


def test_adp_c_088_after_a_finished_run_the_module_comes_back_as_it_was():
    h, off, on, art = _undone()
    assert apply(h, art)["status"] == rollback(h, art)["status"] == "applied"
    _blocked(h, next_plan(h, off, _corrected(on, "crm")))
    h.adapter.use_mapping(M.mapping_for(on), 2)
    h.fault("reconcile")  # one more run that is undone does not make it a first try again
    assert apply(h, art)["status"] == "compensated"
    _blocked(h, next_plan(h, off, _corrected(on, "crm")))


def test_adp_c_088_a_try_whose_undo_did_not_end_proves_nothing():
    off, on = revision((), 1), revision(("crm",), 2)
    h, _ = through(off)
    art = next_plan(h, off, on)
    h.fault("reconcile", during_compensation=True)
    assert apply(h, art)["status"] == "recovery_required"
    site = h.adapter.sites["t_alpha"]  # a person puts the site back on its base
    site.retained["/modules/crm"] = {"state": "disabled", "definition": site.config["modules"].pop("crm")}
    h.set_site_state("t_alpha", "ready")
    _blocked(h, next_plan(h, off, _corrected(on, "crm")))


@pytest.mark.parametrize("key,kind,status", [("crm", "opportunity", "open"), ("crm", "opportunity", "lost"), ("projects", "task", "completed"),
                                             ("projects", "timesheet", "cancelled")])
def test_adp_c_088_a_document_in_any_state_keeps_the_settings_as_they_were(key, kind, status):
    h, off, on, art = _undone(key)
    h.open_document(kind, "d1", status)
    _blocked(h, next_plan(h, off, _corrected(on, key)), key)
    h.adapter.use_mapping(M.mapping_for(on), 2)
    assert judged(h, art) == {}  # as it was, it comes on


@pytest.mark.parametrize("value,free", [(["x", {"stage": "proposal"}], False), ("proposal", False), ("price", False), ("visit", False), ("something else", True)])
def test_adp_c_088_a_stored_value_that_a_setting_defines_keeps_the_settings_as_they_were(value, free):
    h, off, on, _ = _undone()
    field = next(e for e in off["entities"] if e["id"] == "opportunity")["fields"][0]["id"]
    h.data_probe(f"/entities/opportunity/fields/{field}", value)
    art = next_plan(h, off, _corrected(on, "crm"))
    assert judged(h, art) == {} if free else _blocked(h, art) is None


def test_adp_c_088_such_a_value_counts_on_every_entity():
    """5.6: no record on the site. A customer can name a lead source of the undone try as well as an enquiry can."""
    h, off, on, _ = _undone()
    other = next(e for e in off["entities"] if e["id"] not in on["modules"]["crm"]["entities"].values())
    h.data_probe(f"/entities/{other['id']}/fields/{other['fields'][0]['id']}", "price")
    _blocked(h, next_plan(h, off, _corrected(on, "crm")))


def test_adp_c_088_a_change_of_a_module_that_is_not_on_is_missing_it():
    """Only a switch-on may mend the settings."""
    h, off, on, _ = _undone()
    art = compiled(_corrected(on, "crm", 3), on)
    art["blueprint"]["base"] = art["inverse"]["blueprint"]["target"] = t.status(h)["applied"]["revision"]
    assert art["steps"][0]["kind"] == "module.configure" and judged(h, t.seal(art)) == {("module.configure", "/modules/crm"): "subject_missing"}


def test_adp_c_088_a_value_of_any_earlier_try_counts():
    h, off, on, art = _undone()
    art["steps"][0]["params"]["definition"]["lostReasons"].clear()  # the adapter keeps a copy of its own
    second = _corrected(on, "crm")
    second["modules"]["crm"]["lostReasons"].pop(0)
    h.fault("reconcile")
    assert apply(h, next_plan(h, off, second))["status"] == "compensated"
    third = copy.deepcopy(on)
    third["modules"]["crm"]["lostReasons"] = [{"id": "other", "labels": {"ar": "آخر", "en": "Other"}}]
    art = next_plan(h, off, third)
    assert judged(h, art) == {}
    field = next(e for e in off["entities"] if e["id"] == "opportunity")["fields"][0]["id"]
    h.data_probe(f"/entities/opportunity/fields/{field}", "price")  # only the first try had this reason
    _blocked(h, art)


def test_adp_c_088_it_is_looked_at_again_when_the_run_begins():
    h, off, on, _ = _undone()
    art = next_plan(h, off, _corrected(on, "crm"))
    planned = plan(h, art)
    h.open_document("opportunity", "d1", "open")
    out = send(h, "apply", art, idempotencyKey=t.key(), planToken=planned["planToken"], approvals=t.approvals_for(planned, art))["result"]
    assert out["status"] == "rejected" and out["error"]["details"]["reasonCode"] == CONFLICT


@pytest.mark.parametrize("key,frm", [("marketing", ("crm",)), ("manufacturing", ())])
def test_adp_c_088_marketing_and_what_a_certified_component_writes_keep_the_old_rule(key, frm):
    h, off, on, _ = _undone(key, frm)
    _blocked(h, next_plan(h, off, _corrected(on, key)), key)


def _billing(art):
    """The same artifact with hours that are billed: by hand, because the example has no certified component for them."""
    for part in (art, art["inverse"]):
        part["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
        part["steps"][0]["params"]["definition"]["timesheets"].update(billable=True, invoicingComponent="core.customer")
    return t.seal(art)


@pytest.mark.parametrize("first,then", [(True, False), (False, True)], ids=["the undone try", "the corrected one"])
def test_adp_c_088_projects_that_bill_hours_keep_the_old_rule_on_either_side(first, then):
    off, on = revision((), 1), revision(("projects",), 2)
    h, _ = through(off)
    art = next_plan(h, off, on)
    h.fault("reconcile")
    assert apply(h, _billing(art) if first else art)["status"] == "compensated"
    again = next_plan(h, off, _corrected(on, "projects"))
    _blocked(h, _billing(again) if then else again, "projects")


def test_adp_c_088_only_the_module_node_may_differ():
    """What the mapping says of the module and its entries has to be what the undone run built on."""
    h, off, on, _ = _undone()
    mended = _corrected(on, "crm")
    now = M.mapping_for(mended)
    next(e for e in now["entities"] if e["blueprintEntity"] == "crm_activity")["ledgerEffect"] = "stock"
    _blocked(h, next_plan(h, off, mended, now))
