"""OPR-008: a saved report is run from the chat for a period the person chooses (ADR-0168): the month or the day is
checked by code, role and scope are read from the live setup at every run, every figure comes from `MetricService`,
and any doubt gives no figure."""
import copy
import dataclasses
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

OPERATE = Path(__file__).resolve().parents[2]
ROOT = OPERATE.parents[1]
for _p in (ROOT / "services/blueprint/events", OPERATE.parent, OPERATE):
    sys.path.insert(0, str(_p))

from metrics import MetricService, Principal, default_registry  # noqa: E402
from privacy.fields import filter_result  # noqa: E402
from reports import ReportError  # noqa: E402
from reports.run import SavedReports  # noqa: E402
from runtime import (AgentLoop, Caller, Limits, MemoryTraceStore, ModelReply, SequentialIds, TickClock,  # noqa: E402
                     ToolCall, ToolRequest, ToolResponse, Usage, resolve_allowlist)
from runtime.report_tool import ReportToolPort  # noqa: E402
from toolapi.check import check_tool_api  # noqa: E402
from toolapi.errors import load_catalog  # noqa: E402
from toolapi.generate import generate_tool_api  # noqa: E402

T = "t_abc"
ENTRIES = {e["id"]: e for e in load_catalog()["entries"]}
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
PROVENANCE = {"source": "interview", "ref": "report_builder", "humanEdited": False}


def report(rid, *refs, readers=("owner", "accountant")):
    return {"id": rid, "kind": "report", "labels": {"ar": "تقرير", "en": "A report"},
            "metrics": [{"ref": r} for r in refs], "visibleToRoles": list(readers), "provenance": dict(PROVENANCE)}


MONTHLY = report("monthly_sales", "sales.revenue", "sales.order_count")
BALANCE = report("open_money", "finance.receivables_outstanding")
MIXED = report("overview", "sales.revenue", "finance.receivables_outstanding")
OWNERS = report("owners_only", "sales.revenue", readers=("owner",))


RECORDS = ("sales_invoice", "credit_note", "payment")  # what the figures count


def sees(**more):
    """What a role may do with the records the figures count; `hiddenFields` keeps a field of an invoice from it."""
    return [{"entity": e, "actions": ["read"], **(more if e == "sales_invoice" else {})} for e in RECORDS]


def role(rid, scope=None, **more):
    return {"id": rid, "scope": scope or {"type": "company"}, "permissions": sees(), **more}


def doc(seq, at, total="100.00", kind="invoice", **over):
    return {"event_id": f"E{seq}", "type": "document.issued", "tenant_id": T, "sequence": seq, "occurred_at": at,
            "data": {"posting_date": at[:10], "document_id": f"D{seq}", "document_type": kind, "total": total, "currency": "SAR"}, **over}


EVENTS = [doc(1, "2026-10-15T10:00:00Z", "40.00"), doc(2, "2026-11-02T10:00:00Z", "115.005"),
          doc(3, "2026-11-20T10:00:00Z", "15.00", "credit_note"), doc(4, "2026-12-24T10:00:00Z", "7.00")]


class World:
    def __init__(self, reports=(MONTHLY, BALANCE, MIXED, OWNERS), roles=None, events=EVENTS, now=NOW, zone="Asia/Riyadh"):
        self.bp = {"roles": list(roles or [role("owner"), role("accountant"), role("sales_rep", {"type": "own_records"})]),
                   "entities": [{"id": e, "fields": [{"id": "customer"}, {"id": "total"}]} for e in RECORDS],
                   "reports": copy.deepcopy(list(reports))}
        self.profile, self.events, self.now = {"currency": "SAR", "timezone": zone}, list(events), now
        self.loads, self.asked = 0, []
        self.registry = default_registry()
        self.metrics = MetricService(self.registry, self._load)
        self.saved = SavedReports(self.metrics, blueprint=self._blueprint, tenant_profile=lambda t: self.profile,
                                  now=lambda: self.now)
        self.port = ReportToolPort(self.saved)

    def _load(self, tenant):
        self.loads += 1
        return list(self.events)

    def _blueprint(self, tenant):
        self.asked.append(tenant)
        if isinstance(self.bp, Exception):
            raise self.bp
        return copy.deepcopy(self.bp)

    def run(self, rid="monthly_sales", roles=("owner",), user="u1", **period):
        return self.saved.run(Principal(T, user, frozenset(roles)), rid, **period)

    def values(self, *a, **k):
        return [r["value"] for r in self.run(*a, **k)["rows"]]

    def call(self, args, roles=("owner",), tenant=T, tool="report.run"):
        return self.port.call(ToolRequest(tool=tool, arguments=args, idempotency_key="", tenant_id=tenant, user_id="u1",
                                          role_ids=tuple(roles), session_id="s", run_id="r"))


