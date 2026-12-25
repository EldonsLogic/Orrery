"""OPR-008: a report drafted in the chat is saved through the change path: drafted with the asking person's metric
rights, previewed in plain words, saved only after their yes, checked again on the server, and taken back like any
other change (ADR-0154)."""
import copy
import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest

OPERATE = Path(__file__).resolve().parents[2]
ROOT = OPERATE.parents[1]
for _p in (ROOT / "services/blueprint/events", OPERATE.parent, OPERATE / "tests/chat", OPERATE / "tests/change", OPERATE):
    sys.path.insert(0, str(_p))

from metrics import MetricService, default_registry  # noqa: E402
from agui.ports import Principal  # noqa: E402
from change import ChangeRefused, ChangeService  # noqa: E402
from change.edits import MAX_REPORTS  # noqa: E402
from change.policy import check_new_report  # noqa: E402
from chat import ChatService, IntentRouterAdapter, MemoryChatStore  # noqa: E402
from chat_helpers import Factory, collect, texts  # noqa: E402
from helpers import SESSION, TENANT, Clock, FakeBlueprints, ScriptedDrafter, blueprint, change_decision, confirm_decision, make  # noqa: E402
from metrics import Principal as Reader  # noqa: E402
from reports import ReportBuilder, ReportError  # noqa: E402
from reports.errors import CODES  # noqa: E402
from reports.save import METRIC_NAMES, ReportRefused, wire_report_save  # noqa: E402
from router import IntentRouter  # noqa: E402
from runtime import SequentialIds  # noqa: E402
from toolapi.errors import load_catalog  # noqa: E402
from readroutes.core import MAX_LIST  # noqa: E402

ENTRIES = {e["id"]: e for e in load_catalog()["entries"]}
OWNER = Principal(TENANT, "u1", ("owner",), SESSION)
ASK, ASK_AR = "Create a report of monthly sales", "أنشئ تقرير المبيعات الشهرية"
GOOD = {"id": "monthly_sales", "kind": "report", "labels": {"ar": "المبيعات الشهرية", "en": "Monthly sales"},
        "metrics": [{"ref": "sales.revenue", "display": "kpi"}, {"ref": "finance.receivables_outstanding"}],
        "visibleToRoles": ["owner", "accountant"]}
REPORT = change_decision()
REPORT = dataclasses.replace(REPORT, reasons=("needs_confirmation", "report_object"))


class World:
    def __init__(self, draft=GOOD, bp=None, allowed=("owner",), **switch):
        self.clock, self.bps, self.audit, self.asked = Clock(), FakeBlueprints(bp), [], []
        self.registry = default_registry()

        def drafter(principal, text, catalog):
            self.asked.append((principal, text, [m["id"] for m in catalog]))
            if isinstance(draft, Exception):
                raise draft
            return copy.deepcopy(draft)
        self.builder = ReportBuilder(MetricService(self.registry, lambda t: []), drafter, blueprint=self.bps.current)
        self.port = wire_report_save(self.builder, blueprints=self.bps, drafter=ScriptedDrafter([]), clock=self.clock,
                                     allowed_roles=set(allowed), audit=self.audit.append,
                                     **(switch or {"save_reports": True}))
        self.chat = ChatService(store=MemoryChatStore(), runtime_factory=Factory(), ids=SequentialIds(),
                                clock=self.clock, router=IntentRouterAdapter(IntentRouter()), change=self.port)
        self.n, self.sid = 0, None

    def say(self, text, principal=OWNER):
        self.sid = self.sid or self.chat.open_session(principal).session_id
        self.n += 1
        return texts(collect(self.chat.send(principal, self.sid, f"msg-{self.n:04d}-abcdef", text)))

    def propose(self, principal=OWNER, locale="en"):
        return self.port.propose(principal, SESSION, ASK, REPORT, locale)

    def confirm(self, preview, principal=OWNER):
        return self.port.confirm(principal, SESSION, confirm_decision("yes", preview, self.clock))


def refused(code, fn, *a, **k):
    with pytest.raises(ChangeRefused) as e:
        fn(*a, **k)
    assert e.value.code == code, e.value.code
    return e.value


