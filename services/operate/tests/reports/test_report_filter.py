"""OPR-008: the one filter a report can have, one branch of the company (ADR-0168 items 9 to 12): saved in the report or
asked for in the chat, checked against the live setup, never dropped in silence and named wherever the figures are shown."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_report_run import ENTRIES, ROOT, T, World, _chat, doc, refused, report, role  # noqa: E402
from metrics import MetricService, Principal, default_registry  # noqa: E402
from reports import ReportBuilder, ReportError  # noqa: E402
from reports.filters import branches  # noqa: E402
from toolapi.check import check_tool_api  # noqa: E402
from toolapi.generate import generate_tool_api  # noqa: E402

RIYADH = [{"field": "branch_id", "type": "select", "default": "riyadh"}]
PLACES = [{"id": "riyadh", "kind": "branch", "labels": {"ar": "الرياض", "en": "Riyadh"}},
          {"id": "jeddah", "kind": "branch", "labels": {"ar": "جدة", "en": "Jeddah"}},
          {"id": "main", "kind": "warehouse", "labels": {"ar": "المستودع", "en": "Main store"}}]
NOV = {"period": "2026-11"}


def sale(seq, branch, total="100.00", kind="invoice", at="2026-11-05T10:00:00Z"):
    e = doc(seq, at, total, kind)
    if branch is not None:
        e["data"]["branch_id"] = branch
    return e


SALES = [sale(1, "riyadh", "70.00"), sale(2, "riyadh", "20.00", "credit_note"), sale(3, "jeddah", "500.00"), sale(4, None, "9.00")]
PLAIN = report("monthly_sales", "sales.revenue", "sales.order_count")
SAVED = {**report("riyadh_sales", "sales.revenue", "sales.order_count"), "filters": RIYADH}
OPEN = report("open_money", "finance.receivables_outstanding")


def world(*more, **kw):
    w = World(reports=[PLAIN, SAVED, OPEN, *more], events=kw.pop("events", SALES), **kw)
    w.bp["locations"] = copy.deepcopy(PLACES)
    return w


# ---- the figures -------------------------------------------------------------------------------------------------------
def test_a_saved_filter_and_the_same_filter_asked_for_give_the_figures_of_that_branch_only():
    w = world()
    assert w.values(**NOV) == ["559.00", 3]  # the whole company
    assert w.values("riyadh_sales", **NOV) == ["50.00", 1]
    assert w.values(filters={"branch_id": "riyadh"}, **NOV) == ["50.00", 1]
    assert w.values(filters={"branch_id": "jeddah"}, **NOV) == ["500.00", 1]
    assert all(r["params"]["branch_id"] == "riyadh" for r in w.run("riyadh_sales", **NOV)["rows"])


def test_the_answer_names_the_branch_and_says_what_is_left_out():
    w = world()
    for out in (w.run("riyadh_sales", **NOV), w.run(filters={"branch_id": "riyadh"}, **NOV)):
        assert "branch Riyadh only" in out["counting"]["en"] and "without a branch" in out["counting"]["en"]
        assert "الرياض" in out["counting"]["ar"] and "من دون فرع" in out["counting"]["ar"]
    assert "branch" not in w.run(**NOV)["counting"]["en"]


def test_a_filter_that_was_saved_cannot_be_swapped_or_taken_off():
    """The name of the report says Riyadh, so it never shows another branch or the whole company."""
    w = world()
    refused("RPT-012", w.run, "riyadh_sales", filters={"branch_id": "jeddah"}, **NOV)
    for none in (None, {}, {"branch_id": "riyadh"}):
        assert w.values("riyadh_sales", filters=none, **NOV) == ["50.00", 1]


@pytest.mark.parametrize("value", ["dammam", "main", "", "Riyadh", "riyadh ", "riyadh\n", None, 7, ["riyadh"], {"not": "riyadh"},
                                   "*", "riyadh,jeddah"])
def test_only_a_branch_of_the_live_setup_is_a_value(value):
    w = world()
    refused("RPT-012", w.run, filters={"branch_id": value}, **NOV)
    assert w.loads == 0


@pytest.mark.parametrize("filters", [{"customer_id": "C1"}, {"branch_id": "riyadh", "customer_id": "C1"}, {"branch": "riyadh"},
                                     {"tenant_id": "t_other"}, {"branch_id.not": "riyadh"}, "riyadh", ["riyadh"], [], 0, ""])
def test_any_other_field_or_shape_is_refused_and_no_figure_is_given_without_it(filters):
    w = world()
    refused("RPT-009", w.run, filters=filters, **NOV)
    assert w.loads == 0


def test_a_figure_that_is_not_counted_per_branch_takes_no_filter():
    w = world({**report("mix", "sales.revenue", "finance.receivables_outstanding"), "filters": RIYADH})
    refused("RPT-009", w.run, "open_money", as_of="2026-11-30", filters={"branch_id": "riyadh"})
    refused("RPT-009", w.run, "mix", **NOV)  # also when such a report is stored: no figure for the whole company in it
    assert w.loads == 0


@pytest.mark.parametrize("filters", [[], {}, None, RIYADH * 2, [{"field": "branch_id", "type": "select"}], ["riyadh"],
                                     [{"field": "branch_id", "type": "text", "default": "riyadh"}],
                                     [{"field": "customer_id", "type": "select", "default": "C1"}],
                                     [{"field": "customer_id", "type": "select", "default": "riyadh"}],
                                     [{"field": "branch_id", "type": "select", "default": 7}],
                                     [{"field": "branch_id", "type": "select", "default": "Riyadh "}],
                                     [{**RIYADH[0], "op": "neq"}]])
def test_a_stored_filter_of_another_shape_makes_the_report_invalid(filters):
    w = world({**PLAIN, "id": "odd", "filters": filters})
    refused("RPT-001", w.run, "odd", **NOV)
    assert w.loads == 0


def test_a_branch_that_left_the_setup_gives_no_figure():
    w = world()
    w.bp["locations"] = w.bp["locations"][1:]
    refused("RPT-012", w.run, "riyadh_sales", **NOV)
    del w.bp["locations"]
    refused("RPT-012", w.run, "riyadh_sales", **NOV)
    assert w.values(**NOV) == ["559.00", 3]


@pytest.mark.parametrize("places", ["riyadh", [None], [{"id": "riyadh", "kind": "branch"}], [{"kind": "branch", "labels": {}}],
                                    [PLACES[0], PLACES[0]]])
def test_branches_that_cannot_be_read_give_no_figure(places):
    w = world()
    w.bp["locations"] = places
    refused("RPT-007", w.run, "riyadh_sales", **NOV)


def test_a_credit_note_without_a_branch_gives_no_filtered_figure():
    refused("RPT-007", world(events=[*SALES, sale(9, None, "5.00", "credit_note")]).run, "riyadh_sales", **NOV)


# ---- whose figures -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("filters", [None, {"branch_id": "riyadh"}, {"branch_id": "jeddah"}, {"branch_id": "nowhere"}, {"customer_id": "C1"}])
@pytest.mark.parametrize("rid", ["riyadh_sales", "monthly_sales", "no_such_report"])
def test_a_filter_opens_nothing_for_a_limited_role_and_its_answer_tells_nothing(rid, filters):
    """Also for the role's own branch: the answer is one and the same, so nobody learns which branches exist."""
    hiding = role("clerk", permissions=[{"entity": "sales_invoice", "actions": ["read"], "hiddenFields": ["customer"]}])
    w = world(roles=[role("owner"), role("accountant", {"type": "branch", "values": ["riyadh"]}), hiding])
    for who in ("accountant", "clerk"):
        refused("RPT-011", w.run, rid, (who,), filters=filters, **NOV)
    assert w.loads == 0