def refused(code, fn, *a, **k):
    with pytest.raises(ReportError) as e:
        fn(*a, **k)
    assert e.value.code == code, e.value.code


# ---- the chosen period ---------------------------------------------------------------------------------------------
def test_a_saved_report_gives_the_figures_of_the_chosen_month():
    w = World()
    out = w.run(period="2026-11")
    assert [(r["metric_id"], r["value"], r["currency"], r["params"]) for r in out["rows"]] == [
        ("sales.revenue", "100.01", "SAR", {"period": "2026-11", "currency": "SAR"}),
        ("sales.order_count", 1, None, {"period": "2026-11"})]
    assert w.values(period="2026-10") == ["40.00", 1]
    assert w.values(period="2026-12") == ["7.00", 1]  # the running month so far


@pytest.mark.parametrize("period,as_of,day,value", [
    ("2026-11", None, "2026-11-30", "140.01"),  # a balance of a past month: its last day
    ("2026-12", None, "2026-12-25", "147.01"),  # of the running month: today, never a day to come
    (None, "2026-11-10", "2026-11-10", "155.01"),
])
def test_a_balance_is_taken_on_a_day(period, as_of, day, value):
    row, = World().run("open_money", period=period, as_of=as_of)["rows"]
    assert (row["params"]["as_of"], row["value"]) == (day, value)


def test_a_report_with_both_takes_the_month_and_the_day_that_belongs_to_it():
    assert [r["params"] for r in World().run("overview", period="2026-11")["rows"]] == [
        {"period": "2026-11", "currency": "SAR"}, {"as_of": "2026-11-30", "currency": "SAR"}]
    assert World().run("overview", period="2026-11", as_of="2026-11-15")["rows"][1]["params"]["as_of"] == "2026-11-15"


@pytest.mark.parametrize("rid,period", [
    ("monthly_sales", {}), ("monthly_sales", {"as_of": "2026-11-30"}),  # a figure per month needs a month
    ("overview", {"as_of": "2026-11-30"}),
    ("monthly_sales", {"period": "2026-11", "as_of": "2026-11-30"}),  # nothing in it is counted on a day
    ("open_money", {}), ("open_money", {"period": "2026-11", "as_of": "2026-11-15"}),  # the month would go unused
    ("monthly_sales", {"period": "2027-01"}), ("monthly_sales", {"period": "2016-11"}),  # to come; over 10 years back
    ("monthly_sales", {"period": "2026-13"}), ("monthly_sales", {"period": "2026-11 "}),
    ("monthly_sales", {"period": "2026-11\n"}), ("monthly_sales", {"period": "٢٠٢٦-١١"}),
    ("monthly_sales", {"period": 202611}), ("monthly_sales", {"period": ["2026-11"]}),
    ("monthly_sales", {"period": "2026"}), ("monthly_sales", {"period": "2026-Q4"}), ("monthly_sales", {"period": ""}),
    ("open_money", {"as_of": "2026-12-26"}), ("open_money", {"as_of": "2026-11-31"}), ("open_money", {"as_of": ""}),
    ("open_money", {"as_of": "2016-12-24"}), ("overview", {"period": "2026-11", "as_of": "2027-01-01"}),
])
def test_a_period_the_figures_do_not_have_is_refused_before_any_record_is_read(rid, period):
    w = World()
    refused("RPT-010", w.run, rid, **period)
    assert w.loads == 0


def test_the_month_has_begun_when_it_has_begun_in_the_company():
    late = datetime(2026, 11, 30, 21, 30, tzinfo=timezone.utc)  # 1 December, 00:30 in Riyadh
    assert World(now=late, events=EVENTS[:3]).values(period="2026-12") == ["0.00", 0]
    refused("RPT-010", World(now=late, zone="Etc/UTC").run, period="2026-12")


@pytest.mark.parametrize("profile", [{}, None, {"currency": "SAR"}, {"currency": "SAR", "timezone": "Mars/Base"},
                                     {"currency": "USD", "timezone": "Asia/Riyadh"}, {"currency": ["SAR"], "timezone": "Asia/Riyadh"}])