# ---- from the chat to the change path ------------------------------------------------------------------------------
def test_a_report_asked_for_in_the_chat_is_shown_first_and_saved_only_after_yes():
    w = World()
    shown = w.say(ASK)
    for part in ("Kind: report", "Monthly sales", "المبيعات الشهرية", "Sales revenue", "Receivables outstanding", "Owner",
                 "Accountant", "whole company"):
        assert part in shown, (part, shown)
    assert "null" not in shown and "{" not in shown and "/reports/" not in shown  # words, not the raw definition
    assert w.bps.submitted == []  # nothing is saved before the yes
    assert "Applied" in w.say("yes")
    tenant, diff, _ = w.bps.submitted[0]
    assert tenant == TENANT and [o["pointer"] for o in diff["ops"]] == ["/reports/monthly_sales"]
    saved = diff["ops"][0]["after"]
    assert saved == {**GOOD, "provenance": {"source": "interview", "ref": "report_builder", "humanEdited": False}}
    assert w.bps.calls[0]["actor"]["subject"] == "u1" and w.bps.calls[0]["actor"]["roles"] == ["owner"]
    assert [a["kind"] for a in w.audit] == ["change.proposed", "change.applied"] and "Monthly" not in str(w.audit)


def test_the_same_in_arabic():
    w = World()
    shown = w.say(ASK_AR)
    for part in ("النوع: تقرير", "المبيعات الشهرية", "إيرادات المبيعات", "الشركة كلها", METRIC_NAMES["sales.revenue"]["ar"]):
        assert part in shown, (part, shown)
    assert "Sales revenue" not in shown
    w.say("نعم")
    assert len(w.bps.submitted) == 1


@pytest.mark.parametrize("answer", ["no", "show me the sales", "لا"])
def test_any_other_answer_saves_nothing_and_a_later_yes_is_void(answer):
    w = World()
    w.say(ASK)
    w.say(answer)
    w.say("yes")
    assert w.bps.submitted == []


def test_the_drafter_gets_the_words_and_only_the_metrics_this_person_may_read():
    w = World(allowed=("owner", "sales_rep"))
    w.propose()
    principal, text, ids = w.asked[0]
    assert (principal.tenant_id, principal.user_id, principal.role_ids) == (TENANT, "u1", frozenset({"owner"}))
    assert text == ASK and "sales.revenue" in ids
    rep = Principal(TENANT, "u2", ("sales_rep",), SESSION)  # may change the setup here, but reads no metric
    e = refused("RPT-002", w.propose, rep)
    assert e.text("en") == ENTRIES["report_no_metrics_available"]["messages"]["en"] and len(w.asked) == 1


@pytest.mark.parametrize("ask,words", [(ASK, "Reports cannot be saved from the chat yet"), (ASK_AR, "لا يمكن حفظ التقارير")])
def test_with_the_switch_off_the_chat_says_so_and_offers_nothing_to_confirm(ask, words):
    w = World(save_reports=False)
    said = w.say(ask)
    assert words in said and "Monthly sales" not in said and w.asked == []
    w.say("yes")
    assert w.bps.submitted == [] and w.port._changes.store.active(TENANT, "u1", w.sid) is None


def test_with_the_switch_off_a_role_without_setup_rights_hears_the_same():
    w = World(save_reports=False)
    said = w.say(ASK, Principal(TENANT, "u3", ("accountant",), "tok"))
    assert said == ChangeRefused("change_report_save_off").text("en") and w.asked == []  # nobody can save one yet


@pytest.mark.parametrize("value", [None, "true", 1])
def test_only_true_turns_saving_on(value):
    refused("change_report_save_off", World(save_reports=value).propose)


def test_a_host_that_sets_nothing_saves_no_report():
    w = World()
    port = wire_report_save(w.builder, blueprints=w.bps, drafter=ScriptedDrafter([]), clock=w.clock, allowed_roles={"owner"})
    refused("change_report_save_off", port.propose, OWNER, SESSION, ASK, REPORT)
    assert w.asked == []


def test_saving_switched_off_between_the_preview_and_the_yes_saves_nothing():
    w = World()
    pv = w.propose()
    w.port._changes.save_reports = False
    refused("change_report_save_off", w.confirm, pv)
    assert w.bps.calls == []


def test_who_may_not_change_the_setup_may_not_save_and_no_model_is_asked():
    w = World()
    reply = w.say(ASK, Principal(TENANT, "u3", ("accountant",), "tok"))
    assert "save a report" in reply and w.asked == [] and w.bps.submitted == []
    refused("change_no_permission", w.port.propose, Principal(TENANT, "u3", ("accountant",), SESSION), SESSION,
            "rename the phone field", change_decision())