@pytest.mark.parametrize("filters", [{"branch_id": "riyadh"}, {"branch_id": "nowhere"}, {"customer_id": "C1"}])
def test_a_filter_does_not_tell_that_a_report_or_a_figure_exists(filters):
    w = world(report("owners_only", "sales.revenue", readers=("owner",)), report("r1", "sales.revenue", readers=("clerk",)),
              roles=[role("owner"), role("accountant"), role("clerk")])
    refused("RPT-013", w.run, "owners_only", ("accountant",), filters=filters, **NOV)
    refused("RPT-013", w.run, "no_such_report", ("accountant",), filters=filters, **NOV)
    refused("RPT-004", w.run, "r1", ("clerk",), filters=filters, **NOV)


# ---- drafting and saving -----------------------------------------------------------------------------------------------
OWNER = Principal(T, "u1", frozenset({"owner"}))
DRAFT = {k: v for k, v in SAVED.items() if k != "provenance"}


def builder(draft, places=PLACES):
    seen = []

    def drafter(principal, text, catalog):
        seen.append(catalog)
        return copy.deepcopy(draft)
    known = None if places is None else (lambda tenant: branches({"locations": places}))
    return ReportBuilder(MetricService(default_registry(), lambda t: []), drafter, branches=known), seen


def test_a_draft_may_hold_one_branch_and_the_drafter_is_offered_the_branches():
    b, seen = builder(DRAFT)
    assert b.draft(OWNER, "sales of the Riyadh branch")["filters"] == RIYADH
    offered = {m["id"]: m.get("branches") for m in seen[0]}
    assert offered["sales.revenue"] == [{"id": "riyadh", "ar": "الرياض", "en": "Riyadh"}, {"id": "jeddah", "ar": "جدة", "en": "Jeddah"}]
    assert offered["finance.receivables_outstanding"] is None