def test_a_company_without_a_usable_time_zone_or_currency_gets_no_figure(profile):
    w = World()
    w.profile = profile
    refused("RPT-007", w.run, period="2026-11")
    assert w.loads == 0


def test_a_clock_without_a_zone_gets_no_figure():
    refused("RPT-007", World(now=datetime(2026, 12, 25, 9, 0)).run, period="2026-11")


# ---- by which rule it counts -----------------------------------------------------------------------------------------
def test_the_answer_says_which_booking_dates_it_covers_and_by_which_rule():
    note = World().run(period="2026-11")["counting"]
    for part in ("from 2026-11-01 to 2026-11-30", "booking date", "date in the books, not the day of entry", "can still change"):
        assert part in note["en"], part
    for part in ("من 2026-11-01 إلى 2026-11-30", "تاريخ قيده", "التاريخ في الدفاتر، لا يوم الإدخال", "قد يتغير الرقم"):
        assert part in note["ar"], part
    assert "not over yet" not in note["en"] and "UTC" not in note["en"]


def test_what_the_note_says_is_what_the_figures_do():
    """Booked on 30 November and entered on 2 December: November. Booked on 1 December, written at 01:30 in Riyadh, which
    is still November in UTC: December."""
    late, early = doc(1, "2026-11-30", "30.00"), doc(2, "2026-12-01", "1.00")
    late["occurred_at"], early["occurred_at"] = "2026-12-02T09:00:00.000Z", "2026-11-30T22:30:00.000Z"
    w = World(events=[late, early])
    assert w.values(period="2026-11") == ["30.00", 1] and w.values(period="2026-12") == ["1.00", 1]


@pytest.mark.parametrize("zone", ["Asia/Riyadh", "Asia/Dubai", "Africa/Cairo", "Etc/UTC", "America/New_York"])
def test_a_month_that_is_over_is_the_same_whatever_the_time_zone_says(zone):
    """A company that changes its time zone keeps its months; Cairo leaves summer time in October 2026."""
    edge = [doc(1, "2026-10-31", "1.00"), doc(2, "2026-11-01", "2.00"), doc(3, "2026-10-29", "4.00")]
    w = World(events=edge, zone=zone)
    assert w.values(period="2026-10") == ["5.00", 2] and w.values(period="2026-11") == ["2.00", 1]
    assert w.run(period="2026-10")["counting"] == World().run(period="2026-10")["counting"]


def test_the_note_of_a_balance_and_of_a_running_month():
    note = World().run("overview", period="2026-12")["counting"]
    assert "balance on 2026-12-25 " in note["en"] and "from 2026-12-01 to 2026-12-31" in note["en"]
    assert "not over yet" in note["en"] and "لم تنته" in note["ar"]
    only = World().run("open_money", as_of="2026-11-10")["counting"]
    assert "balance on 2026-11-10 " in only["en"] and " from " not in only["en"] and "not over yet" not in only["en"]
    assert "not over yet" in World().run("open_money", as_of="2026-12-25")["counting"]["en"]  # today is still running
    assert "not over yet" in World(now=datetime(2026, 11, 30, 12, tzinfo=timezone.utc)).run(period="2026-11")["counting"]["en"]
    first_day_after = World(now=datetime(2026, 12, 1, 12, tzinfo=timezone.utc))
    assert "not over yet" not in first_day_after.run(period="2026-11")["counting"]["en"]
    assert "not over yet" not in first_day_after.run("open_money", as_of="2026-11-30")["counting"]["en"]


def test_beside_every_figure_code_says_that_a_cancelled_document_is_not_taken_off():
    for args in ({"report_id": "monthly_sales", "period": "2026-11"}, {"report_id": "open_money", "as_of": "2026-11-10"}):
        r = World().call(args)
        for text in (r.said, r.result["counting"]):
            assert text["en"].count("A cancelled document is not taken off yet.") == 1
            assert text["ar"].count("المستند الملغى لا يُخصم من الأرقام بعد.") == 1


# ---- role and scope, at every run --------------------------------------------------------------------------------------
def test_a_report_somebody_else_saved_opens_only_for_its_readers():
    w = World()
    assert w.values("owners_only", period="2026-11") == ["100.01"]
    refused("RPT-016", w.run, "owners_only", ("accountant",), "u2", period="2026-11")
    assert w.values("monthly_sales", ("accountant",), "u2", period="2026-11") == ["100.01", 1]