def test_only_a_change_turn_that_asks_for_a_confirmation_can_save():
    w = World()
    bad = dataclasses.replace(REPORT, requires_confirmation=False)
    refused("change_not_change_mode", w.port.propose, OWNER, SESSION, ASK, bad)
    assert w.asked == []


def test_other_changes_still_go_to_the_ordinary_change_drafter():
    w = World()
    refused("change_draft_failed", w.port.propose, OWNER, SESSION, "rename the phone field", change_decision())
    assert w.asked == []


# ---- rights, asked again on the server -----------------------------------------------------------------------------
def test_a_metric_right_lost_between_preview_and_yes_stops_the_save():
    w = World()
    pv = w.propose()
    m = w.registry["finance.receivables_outstanding"]
    w.registry[m.id] = dataclasses.replace(m, roles=frozenset({"accountant"}))
    e = refused("RPT-004", w.confirm, pv)
    assert w.bps.calls == [] and e.text("ar") == ENTRIES["report_metric_not_permitted"]["messages"]["ar"]
    assert w.audit[-1]["kind"] == "change.refused" and w.audit[-1]["code"] == "RPT-004"


def test_a_reader_who_lost_a_metric_between_preview_and_yes_stops_the_save():
    w = World()
    pv = w.propose()
    m = w.registry["sales.revenue"]
    w.registry[m.id] = dataclasses.replace(m, roles=frozenset({"owner"}))
    refused("RPT-005", w.confirm, pv)
    assert w.bps.calls == []


def test_the_person_who_says_yes_needs_the_metric_rights_themselves():
    w = World(allowed=("owner", "sales_rep"))
    pv = w.propose()
    refused("RPT-004", w.confirm, pv, Principal(TENANT, "u1", ("sales_rep",), SESSION))
    assert w.bps.calls == []


@pytest.mark.parametrize("patch,code", [
    ({"visibleToRoles": ["owner", "sales_rep"]}, "RPT-005"), ({"metrics": [{"ref": "sales.secret"}]}, "RPT-004"),
    ({"labels": {"ar": "x", "en": "Sales 9,999"}}, "RPT-001"), ({"entity": "sales_invoice"}, "RPT-001"),
    ({"filters": [{"field": "customer", "type": "link"}]}, "RPT-009"), ({"schedule": {"frequency": "daily"}}, "RPT-009"),
    ({"metrics": [{"ref": "sales.revenue", "groupBy": ["customer"]}]}, "RPT-009")])
def test_a_refused_draft_is_told_in_the_catalogs_words_and_leaves_nothing_to_confirm(patch, code):
    w = World({**GOOD, **patch})
    assert w.say(ASK) == ENTRIES[f"report_{CODES[code]}"]["messages"]["en"]
    w.say("yes")
    assert w.bps.submitted == []


def test_a_failing_drafter_is_a_coded_refusal_without_its_text():
    assert World(RuntimeError("provider says: secret")).say(ASK) == ENTRIES["report_draft_failed"]["messages"]["en"]


@pytest.mark.parametrize("code", sorted(CODES))
def test_every_report_code_has_its_own_words_in_both_languages(code):
    e, entry = ReportRefused(code), ENTRIES[f"report_{CODES[code]}"]
    assert (e.code, e.text("en"), e.text("ar-SA")) == (code, entry["messages"]["en"], entry["messages"]["ar"])


@pytest.mark.parametrize("code", ["RPT-999", None, 4, "sales.revenue"])
def test_an_unknown_report_code_says_only_that_changes_are_unavailable(code):
    e = ReportRefused(code)
    assert e.code == "change_unavailable" and e.text("en") == ChangeRefused("change_unavailable").text("en")


# ---- a report of one branch (ADR-0168) -----------------------------------------------------------------------------
HEAD_OFFICE = [{"field": "branch_id", "type": "select", "default": "hq_riyadh"}]
BRANCH = {**GOOD, "id": "head_office_sales", "labels": {"ar": "مبيعات المقر", "en": "Head office sales"},
          "metrics": [{"ref": "sales.revenue"}], "filters": {"branch": "Head office"}}  # the words of the person