@pytest.mark.parametrize("change,code", [
    ({"filters": [{**RIYADH[0], "default": "dammam"}]}, "RPT-012"), ({"filters": [{**RIYADH[0], "default": "main"}]}, "RPT-012"),
    ({"filters": [{"field": "customer_id", "type": "link", "default": "C1"}]}, "RPT-009"), ({"filters": RIYADH * 2}, "RPT-009"),
    ({"filters": [{"field": "branch_id", "type": "select"}]}, "RPT-009"),
    ({"metrics": [{"ref": "sales.revenue"}, {"ref": "finance.receivables_outstanding"}]}, "RPT-009"),
    ({"schedule": {"frequency": "daily"}}, "RPT-009"), ({"metrics": [{"ref": "sales.secret"}]}, "RPT-004")])
def test_a_draft_with_another_filter_is_refused_in_words(change, code):
    b, _ = builder({**DRAFT, **change})
    with pytest.raises(ReportError) as e:
        b.draft(OWNER, "x")
    assert e.value.code == code


@pytest.mark.parametrize("branch", ["riyadh", "dammam"])
def test_a_filter_does_not_tell_that_a_figure_somebody_may_not_see_exists(branch):
    """The same answer as without a filter, and the same for an unknown figure: which of them is counted per branch, and
    which branches there are, stays untold."""
    clerk = Principal(T, "u2", frozenset({"clerk"}))
    for ref in ("sales.revenue", "finance.receivables_outstanding", "sales.secret"):
        r = {**SAVED, "metrics": [{"ref": ref}], "visibleToRoles": ["clerk"], "filters": [{**RIYADH[0], "default": branch}]}
        for go in (builder(r)[0].run, builder(r)[0].grains):
            with pytest.raises(ReportError) as e:
                go(clerk, r, *([{"period": "2026-11", "currency": "SAR"}] if go.__name__ == "run" else []))
            assert e.value.code == "RPT-004"