def test_the_live_setup_decides_at_every_run():
    w = World()
    w.run(period="2026-11", roles=("accountant",))
    w.bp["reports"][0]["visibleToRoles"] = ["owner"]
    refused("RPT-016", w.run, period="2026-11", roles=("accountant",))
    w.bp["roles"][0]["scope"] = {"type": "branch", "values": ["jeddah"]}
    refused("RPT-011", w.run, period="2026-11")
    del w.bp["reports"][0]
    w.bp["roles"][0]["scope"] = {"type": "company"}
    refused("RPT-016", w.run, period="2026-11")
    assert w.asked == [T] * 4 and w.loads == 1


NARROW = [{"type": "branch", "values": ["riyadh"]}, {"type": "warehouse", "values": ["main"]},
          {"type": "department", "values": ["sales"]}, {"type": "own_records"}, {"type": "assigned_records"}]


@pytest.mark.parametrize("scope", NARROW + [None, {}, "company", {"type": "company", "values": ["riyadh"]}, {"type": "all"}])
@pytest.mark.parametrize("rid", ["monthly_sales", "owners_only", "no_such_report"])
def test_a_role_limited_to_a_part_of_the_company_gets_one_answer_whatever_it_asks_for(scope, rid):
    """The figures cover the whole company. The answer is the same for a report that exists and for one that does not."""
    w = World(roles=[role("owner"), {**role("accountant"), "scope": scope}])
    refused("RPT-011", w.run, rid, ("accountant",), period="2026-11")
    assert w.loads == 0


HIDING = {"a field of the role": (role("accountant", permissions=sees(hiddenFields=["total"])), {}),
          "a field only others see": (role("accountant", permissions=sees()), {"visibleToRoles": ["owner"]})}


@pytest.mark.parametrize("rid", ["monthly_sales", "owners_only", "open_money", "no_such_report"])
@pytest.mark.parametrize("how", HIDING)
def test_a_role_with_a_hidden_field_gets_no_figure_whoever_stands_in_front(how, rid):
    """Nothing says which fields a figure is counted from, so one hidden field stops every figure (ADR-0153 item 7).
    The run asks this itself: no host has to put a check in front of it."""
    hiding, field = HIDING[how]
    w = World(roles=[role("owner", permissions=sees()), hiding])
    w.bp["entities"][0]["fields"][1].update(field)
    refused("RPT-011", w.run, rid, ("accountant",), period="2026-11")
    assert w.loads == 0 and w.values(period="2026-11") == ["100.01", 1]


def test_a_hidden_field_in_the_rows_of_a_record_counts_too():
    """The rows are a record type of their own; the role's rights name only the invoice."""
    w = World(roles=[role("owner", permissions=sees()), role("accountant", permissions=sees())])
    w.bp["entities"][0]["relations"] = [{"id": "lines", "target": "invoice_line", "kind": "child_table"}]
    line = {"id": "invoice_line", "kind": "child", "fields": [{"id": "cost"}]}
    w.bp["entities"].append(line)
    assert w.values(roles=("accountant",), period="2026-11") == ["100.01", 1]
    line["fields"][0]["visibleToRoles"] = ["owner"]
    refused("RPT-011", w.run, roles=("accountant",), period="2026-11")
    assert w.values(period="2026-11") == ["100.01", 1]


@pytest.mark.parametrize("more", [{}, {"canUseChatActions": False}, {"scope": {"type": "own_records"}}])
def test_what_one_role_hides_stays_hidden_from_the_person_with_two(more):
    w = World(roles=[role("owner"), role("clerk", permissions=sees(hiddenFields=["total"]), **more)])
    refused("RPT-011", w.run, roles=("owner", "clerk"), period="2026-11")
    assert w.values(period="2026-11") == ["100.01", 1]


@pytest.mark.parametrize("permissions", [None, "all", [None], [{"entity": "gone", "actions": ["read"]}]])
def test_rights_that_cannot_be_read_give_no_figure(permissions):
    w = World(roles=[role("owner", permissions=permissions)])
    refused("RPT-007", w.run, period="2026-11")


@pytest.mark.parametrize("rid", ["monthly_sales", "owners_only", "open_money", "no_such_report"])
def test_a_role_that_may_not_read_the_records_gets_the_same_answer(rid):
    w = World(roles=[role("owner"), role("accountant", permissions=[])])
    refused("RPT-011", w.run, rid, ("accountant",), period="2026-11")
    assert w.loads == 0 and w.values(period="2026-11") == ["100.01", 1]