def place(bid, en, ar):
    return {"id": bid, "kind": "branch", "labels": {"ar": ar, "en": en}}


TWO = [place("hq_a", "Head office A", "المقر أ"), place("hq_b", "Head office B", "المقر ب")]


@pytest.mark.parametrize("ask,parts,absent", [
    (ASK, ("branch Head office - Riyadh only", "without a branch, or of a branch that is no longer in the setup", "not sent out by itself"), "has no filter"),
    (ASK_AR, ("تخص فرع المقر الرئيسي - الرياض فقط", "من دون فرع", "لم يعد ضمن إعداد الشركة", "لا يُرسل"), "ليس في التقرير تصفية")])
def test_a_report_of_one_branch_says_so_before_the_yes_and_is_saved_with_it(ask, parts, absent):
    w = World(BRANCH)
    shown = w.say(ask)
    assert all(p in shown for p in parts) and absent not in shown and "hq_riyadh" not in shown, shown
    assert w.bps.submitted == []
    w.say("yes")
    assert w.bps.submitted[0][1]["ops"][0]["after"]["filters"] == HEAD_OFFICE


def test_a_name_that_fits_two_branches_is_asked_about_before_anything_is_drafted_for_a_yes():
    w = World(BRANCH)
    w.bps.bp["locations"] = TWO
    shown = w.say(ASK)
    assert "Head office A" in shown and "Head office B" in shown and "Which one" in shown
    assert "المقر أ" in w.say(ASK_AR) and w.bps.submitted == []


LIMITED = [{"scope": {"type": "branch", "values": ["hq_a"]}}, {"permissions": []},
           {"permissions": [{"entity": e, "actions": ["read"], "hiddenFields": ["total"]} for e in ("sales_invoice", "credit_note")]},
           {"canUseChatActions": False}]


@pytest.mark.parametrize("now", LIMITED)
def test_who_has_no_right_to_the_figures_learns_no_branch_while_a_report_is_drafted(now):
    """Two branches fit, one does, none does, or they cannot be read: the same sentence, also for the role's own branch."""
    accountant, said = dataclasses.replace(OWNER, subject="u2", role_ids=("accountant",)), set()
    for words in ("Head office", "Head office A", "Head office B", "nowhere", None):
        w = World({**BRANCH, "filters": {"branch": words}}, allowed=("owner", "accountant"))
        w.bps.bp["locations"] = copy.deepcopy(TWO) if words else [{"id": "hq_a", "kind": "branch"}]
        next(r for r in w.bps.bp["roles"] if r["id"] == "accountant").update(copy.deepcopy(now))
        said.add(refused("RPT-011", w.propose, accountant).text("en"))
        if words == "Head office":
            assert "Head office B" in refused("RPT-013", w.propose).text("en")  # the owner is asked back
    assert len(said) == 1 and "ffice" not in said.pop()


@pytest.mark.parametrize("now", LIMITED)
def test_a_right_that_is_taken_away_after_the_preview_stops_the_save_of_a_report_of_one_branch(now):
    w = World(BRANCH)
    pv, setup = w.propose(), w.bps.current(TENANT)
    next(r for r in setup["roles"] if r["id"] == "owner").update(copy.deepcopy(now))
    w.builder._blueprint = lambda tenant: setup
    refused("RPT-011", w.confirm, pv)
    assert w.bps.calls == []


def test_a_branch_that_leaves_the_setup_after_the_preview_stops_the_save():
    w = World(BRANCH)
    pv = w.propose()
    w.builder._blueprint = lambda tenant: {**w.bps.current(tenant), "locations": []}
    refused("RPT-012", w.confirm, pv)
    assert w.bps.calls == []


def test_a_branch_nobody_can_name_is_not_put_up_for_a_yes():
    w = World(BRANCH)
    checks = w.port._changes.reports
    with pytest.raises(KeyError):
        checks.describe({**BRANCH, "filters": [{**HEAD_OFFICE[0], "default": "gone"}]}, {"roles": {}, "branches": {}}, "en")


@pytest.mark.parametrize("filters", [[], HEAD_OFFICE * 2, [{**HEAD_OFFICE[0], "field": "customer_id"}], [{**HEAD_OFFICE[0], "type": "text"}],
                                     [{**HEAD_OFFICE[0], "default": None}], [{**HEAD_OFFICE[0], "op": "neq"}], {"branch_id": "hq_riyadh"}, None])