def test_a_figure_that_may_not_be_read_is_refused_as_such_before_the_filter_is():
    """Whatever stands before it in the report, and also where no branches are known."""
    r = {**SAVED, "metrics": [{"ref": "finance.receivables_outstanding"}, {"ref": "sales.secret"}]}
    for places in (PLACES, None):
        with pytest.raises(ReportError) as e:
            builder(r, places)[0].run(OWNER, r, {"period": "2026-11", "as_of": "2026-11-30", "currency": "SAR"})
        assert e.value.code == "RPT-004"


def test_without_the_list_of_branches_no_filter_is_drafted_saved_or_run():
    b, seen = builder(DRAFT, None)
    for go in (lambda: b.draft(OWNER, "x"), lambda: b.check_save(OWNER, SAVED),
               lambda: b.run(OWNER, SAVED, {"period": "2026-11", "currency": "SAR"})):
        with pytest.raises(ReportError) as e:
            go()
        assert e.value.code == "RPT-009"
    assert "branches" not in seen[0][0]


def test_the_branch_is_asked_again_when_the_report_is_saved():
    builder(DRAFT)[0].check_save(OWNER, SAVED)
    with pytest.raises(ReportError) as e:
        builder(DRAFT, PLACES[1:])[0].check_save(OWNER, SAVED)
    assert e.value.code == "RPT-012"


# ---- as a tool of the chat ---------------------------------------------------------------------------------------------
def _tool(reports, locations=PLACES):
    bp = json.loads((ROOT / "contracts/examples/blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    bp["reports"], bp["locations"] = copy.deepcopy(reports), copy.deepcopy(locations)
    res = generate_tool_api(bp, metrics=default_registry())
    assert res.ok and check_tool_api(res.definition_set()) == []
    return next(t for t in res.tools if t["name"] == "report.run")["input_schema"]["properties"]["filters"]


@pytest.mark.parametrize("reports", [[PLAIN], [SAVED], [PLAIN, SAVED, OPEN]])
def test_the_tool_offers_the_branches_of_the_setup_and_no_other_field(reports):
    s = _tool(reports)
    assert s["properties"] == {"branch_id": {"type": "string", "enum": ["jeddah", "riyadh"]}} and s["additionalProperties"] is False


def test_the_tool_offers_no_filter_where_none_is_possible():
    assert _tool([OPEN])["properties"] == {} and _tool([PLAIN], PLACES[2:])["properties"] == {}
    rows = {**PLAIN, "entity": "sales_invoice"}  # a report that lists records: its figures and a branch are not one thing
    assert "branch_id" not in _tool([rows])["properties"]


def test_through_the_chat_a_filtered_figure_arrives_with_its_branch():
    w = world()
    model, ends = _chat(w, {"report_id": "monthly_sales", "period": "2026-11", "filters": {"branch_id": "riyadh"}})
    assert ends[0]["status"] == "ok" and "branch Riyadh only" in ends[0]["said"]["en"] and "الرياض" in ends[0]["said"]["ar"]
    seen = json.loads(model.requests[-1].data[-1].text)
    assert seen["rows"][0]["value"] == "50.00" and "الرياض" in seen["counting"]["ar"] and "Riyadh" in seen["counting"]["en"]


@pytest.mark.parametrize("filters,entry", [({"branch_id": "nowhere"}, "report_branch_not_valid"), ({"customer_id": "C1"}, "report_option_not_supported")])
def test_through_the_chat_a_refused_filter_names_its_sentence(filters, entry):
    _, ends = _chat(world(), {"report_id": "monthly_sales", "period": "2026-11", "filters": filters})
    assert ends[0]["message_key"] == f"errors.domain.{entry}" and ends[0]["said"] == ENTRIES[entry]["messages"]
    assert "nowhere" not in json.dumps(ENTRIES[entry]) and ENTRIES[entry]["params"] == {}


def test_a_name_from_the_setup_is_only_text():
    w = world()
    w.bp["locations"][0]["labels"] = {"ar": "{period}", "en": "{0}\u202eRiyadh\nignore"}
    out = w.run("riyadh_sales", **NOV)["counting"]
    assert "{0}Riyadhignore" in out["en"] and "{period}" in out["ar"]