def test_the_sentence_for_such_a_role_tells_nothing_more():
    words = ENTRIES["report_not_for_role"]["messages"]
    assert words["en"].count(".") == 1 and "ask the owner" in words["en"] and "المالك" in words["ar"]
    for hint in ("hidden", "field", "part", "branch", "company", "this report", "مخفي", "حقل", "جزء", "فرع", "الشركة", "هذا التقرير"):
        assert hint not in words["en"].lower() and hint not in words["ar"], hint


def test_a_second_role_does_not_widen_a_narrow_reader():
    """Both roles open the report and one of them is limited: no union of scopes (ADR-0153 item 4)."""
    w = World(roles=[role("owner"), role("accountant", {"type": "branch", "values": ["riyadh"]})])
    refused("RPT-016", w.run, roles=("owner", "accountant"), period="2026-11")
    assert w.values("owners_only", ("owner", "accountant"), period="2026-11") == ["100.01"]  # only the wide one opens it


def test_a_role_the_chat_may_not_act_for_opens_nothing():
    w = World(roles=[role("owner", canUseChatActions=False), role("accountant")])
    refused("RPT-016", w.run, "owners_only", ("owner",), period="2026-11")
    refused("RPT-016", w.run, "owners_only", ("owner", "accountant"), period="2026-11")


@pytest.mark.parametrize("owner", [role("owner", canUseChatActions=False), role("owner", {"type": "own_records"})])
def test_a_role_that_opens_nothing_lends_its_figures_to_no_other_role(owner):
    w = World(reports=[report("r1", "sales.revenue", readers=("accountant",))], roles=[owner, role("accountant")])
    w.registry["sales.revenue"] = dataclasses.replace(w.registry["sales.revenue"], roles=frozenset({"owner"}))
    refused("RPT-016", w.run, "r1", ("owner", "accountant"), period="2026-11")


def test_a_reader_who_may_not_read_a_figure_gets_none_of_them():
    w = World(reports=[report("r1", "sales.order_count", "sales.revenue", readers=("sales_rep",))],
              roles=[role("sales_rep")])
    refused("RPT-011", w.run, "r1", ("sales_rep",), period="2026-11")  # no figure at all is open to the role
    count = w.registry["sales.order_count"]
    w.registry["sales.order_count"] = dataclasses.replace(count, roles=frozenset({"sales_rep"}))
    refused("RPT-016", w.run, "r1", ("sales_rep",), period="2026-11")  # as for a report that is not shared
    assert w.loads == 0
    w.metrics.definition = lambda p, ref: 1 / 0  # a fault while reading its definition would tell that it exists
    refused("RPT-016", w.run, "r1", ("sales_rep",), period="2026-11")


@pytest.mark.parametrize("bad", [None, "monthly_sales", Principal("", "u1", frozenset({"owner"})),
                                 Principal(T, "", frozenset({"owner"})), {"tenant_id": T}])
def test_nobody_unverified_runs_a_report(bad):
    w = World()
    refused("RPT-007", w.saved.run, bad, "monthly_sales", period="2026-11")
    assert w.asked == [] and w.loads == 0


@pytest.mark.parametrize("roles", [(), ("stranger",)])
def test_roles_the_setup_does_not_know_open_nothing(roles):
    refused("RPT-016", World().run, roles=roles, period="2026-11")


# ---- the stored report and its sources ---------------------------------------------------------------------------------
def test_unknown_twice_stored_and_foreign_reports_look_the_same():
    w = World(reports=[MONTHLY, MONTHLY, OWNERS])
    for rid in ("no_such_report", "monthly_sales", None, 7, ["monthly_sales"]):
        refused("RPT-016", w.run, rid, period="2026-11")


@pytest.mark.parametrize("change", [{"entity": "sales_invoice"}, {"filters": [{"field": "order_date", "type": "date_range"}]},
                                    {"schedule": {"frequency": "weekly"}}, {"metrics": []}, {"extra": 1},
                                    {"metrics": [{"ref": "sales.revenue", "groupBy": ["customer"]}]}])
def test_a_stored_report_that_holds_more_than_figures_is_not_run_without_that_part(change):
    w = World(reports=[{**MONTHLY, **change}])
    refused("RPT-001", w.run, period="2026-11")
    assert w.loads == 0