def test_the_policy_takes_one_branch_and_no_other_filter(filters):
    check_new_report({"ops": [{**ADDED, "after": {**FULL, "filters": HEAD_OFFICE}}]}, "monthly_sales")
    refused("change_forbidden_path", check_new_report, {"ops": [{**ADDED, "after": {**FULL, "filters": filters}}]}, "monthly_sales")


# ---- the change path's own guards ----------------------------------------------------------------------------------
class Yes:
    """A report check that passes everything: what is left is the change path's own policy."""
    def check(self, principal, report):
        return None

    def describe(self, report, role_names, locale):
        return ("a report",)


FULL = {**GOOD, "provenance": {"source": "interview", "ref": "report_builder", "humanEdited": False}}


def service(reports, bp=None):
    bps = FakeBlueprints(bp)
    return ChangeService(blueprints=bps, drafter=ScriptedDrafter([]), clock=Clock(), allowed_roles={"owner"},
                         reports=reports, save_reports=True), bps


@pytest.mark.parametrize("extra", [{"entity": "sales_invoice"}, {"filters": []}, {"schedule": {"frequency": "daily"}},
                                   {"metrics": [{"ref": "sales.revenue", "groupBy": ["customer"]}]}])
def test_the_policy_takes_only_metrics_names_and_readers(extra):
    svc, _ = service(Yes())
    svc.propose_report(OWNER, SESSION, FULL, REPORT)
    with pytest.raises(ChangeRefused) as e:
        svc.propose_report(OWNER, SESSION, {**FULL, **extra}, REPORT)
    assert e.value.code in ("change_forbidden_path", "change_invalid_blueprint")
    assert svc.store.active(TENANT, "u1", SESSION).edits[0].value == FULL  # the refused one never became the pending one


ADDED = {"op": "add", "path": ["reports", "monthly_sales"], "schemaPath": "/reports/*", "after": FULL}


@pytest.mark.parametrize("ops", [
    [], [ADDED, ADDED], [{**ADDED, "op": "replace"}], [{**ADDED, "path": ["reports", "other"]}],
    [{**ADDED, "schemaPath": "/roles/*"}], [{**ADDED, "after": None}], [{**ADDED, "after": {**FULL, "schedule": {}}}],
    [{**ADDED, "after": {**FULL, "metrics": [{"ref": "sales.revenue", "groupBy": ["customer"]}]}}]])
def test_the_policy_refuses_any_diff_but_the_one_new_report(ops):
    check_new_report({"ops": [ADDED]}, "monthly_sales")
    refused("change_forbidden_path", check_new_report, {"ops": ops}, "monthly_sales")


@pytest.mark.parametrize("provenance", [None, {"source": "manual", "humanEdited": True}])
def test_only_a_report_the_builder_marked_passes_its_check(provenance):
    w, who = World(), Reader(TENANT, "u1", frozenset({"owner"}))
    w.builder.check_save(who, FULL)
    with pytest.raises(ReportError) as e:
        w.builder.check_save(who, {**FULL, "provenance": provenance})
    assert e.value.code == "RPT-001"


def test_without_a_report_check_no_report_is_saved():
    svc, _ = service(None)
    refused("change_unavailable", svc.propose_report, OWNER, SESSION, FULL, REPORT)


def test_a_check_that_breaks_refuses():
    class Broken(Yes):
        def check(self, principal, report):
            raise RuntimeError("down")
    refused("change_unavailable", service(Broken())[0].propose_report, OWNER, SESSION, FULL, REPORT)


@pytest.mark.parametrize("words", [RuntimeError("down"), ()])
def test_a_preview_that_cannot_be_written_leaves_nothing_to_confirm(words):
    class Mute(Yes):
        def describe(self, report, role_names, locale):
            if isinstance(words, Exception):
                raise words
            return words
    svc, _ = service(Mute())
    refused("change_preview_failed", svc.propose_report, OWNER, SESSION, FULL, REPORT)
    assert svc.store.active(TENANT, "u1", SESSION) is None


@pytest.mark.parametrize("edit", [
    {"op": "add", "path": ["reports"], "value": FULL}, {"op": "add_report", "path": ["reports"], "value": FULL},
    {"op": "add", "path": ["reports"], "value": FULL, "report": True},
    {"op": "add", "path": ["reports"], "value": {"id": "x1", "kind": "report"}}])