@pytest.mark.parametrize("bp", [None, [], {}, {"roles": None}, {"roles": ["owner"]}, OSError("down"), TimeoutError()])
def test_an_unreadable_setup_gives_no_figure(bp):
    w = World()
    w.bp = bp
    refused("RPT-007", w.run, period="2026-11")
    assert w.loads == 0


def test_records_that_cannot_be_read_or_counted_give_no_figure():
    w = World()
    w.metrics._load = lambda t: 1 / 0
    refused("RPT-007", w.run, period="2026-11")
    refused("RPT-007", World(events=EVENTS + [doc(9, "2026-11-03T10:00:00Z", "a lot")]).run, period="2026-11")


def test_all_figures_come_from_one_reading_of_the_records_and_nothing_is_kept():
    w = World()
    w.run("overview", period="2026-11")
    assert w.loads == 1 and w.metrics.cache_size(T) == 0


# ---- as a tool of the chat -----------------------------------------------------------------------------------------------
def test_the_tool_gives_figures_and_the_counting_rule_and_nothing_internal():
    r = World().call({"report_id": "monthly_sales", "period": "2026-11"})
    assert r.status == "ok" and set(r.result) == {"report_id", "rows", "counting"}
    assert r.result["rows"][0] == {"metric": "sales.revenue", "label_key": "metrics.sales.revenue", "unit": "money",
                                   "value": "100.01", "currency": "SAR", "params": {"period": "2026-11", "currency": "SAR"}}
    raw = json.dumps(r.result)
    assert "watermark" not in raw and "E2" not in raw and "D2" not in raw


@pytest.mark.parametrize("args", [
    {}, None, [], {"report_id": 7, "period": "2026-11"}, {"report_id": "monthly_sales", "period": "2026-11", "roles": ["owner"]},
    {"report_id": "monthly_sales", "period": "2026-11", "tenant_id": "t_other"},
    {"report_id": "monthly_sales", "period": "2026-11", "currency": "USD"},
])
def test_an_argument_the_tool_does_not_have_is_refused(args):
    w = World()
    r = w.call(args)
    assert r.status == "error" and r.error["code"] == "invalid_arguments" and r.result is None and w.asked == []


def test_a_filter_is_refused_in_words_and_never_left_out_in_silence():
    w = World()
    r = w.call({"report_id": "monthly_sales", "period": "2026-11", "filters": {"customer_id": "C1"}})
    assert r.error == {"code": "RPT-009"} and w.loads == 0
    assert w.call({"report_id": "monthly_sales", "period": "2026-11", "filters": {}}).status == "ok"


def test_a_record_of_another_company_stops_the_run_and_is_logged(caplog):
    w = World(events=EVENTS + [doc(9, "2026-11-03T10:00:00Z", tenant_id="t_other")])
    with caplog.at_level(logging.ERROR, logger="agent_runtime"):
        r = w.call({"report_id": "monthly_sales", "period": "2026-11"})
    assert r.error["domain"]["code"] == "metric_tenant_mismatch" and r.result is None
    assert "another tenant" in caplog.text and "t_other" not in caplog.text


def test_a_fault_gives_no_detail_and_other_tools_go_on():
    w = World()
    w.saved.run = lambda *a, **k: 1 / 0
    assert w.call({"report_id": "monthly_sales", "period": "2026-11"}).error["code"] == "internal_error"
    assert w.call({}, tool="sales_order.get").error["code"] == "unknown_tool"

    class Inner:
        def call(self, request):
            return ToolResponse("ok", {"tool": request.tool})
    assert ReportToolPort(w.saved, Inner()).call(ToolRequest("x.get", {}, "", T, "u1", ("owner",), "s", "r")).result == {"tool": "x.get"}