def test_the_ordinary_change_drafter_still_cannot_add_a_report(edit):
    svc, bps, *_ = make([edit])
    with pytest.raises(ChangeRefused) as e:
        svc.propose(OWNER, SESSION, "add a report", change_decision())
    assert e.value.code in ("change_forbidden_path", "change_draft_invalid") and bps.submitted == []


def test_a_stored_report_that_was_changed_after_the_preview_is_not_saved():
    w = World()
    pv = w.propose()
    prop = w.port._changes.store.active(TENANT, "u1", SESSION)
    prop.edits[0].value["visibleToRoles"].remove("accountant")
    refused("change_tampered", w.confirm, pv)
    assert w.bps.calls == []


def test_a_taken_id_gets_a_number_and_a_taken_name_is_refused():
    bp = blueprint()
    bp["reports"].append({**FULL, "labels": {"ar": "آخر", "en": "Other"}})
    w = World(bp=bp)
    w.confirm(w.propose())
    assert w.bps.submitted[0][1]["ops"][0]["pointer"] == "/reports/monthly_sales_2"
    bp["reports"][-1]["labels"] = {"ar": "آخر", "en": " monthly  SALES"}
    assert "already" in World(bp=bp).say(ASK)


@pytest.mark.parametrize("name", ["Monthly\u200b sales", "MONTHLY SÁLES", "Monthly\tsales"])
def test_a_name_that_only_looks_different_is_taken(name):
    bp = blueprint()
    bp["reports"].append({**FULL, "id": "other", "labels": {"ar": "آخر", "en": name}})
    refused("change_report_exists", World(bp=bp).propose)


@pytest.mark.parametrize("kind,en,ar", [("report", "Kind: report", "النوع: تقرير"),
                                        ("dashboard", "Kind: dashboard", "النوع: لوحة متابعة")])
def test_the_preview_says_whether_it_is_a_report_or_a_dashboard(kind, en, ar):
    w = World({**GOOD, "kind": kind})
    assert w.propose().lines[0] == en and w.propose(locale="ar").lines[0] == ar


def test_a_company_can_have_a_hundred_reports_and_is_told_so():
    def held(n):
        bp = blueprint()
        bp["reports"] += [{**FULL, "id": f"r_{i:03d}", "labels": {"ar": f"تقرير {i}", "en": f"Report {i}"}}
                          for i in range(n - len(bp["reports"]))]
        return bp
    World(bp=held(MAX_REPORTS - 1)).propose()
    w = World(bp=held(MAX_REPORTS))
    assert "100 reports" in w.say(ASK) and w.bps.submitted == []
    assert "100 تقرير" in ChangeRefused("change_report_limit").text("ar")
    assert MAX_REPORTS == MAX_LIST  # a saved report is always one the list can show


# ---- a rename keeps the rules of the save ----------------------------------------------------------------------------
def rename(value, path=("labels", "en"), others=()):
    bp = blueprint()
    bp["reports"] += [copy.deepcopy(FULL), *others]
    svc, bps, _, clock, _ = make([{"op": "set", "path": ["reports", "monthly_sales", *path], "value": value}], bp=bp)
    return svc, bps, clock


def test_a_rename_shows_the_old_and_the_new_name_and_is_saved_after_yes():
    svc, bps, clock = rename("Sales by month")
    pv = svc.propose(OWNER, SESSION, "x", change_decision())
    assert pv.lines == ('English name of the report: now "Monthly sales", new "Sales by month"',)
    svc.confirm(OWNER, SESSION, confirm_decision("yes", pv, clock))
    assert len(bps.submitted) == 1
    ar = rename("مبيعات الشهر", ("labels", "ar"))[0].propose(OWNER, SESSION, "x", change_decision(), "ar").lines[0]
    assert "المبيعات الشهرية" in ar and "مبيعات الشهر" in ar and "اسم التقرير بالعربية" in ar


@pytest.mark.parametrize("name", ["Sales 9,999,999", "Sales 2026", "Up 5%", "Two million", "٩٩٩٩ ريال", "..."])
def test_a_rename_that_reads_like_a_result_or_hides_the_report_is_refused(name):
    e = refused("change_report_name", rename(name)[0].propose, OWNER, SESSION, "x", change_decision())
    assert "Choose another name" in e.text("en") and "اختر" in e.text("ar")


def test_a_rename_cannot_add_a_language_the_report_screens_do_not_have():
    refused("change_report_name", rename({**FULL["labels"], "fr": "Ventes"}, ("labels",))[0].propose, OWNER, SESSION, "x", change_decision())


@pytest.mark.parametrize("name", ["Sales overview", " sales  OVERVIEW", "Sales\u200b overview"])
def test_a_rename_to_the_name_of_another_report_is_refused(name):
    refused("change_report_exists", rename(name)[0].propose, OWNER, SESSION, "x", change_decision())


def test_a_setup_without_a_reports_part_needs_the_full_review():
    bp = blueprint()
    del bp["reports"]  # the compiler builds no step for a whole new part, so an apply could only fail
    for role in bp["roles"]:
        role.get("homeView", {}).pop("reports", None)
    refused("change_needs_review", World(bp=bp).propose)


def test_the_preview_shows_every_reader_and_figure_and_hides_no_text():
    bp = blueprint()
    next(r for r in bp["roles"] if r["id"] == "accountant")["labels"]["en"] = "Accountant‮x"
    w = World(bp=bp)
    pv = w.propose()
    assert "Accountant\\u202ex" in "\n".join(pv.lines)  # a hidden direction mark is shown, never obeyed
    assert json.loads(pv.ops[0]["after"]) == FULL  # the machine view carries the whole definition too


def test_every_metric_has_a_name_in_both_languages():
    assert set(METRIC_NAMES) == set(default_registry())
    assert all(set(n) == {"en", "ar"} and all(n.values()) for n in METRIC_NAMES.values())


# ---- undo, and the host's import order -----------------------------------------------------------------------------
def test_a_saved_report_is_applied_and_taken_back_like_any_other_change():
    """The diff the chat hands over, through the real compiler and the contract's fake adapter. The real engine adapter
    still refuses such a report at plan, which this test cannot show: saving is off until then (ADR-0154, decision 9)."""
    sys.path.insert(0, str(ROOT / "services/blueprint/tests/compiler"))
    import cmp_helpers as H
    from adapter import testkit as tk
    from adapter.fake import ADAPTER_ID
    from adapter.harness import FakeHarness
    from bpdiff import apply
    from compiler import compile_blueprint
    base, mp, mans = H.blueprint(), H.mapping(), copy.deepcopy(H.manifests())
    base["meta"]["engineTarget"]["adapter"] = mp["engine"]["adapter"] = ADAPTER_ID
    for m in mans:
        m["engineCompatibility"]["adapter"] = ADAPTER_ID
    for e in base["entities"]:
        e["fields"] = [f for f in e["fields"] if f["type"] != "attachment"]
    w = World(bp=base)
    w.say(ASK)
    w.say("yes")
    target = apply(w.bps.submitted[0][1], base)
    target["meta"]["revision"] = base["meta"]["revision"] + 1
    reg = H.registry(mans)
    first = compile_blueprint(base, reg, mp, environment="sandbox").artifact
    fwd = compile_blueprint(target, reg, mp, environment="sandbox", base=base).artifact
    assert [s["kind"] for s in fwd["steps"]] == ["report.upsert"]
    assert [s["kind"] for s in fwd["inverse"]["steps"]] == ["report.disable"]
    h = FakeHarness()
    assert tk.provision(h, blueprint_id=base["meta"]["id"], target=first["engineTarget"], site_class="sandbox")["ok"]
    assert tk.apply_artifact(h, first)["result"]["status"] == "applied"
    before = tk.export(h)["exportHash"]
    assert tk.apply_artifact(h, fwd)["result"]["status"] == "applied" and tk.export(h)["exportHash"] != before
    assert tk.rollback(h, fwd)["result"]["status"] == "applied" and tk.export(h)["exportHash"] == before


@pytest.mark.parametrize("first", ["chat", "change", "reports.save"])
def test_loading_the_chat_or_the_change_path_first_does_not_hide_the_metric_layer(first):
    code = ("import sys, importlib; sys.path[:0] = sys.argv[2:]; importlib.import_module(sys.argv[1]);"
            "from metrics import default_registry; from reports import ReportBuilder")
    paths = [str(p) for p in (OPERATE, OPERATE.parent, ROOT / "services/blueprint/events")]
    run = subprocess.run([sys.executable, "-c", code, first, *paths], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-400:]