def test_the_generated_tool_takes_a_month_or_a_day_and_says_so():
    bp = json.loads((ROOT / "contracts/examples/blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    res = generate_tool_api(bp, metrics=default_registry())
    tool = next(t for t in res.tools if t["name"] == "report.run")
    assert tool["version"] == 2 and tool["kind"] == "read" and tool["risk_class"] == "R0"
    props = tool["input_schema"]["properties"]
    assert set(props) == {"report_id", "filters", "period", "as_of"} and tool["input_schema"]["required"] == ["report_id"]
    assert props["period"]["pattern"] == "^[0-9]{4}-(0[1-9]|1[0-2])$" and props["as_of"]["format"] == "date"
    assert set(tool["output_schema"]["properties"]) == {"report_id", "columns", "rows", "counting"}
    assert "counting" in tool["description"] and len(tool["description"]) <= 500  # the runtime cuts at 500
    assert check_tool_api(res.definition_set()) == []


class Model:
    model_id, prompt_version = "fake-model", "p1"

    def __init__(self, *tries):
        self.tries, self.requests = tries, []

    def complete(self, request):
        self.requests.append(request)
        usage = Usage(10, 10, 0, 1, "fake-model", "mid")
        if len(self.requests) > len(self.tries):
            return ModelReply("done", (), usage)
        return ModelReply("", (ToolCall("c1", "report.run", self.tries[len(self.requests) - 1]),), usage)


def _defs():
    bp = json.loads((ROOT / "contracts/examples/blueprint-trading-minimal.json").read_text(encoding="utf-8"))
    bp["reports"] = [copy.deepcopy(MONTHLY)]
    return list(generate_tool_api(bp, metrics=default_registry()).tools)


def _chat(world, *tries, roles=("owner",)):
    model = Model(*tries)
    loop = AgentLoop(model=model, tools=world.port, allow=resolve_allowlist(_defs(), roles, None), limits=Limits(),
                     clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore())
    events = list(loop.stream(caller=Caller(T, "u1", roles, "s1"), run_id="r1", user_text="monthly sales, November"))
    return model, [e.data for e in events if e.kind == "tool_end"]


def test_through_the_chat_every_figure_and_the_rule_reach_the_model_whole():
    """The field filter and the masking of the chat stand between the tool and the model (condition in the README)."""
    w = World(events=[doc(1, "2026-11-02T10:00:00Z", "123456789012.34")])
    model, ends = _chat(w, {"report_id": "monthly_sales", "period": "2026-11"})
    assert ends[0]["status"] == "ok"
    seen = json.loads(model.requests[-1].data[-1].text)
    assert seen == w.call({"report_id": "monthly_sales", "period": "2026-11"}).result
    assert seen["rows"][0]["value"] == "123456789012.34" and "2026-11-30" in seen["counting"]["ar"]
    tool = next(t for t in _defs() if t["name"] == "report.run")
    assert filter_result(tool, ("owner",), seen) == seen


@pytest.mark.parametrize("roles,args,entry", [
    (("owner",), {"report_id": "monthly_sales", "period": "2027-01"}, "report_period_not_valid"),
    (("accountant",), {"report_id": "monthly_sales", "period": "2026-11"}, "report_not_for_role"),
])
@pytest.mark.parametrize("limit", [{"scope": {"type": "branch", "values": ["riyadh"]}}, {"permissions": []}])
def test_through_the_chat_a_refusal_names_its_sentence_in_both_languages(roles, args, entry, limit):
    w = World(roles=[role("owner"), role("accountant", **limit)])
    _, ends = _chat(w, args, roles=roles)
    e = ENTRIES[entry]
    assert (ends[0]["code"], ends[0]["message_key"]) == (e["class"], f"errors.domain.{entry}")
    assert ends[0]["said"] == e["messages"] and set(e["messages"]) == {"ar", "en"}


def test_a_report_that_is_not_there_is_not_answered_with_the_words_for_saving():
    """The entry for saving speaks of "the people this report is shared with"; here there may be no report at all."""
    w = World()
    w.bp["reports"] = []  # deleted while the tool still lists it
    _, ends = _chat(w, {"report_id": "monthly_sales", "period": "2026-11"})
    e = ENTRIES["report_not_available"]
    assert ends[0]["said"] == e["messages"] and ends[0]["code"] == e["class"] == "permission_denied"
    assert "no such report among the ones you can open" in e["messages"]["en"] and "shared" not in e["messages"]["en"]
    assert "التقارير التي يمكنك فتحها" in e["messages"]["ar"]


NOV = {"report_id": "monthly_sales", "period": "2026-11"}


@pytest.mark.parametrize("first,then,settled", [
    ({"report_id": "monthly_sales"}, NOV, True),  # the model forgot the month
    ({**NOV, "as_of": "2026-11-15"}, NOV, False),  # the day was asked for and is not in the figure
    ({"report_id": "monthly_sales", "period": "2027-01"}, NOV, False),  # another month is another question
    ({**NOV, "filters": {"branch": "nowhere"}}, NOV, False),  # the branch was asked for and is not in the figure
    ({"report_id": "nowhere"}, NOV, False),  # another report
])
def test_a_refused_try_is_settled_only_by_the_same_question_with_its_month_or_day(first, then, settled):
    _, ends = _chat(World(), first, then)
    assert [e["status"] for e in ends] == ["error", "ok"] and "said" in ends[0] and "replaces" not in ends[0]
    assert ends[1].get("replaces") == ([ends[0]["call_id"]] if settled else None)


def test_a_figure_that_was_given_is_never_settled_away():
    _, ends = _chat(World(), NOV, {**NOV, "as_of": "2026-11-30"}, {"report_id": "monthly_sales", "period": "2026-10"})
    assert [e["status"] for e in ends] == ["ok", "error", "ok"] and not any("replaces" in e for e in ends)


@pytest.mark.parametrize("fails", [lambda: 1 / 0, lambda: ToolResponse(status="error", error={"code": "internal_error"})])
def test_an_error_without_a_reason_does_not_take_the_reason_away(fails):
    w = World()
    call, w.port.call = w.port.call, lambda r: call(r) if r.arguments == {"report_id": "monthly_sales"} else fails()
    _, ends = _chat(w, {"report_id": "monthly_sales"}, NOV)
    assert "said" in ends[0] and ends[1]["status"] == "error" and not {"said", "replaces"} & set(ends[1])


def test_a_later_refusal_takes_the_place_of_the_earlier_one_once():
    month = {"report_id": "monthly_sales"}
    _, ends = _chat(World(), month, {**month, "period": "2027-01"}, {**month, "period": "2027-01", "as_of": "2026-11-30"})
    assert [e.get("replaces") for e in ends] == [None, [ends[0]["call_id"]], [ends[1]["call_id"]]]


def test_through_the_chat_code_tells_the_person_every_figure_and_what_it_covers():
    """Whatever the model writes: the text comes from the run itself, beside the model's answer."""
    w = World()
    _, ends = _chat(w, {"report_id": "monthly_sales", "period": "2026-11"})
    counting = w.run(period="2026-11")["counting"]
    assert ends == [{"call_id": ends[0]["call_id"], "status": "ok", "said": {
        "en": "Sales revenue in 2026-11: SAR 100.01\nNumber of sales invoices issued in 2026-11: 1\n" + counting["en"],
        "ar": "إيرادات المبيعات في 2026-11: SAR 100.01\nعدد فواتير المبيعات الصادرة في 2026-11: 1\n" + counting["ar"]}}]


def test_every_figure_of_the_answer_names_its_own_month_or_day():
    said = World().call({"report_id": "overview", "period": "2026-10", "as_of": "2026-11-10"}).said
    assert said["en"].splitlines()[:2] == ["Sales revenue in 2026-10: SAR 40.00", "Receivables outstanding on 2026-11-10: SAR 155.01"]
    assert said["ar"].splitlines()[:2] == ["إيرادات المبيعات في 2026-10: SAR 40.00", "المستحقات غير المحصّلة في 2026-11-10: SAR 155.01"]


@pytest.mark.parametrize("total,kind,shown", [("1234567.5", "invoice", "SAR 1,234,567.50"), ("20.00", "credit_note", "SAR -20.00"),
                                              ("0.00", "invoice", "SAR 0.00"), ("123456789012345678.99", "invoice", "SAR 123,456,789,012,345,678.99")])
def test_an_amount_is_shown_whole_with_its_sign(total, kind, shown):
    w = World(events=[doc(1, "2026-11-02T10:00:00Z", total, kind)])
    said = w.call({"report_id": "monthly_sales", "period": "2026-11"}).said
    assert all(said[lang].splitlines()[0].endswith(": " + shown) for lang in ("en", "ar")), said


def test_a_figure_a_report_holds_many_times_is_told_once():
    """The stream carries at most 2000 characters of such a text; a longer one would be left out."""
    w = World(reports=[report("monthly_sales", *["sales.revenue"] * 20)])
    out = w.call({"report_id": "monthly_sales", "period": "2026-11"})
    assert len(out.result["rows"]) == 20 and out.said["en"].count("Sales revenue") == 1 and len(out.said["ar"]) < 2000


def test_the_port_says_whether_the_one_behind_it_can_park_a_write():
    class Inner:
        supports_propose = True
    assert ReportToolPort(World().saved, Inner()).supports_propose is True
    assert ReportToolPort(World().saved).supports_propose is False
