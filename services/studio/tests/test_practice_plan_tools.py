"""WEB-062, slice E2: what the assistant may do, search as one role, and the accountant's view, each worked out from the approved plan.
Each rule has a test that fails without it."""
from __future__ import annotations

import copy
import json
import logging
import random
import re
import traceback
from collections import Counter

import pytest

from studio_testlib import REPO
from test_practice import digest_of, plan, sample_month
from test_practice_records import COUNTRIES, PLANS, changed, company_records
from services.studio.practice import PracticeError
from services.studio.practice.accountant import accountant_rows
from services.studio.practice.build import make_tools
from services.studio.practice.find import _names_only, find
from services.discovery.accountant_view import build_review
from services.operate.toolapi.generate import generate_tool_api
from services.studio.practice import practise
from services.studio.practice.tool_list import _assistant, tool_rows
from services.studio.server import ENGINE_NAME
from services.operate.toolapi.calls import CallRequest, _gate
from services.operate.toolapi.transition_call import narrow_transition
from runtime.allowlist import resolve_allowlist

UAE = PLANS["ae, registered"]
FIXTURES = REPO / "web/app/src/practice-tools"


def tools(bp):
    return tool_rows(bp, approved_digest=digest_of(bp))


def accountant(bp):
    return accountant_rows(bp, approved_digest=digest_of(bp))


def search(text, role="owner", bp=UAE, records=None):
    return find(bp, records or company_records(bp, sample_month(bp)), role=role, text=text, approved_digest=digest_of(bp))


def names(out):
    return [h["name"]["en"] for h in out["hits"]]


def actions(out):
    return [a for t in out["types"] for a in t["actions"]]


# ---- all three answers

def every_answer(bp):
    return [tools(bp), accountant(bp), search("al", bp=bp), search("sugar", "purchasing", bp)]


ASKED = {"tools": lambda bp, digest: tool_rows(bp, approved_digest=digest), "accountant": lambda bp, digest: accountant_rows(bp, approved_digest=digest),
         "search": lambda bp, digest: find(bp, company_records(bp, sample_month(bp)), role="owner", text="sugar", approved_digest=digest)}


@pytest.mark.parametrize("ask", ASKED.values(), ids=ASKED)
@pytest.mark.parametrize("digest", [lambda: digest_of(plan(limit="50000")), lambda: None, lambda: ""], ids=["another plan", "no approval", "empty"])
def test_a_plan_that_is_not_the_approved_one_gives_nothing(ask, digest):
    with pytest.raises(PracticeError) as e:
        ask(UAE, digest())
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "plan: not the approved one")
    assert ask(UAE, digest_of(UAE))["standIn"] is True


@pytest.mark.parametrize("ask", [tool_rows, accountant_rows, find])
def test_the_digest_of_the_approval_has_no_default(ask):
    with pytest.raises(TypeError):
        ask(UAE, **({"records": {}, "role": "owner", "text": "sugar"} if ask is find else {}))


KEYS = {"standIn", "realSystemBuilt", "company", "en", "ar", "roles", "total", "assistant", "levels", "types", "label", "actions", "level", "approvers",
        "notAsked", "conditional", "moves", "person", "role", "sees", "hits", "kind", "type", "id", "name", "matched", "sections", "title", "text", "rows", "value",
        "note", "rules", "applies", "when", "steps", "mode", "hours", "then"}
INSIDE = re.compile(r"^[a-z]+(_[a-z0-9]+)+$|\b[a-z_]{2,}\.[a-z_]{2,}\b|\bR[0-4]\b|[0-9a-f]{32}|schema|digest|tenant|judge", re.IGNORECASE)


@pytest.mark.parametrize("name", ["ae, registered", "sa, registered", "eg, registered", "qa, not registered", "all parts off"])
def test_no_internal_name_id_digest_or_schema_leaves_the_server(name):
    def walk(v, key=""):
        if isinstance(v, dict):
            assert set(v) <= KEYS
            [walk(x, k) for k, x in v.items()]
        elif isinstance(v, list):
            [walk(x, key) for x in v]
        elif isinstance(v, str):
            assert v and not INSIDE.search(v), (key, v)
    for out in every_answer(PLANS[name]):
        walk(out)
        assert (out["standIn"], out["realSystemBuilt"]) == (True, False)
        assert not ENGINE_NAME.search(json.dumps(out, ensure_ascii=False))


def test_two_plans_give_two_answers():
    small, large = plan(limit="50000", no=("q_quotes",)), plan(limit="75000")
    assert tools(small)["total"] < tools(large)["total"] and accountant(small)["sections"] != accountant(large)["sections"]
    assert "75,000.00" in json.dumps(accountant(large)) and "50,000.00" in json.dumps(accountant(small))
    other = plan(name_en="Blue Door Trading", name_ar="الباب الأزرق للتجارة")
    assert [f(other)["company"] for f in (tools, accountant)] == [{"en": "Blue Door Trading", "ar": "الباب الأزرق للتجارة"}] * 2


# ---- what the assistant may do

@pytest.mark.parametrize("branches", [2, 50])
@pytest.mark.parametrize("country, currency", COUNTRIES)
def test_the_counts_add_up(country, currency, branches):
    out = tools(changed({}, country, currency, branches=branches))
    every = actions(out)
    assert out["total"] == sum(out["levels"]) == len(every) == 91 and out["levels"] == [31, 38, 7, 8, 7]
    assert [sum(a["assistant"] == w for a in every) for w in ("reads", "never")] == [31, 15]
    assert out["levels"] == [sum(a["level"] == n for a in every) for n in range(5)]
    assert out["assistant"] == sum(a["assistant"] != "never" for a in every) == 76


@pytest.mark.parametrize("name", PLANS)
def test_what_the_assistant_may_do_is_what_the_plan_says(name):
    bp = PLANS[name]
    out, made = tools(bp), make_tools(bp)["tools"]
    assert out["total"] == len(made) and out["assistant"] == sum(t["agent_creatable"] and t["risk_class"] < "R3" for t in made)
    assert all(a["assistant"] == "never" for a in actions(out) if a["level"] >= 3)   # the contract refuses an agent at R3 and above
    assert all((a["assistant"] == "reads") == (a["level"] == 0) for a in actions(out))
    assert all(a["assistant"] == "asks" for a in actions(out) if a["level"] == 2 and a["assistant"] != "never")
    alone = sum(t["agent_creatable"] and t["risk_class"] == "R1" and not t["approval"]["agent_required"] for t in made)
    assert sum(a["assistant"] == "does" for a in actions(out)) == alone
    used = {i for a in actions(out) for i in a["roles"] + a["approvers"]}
    assert used == set(range(len(out["roles"]))) and all(a["roles"] for a in actions(out))


@pytest.mark.parametrize("name", PLANS)
def test_every_row_is_a_tool_of_the_generator_with_its_level_and_its_people(name):
    bp = PLANS[name]
    made = generate_tool_api(bp).definition_set()["tools"]
    types = {e["id"]: e["labels"]["en"] for e in bp["entities"]} | {None: "The whole company"}
    role = {r["id"]: r["labels"]["en"] for r in bp["roles"]}
    expected = Counter((types[t["entity"]], int(t["risk_class"][1]), not t["agent_creatable"] or t["risk_class"] > "R2",
                        tuple(sorted(role[r] for r in t["requires"]["roles"])),
                        tuple(sorted(role[r] for r in t["approval"]["approver_roles"]))) for t in made)
    out = tools(bp)
    people = lambda at: tuple(sorted(out["roles"][i]["en"] for i in at))
    assert Counter((t["label"]["en"], a["level"], a["assistant"] == "never", people(a["roles"]), people(a["approvers"]))
                   for t in out["types"] for a in t["actions"]) == expected


@pytest.mark.parametrize("name", PLANS)
def test_the_words_of_each_level_fit_its_actions(name):
    """`demoTools.level` in the message files says what each level does. A new kind of action must not hide behind an old sentence."""
    verbs = {n: {t["name"].split(".")[1] for t in make_tools(PLANS[name])["tools"] if t["risk_class"] == f"R{n}"} for n in range(5)}
    assert {t["kind"] for t in make_tools(PLANS[name])["tools"] if t["risk_class"] == "R0"} == {"read"}
    assert verbs[1] == {"create", "update", "export"} and verbs[2] <= {"submit", "cancel", "export"} and verbs[3] <= {"submit", "transition", "decide"}
    assert verbs[4] <= {"transition_cancel_invoice", "transition_mark_paid", "transition_receive_transfer", "update_bank_details", "update_contact_details", "propose_change"}


def test_an_action_names_its_people_and_its_moves():
    out = tools(plan(limit="75000"))
    say = {t["label"]["en"]: {a["label"]["en"]: a for a in t["actions"]} for t in out["types"]}
    people = [r["en"] for r in out["roles"]]
    orders = say["Sales order"]["Change its status"]
    assert [people[i] for i in orders["approvers"]] == ["Owner"] and orders["conditional"] is True and orders["assistant"] == "never"
    assert {m["label"]["en"] for m in orders["moves"] if m["person"]} == {"Approve large order", "Approve discount", "Return to draft", "Cancel approved order"}
    cancel = say["Tax invoice"]["Cancel invoice"]
    assert (cancel["level"], cancel["assistant"], [people[i] for i in cancel["roles"]], cancel["moves"]) == (4, "never", ["Owner", "General manager"], [])
    assert (say["Credit note"]["Confirm"]["conditional"], [people[i] for i in say["Credit note"]["Confirm"]["approvers"]]) == (False, ["Accountant"])
    company = say["The whole company"]
    assert {"Propose a change to the plan", "Look up a figure"} <= set(company) and "Query a metric" not in company
    assert say["Supplier"]["Change bank details"]["assistant"] == say["The whole company"]["Decide an approval"]["assistant"] == "never"


KNOWN_DIFFERENCE = "approval.agent_required"   # the page follows the contract; the chat runtime does not read this field yet (OPR-004)


@pytest.mark.parametrize("name", PLANS)
def test_the_assistant_is_given_no_more_than_the_chat_runtime_allows(name):
    """Every action of the page against the runtime's own list and its own word on a call. The one difference is named."""
    bp = PLANS[name]
    made = make_tools(bp)["tools"]
    allow = resolve_allowlist(made, [r["id"] for r in bp["roles"]])
    types = {e["id"]: e["labels"]["en"] for e in bp["entities"]} | {None: "The whole company"}
    expected, unread = Counter(), 0
    for t in made:
        calls = [{"transition_id": m["id"]} for m in t.get("transitions", [])] or [{}]
        kinds = {allow.classify(t["name"], args, False).kind for args in calls}
        if t["name"] not in allow.menu:
            assert not kinds & {"run", "propose"}, t["name"]
            state = "never"
        elif t["risk_class"] == "R0":
            state = "reads"
        elif "propose" in kinds:
            state = "asks"
        elif t["approval"]["agent_required"]:
            state, unread = "asks", unread + 1   # KNOWN_DIFFERENCE
            # the chat runtime asks for these only after it has read a record or a document
            assert {allow.classify(t["name"], args, True).kind for args in calls} == {"propose"}, t["name"]
        else:
            state = "does"
        expected[types[t["entity"]], int(t["risk_class"][1]), state] += 1
    out = tools(bp)
    assert Counter((t["label"]["en"], a["level"], a["assistant"]) for t in out["types"] for a in t["actions"]) == expected
    assert out["assistant"] == len(allow.menu)
    # the page marks every action that needs a yes, also where the chat would propose one: the call service runs none of them
    assert Counter((t["label"]["en"], a["level"]) for t in out["types"] for a in t["actions"] if a["notAsked"]) == Counter(
        {(kind, level): n for (kind, level, state), n in expected.items() if state == "asks"})
    assert unread, f"the runtime now reads {KNOWN_DIFFERENCE}: take the exception out of this test"


@pytest.mark.parametrize("name", PLANS)
def test_the_practice_page_counts_the_same_actions_as_needing_a_person(name):
    bp = PLANS[name]
    out = tools(bp)
    need = practise(bp, sample_month(bp), approved_digest=digest_of(bp))["build"]["tools"]
    assert (need["total"], need["needPerson"]) == (out["total"], out["total"] - out["assistant"])


@pytest.mark.parametrize("name", PLANS)
def test_only_a_role_kept_out_of_the_chat_is_not_named(name):
    """The page says so: the auditor reads and exports by the plan, and the plan keeps that role out of the chat."""
    bp = PLANS[name]
    named = {r["en"] for r in tools(bp)["roles"]}
    missing = [r for r in bp["roles"] if r["labels"]["en"] not in named and r["permissions"]]
    assert [r["id"] for r in missing] == ["auditor"] and not any(r.get("canUseChatActions", True) for r in missing)


# ---- search as one role

@pytest.mark.parametrize("country, currency", COUNTRIES)
def test_a_role_finds_only_what_the_plan_lets_it_see(country, currency):
    bp = changed({}, country, currency, branches=2)
    words = {lang: json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["demoSearch"]["example"] for lang in ("en", "ar")}
    for word in words.values():   # the word the page starts with shows the difference
        kinds = {role: {h["kind"] for h in search(word, role, bp)["hits"]} for role in ("owner", "accountant", "purchasing")}
        assert kinds == {"owner": {"customer", "supplier"}, "accountant": {"customer", "supplier"}, "purchasing": {"supplier"}}
    out = search(words["en"], "purchasing", bp)
    assert [s["en"] for s in out["sees"]] == ["Items", "Suppliers"] and out["role"] == "purchasing"
    assert [(r["role"], r["label"]["en"]) for r in out["roles"]] == [("owner", "Owner"), ("accountant", "Accountant"), ("purchasing", "Purchasing officer")]


def test_a_customer_is_found_in_both_languages_and_spellings():
    bp = PLANS["sa, registered"]
    english, arabic = search("Blue Window", bp=bp), search("النافذة الزرقاء", bp=bp)
    assert names(english) == names(arabic) == ["Blue Window Grocery"]
    assert arabic["hits"][0] == {"kind": "customer", "type": {"en": "Customer", "ar": "عميل"}, "id": "CUST-005", "name": {"en": "Blue Window Grocery", "ar": "بقالة النافذة الزرقاء"},
                                  "matched": [{"en": "Customer name", "ar": "اسم العميل"}]}
    assert search("شركه", bp=bp)["hits"] == search("شركة", bp=bp)["hits"] != []


def test_the_role_is_checked_against_the_plan():
    without = copy.deepcopy(UAE)
    records = company_records(UAE, sample_month(UAE))
    for role in ("general_manager", "purchasing_officer", "Owner", "", None, ["owner"], {"owner": 1}, 1):
        with pytest.raises(PracticeError) as e:
            search("sugar", role)
        assert (e.value.code, e.value.where) == ("PRACTICE-SEARCH", "role") and set(e.value.body()["error"]["message"]) == {"en", "ar"}
    # what a role may see is read from the plan, so a plan that takes a right away takes the hits away
    accountant_role = next(r for r in without["roles"] if r["id"] == "accountant")
    accountant_role["permissions"] = [p for p in accountant_role["permissions"] if p["entity"] != "supplier"]
    records = company_records(without, sample_month(without))
    assert {h["kind"] for h in search("distribution", "accountant", without, records)["hits"]} == {"customer"}
    assert {h["kind"] for h in search("distribution", "accountant")["hits"]} == {"customer", "supplier"}


def test_a_role_the_plan_does_not_have_is_not_offered(monkeypatch):
    monkeypatch.setitem(find.__globals__["ROLES"], "purchasing", "buyer")
    assert [r["role"] for r in search("sugar")["roles"]] == ["owner", "accountant"]
    with pytest.raises(PracticeError, match="PRACTICE-SEARCH role"):
        search("sugar", "purchasing")


def test_a_hidden_or_sensitive_field_is_never_in_a_hit():
    records = copy.deepcopy(company_records(UAE, sample_month(UAE)))
    records["rows"]["supplier"][0]["bank_iban"] = "AE990000000000000000077"
    assert search("AE990000000000000000077", records=records)["hits"] == []
    phone = records["rows"]["customer"][0]["phone"]
    assert phone and search(phone, records=records)["hits"] == []
    hidden = copy.deepcopy(UAE)
    for right in next(r for r in hidden["roles"] if r["id"] == "owner")["permissions"]:
        if right["entity"] == "customer":
            right["hiddenFields"] = ["phone", "customer_name"]
    shown = company_records(hidden, sample_month(hidden))
    assert search(phone, bp=hidden, records=shown)["hits"] == [] == search("Blue Window", bp=hidden, records=shown)["hits"]
    assert search("CUST-005", bp=hidden, records=shown)["hits"] == []   # a customer whose name is hidden is not listed at all


@pytest.mark.parametrize("mark", [{"standIn": False}, {"standIn": None}, {"standIn": 1}, {"realSystemBuilt": True}, {"realSystemBuilt": None}])
def test_records_that_are_not_a_stand_in_are_not_searched(mark):
    records = company_records(UAE, sample_month(UAE))
    with pytest.raises(PracticeError) as e:
        search("sugar", records={**records, **mark})
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "records: not a stand-in")


@pytest.mark.parametrize("broken", [lambda r: None, lambda r: [], lambda r: {**r, "rows": None}, lambda r: {**r, "rows": {"customer": [{}]}},
                                    lambda r: {**r, "rows": {"customer": [{"id": "C-1", "customer_name": "sugar"}]}}])
def test_records_of_a_wrong_shape_are_refused_in_plain_words(broken):
    with pytest.raises(PracticeError) as e:
        find(UAE, broken(company_records(UAE, sample_month(UAE))), role="owner", text="sugar", approved_digest=digest_of(UAE))
    assert e.value.code == "PRACTICE-PLAN"


def test_a_name_is_shown_as_the_search_read_it_without_hidden_controls():
    records = company_records(UAE, sample_month(UAE))
    records["rows"]["customer"][0]["customer_name"] = {"en": "Sug\u202ear Han\u200bd", "ar": "سكر\u2066"}
    assert search("sugar han", records=records)["hits"][0]["name"] == {"en": "Sugar Hand", "ar": "سكر"}


def test_the_digest_of_the_approval_is_compared_in_one_place():
    class Like(str):
        pass

    with pytest.raises(PracticeError):   # only a plain text is a digest, as in the rest of this package
        tool_rows(UAE, approved_digest=Like(digest_of(UAE)))


def test_the_name_is_the_only_field_left_to_search_and_the_tool_itself_is_not_changed():
    field = {"enum": ["customer_name", "phone", "vat_number"]}
    tools = [{"name": "customer.list", "input_schema": {"properties": {"filter": {"items": {"properties": {"field": field}}}}}}]
    assert _names_only(tools)[0]["input_schema"]["properties"]["filter"]["items"]["properties"]["field"]["enum"] == ["customer_name"]
    assert field["enum"] == ["customer_name", "phone", "vat_number"]


@pytest.mark.parametrize("level", [0, 1, 2])
def test_an_action_the_assistant_may_not_start_is_a_persons_at_every_level(level):
    assert _assistant({"agent_creatable": False, "approval": {"agent_required": False}}, level) == "never"


def test_only_names_are_searched():
    """The box says "Part of a name": no code, phone, e-mail, VAT number, city, rate or level of a record finds it."""
    records = company_records(UAE, sample_month(UAE))
    values = {str(v) for kind in ("customer", "supplier", "item") for r in records["rows"][kind] for k, v in r.items()
              if not k.endswith("_name") and isinstance(v, (str, int)) and 2 <= len(str(v)) <= 60}
    names_ = " ".join(f"{v['en']} {v['ar']}" for kind in ("customer", "supplier", "item") for r in records["rows"][kind] for k, v in r.items() if k.endswith("_name"))
    tried = sorted(v for v in values if not any(w in names_.lower() for w in re.split(r"\W+", v.lower()) if w))
    assert {"CUST-005", "15"} & set(tried) and len(tried) > 20
    for value in tried:
        try:
            assert search(value, records=records)["hits"] == [], value
        except PracticeError as exc:
            assert exc.where == "text"
    assert {m["en"] for h in search("Distribution")["hits"] for m in h["matched"]} == {"Customer name", "Supplier name"}


def test_at_most_twenty_results_and_two_characters_at_least():
    records = copy.deepcopy(company_records(UAE, sample_month(UAE)))
    one = records["rows"]["customer"][0]
    records["rows"]["customer"] = [{**one, "id": f"CUST-{100 + i}", "customer_name": {"en": f"Zed {i}", "ar": f"زد {i}"}} for i in range(25)]
    assert len(search("Zed", records=records)["hits"]) == 20
    with pytest.raises(PracticeError) as e:
        search("Z", records=records)
    assert e.value.body()["error"]["message"]["en"] == "Type part of a name, 2 to 60 characters long, with letters or digits."


def test_records_of_another_plan_are_refused():
    other = plan(limit="50000")
    with pytest.raises(PracticeError, match="PRACTICE-PLAN records"):
        search("sugar", records=company_records(other, sample_month(other)))


@pytest.mark.parametrize("text", ["zanzibarquery", "zanzibarquery" * 5, "z", "!!zanzibarquery!!", "zanzibarquery " + "\u202e"])
def test_the_words_are_never_logged_stored_or_sent_back(text, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    records = company_records(UAE, sample_month(UAE))
    before, inside = copy.deepcopy(records), {k: repr(v) for k, v in find.__globals__.items()}
    try:
        said = json.dumps(search(text, records=records), ensure_ascii=False)
    except PracticeError as exc:
        said = "".join(traceback.format_exception(exc)) + json.dumps(exc.body(), ensure_ascii=False) + repr(exc.args)
    kept = "".join(r.getMessage() + repr(r.args) for r in caplog.records) + "".join(capsys.readouterr())
    assert text.strip("!\u202e ") not in said + kept or text == "z"
    assert records == before and inside == {k: repr(v) for k, v in find.__globals__.items()}


def test_an_odd_text_is_a_plain_refusal_or_an_answer(monkeypatch):
    records, dice = company_records(UAE, sample_month(UAE)), random.Random(62)
    signs = "aبشة٣7 \t\n\0'\"<>{}%_*.-ـًَ\u200f\u202e\u2066\ufeff\U0001f600\ud800İßال"
    for text in (None, 7, ["sugar"], {"a": 1}, "", " ", "a", " a ", "ال", "!!", "x" * 61, " " * 60):
        with pytest.raises(PracticeError) as e:
            search(text, records=records)
        assert (e.value.code, e.value.where) == ("PRACTICE-SEARCH", "text")
    assert len(search("sugar" + " " * 90, records=records)["hits"]) == 1   # spaces around it do not count
    # the plan stays the same: it is checked and its tools are made once
    monkeypatch.setitem(find.__globals__, "make_tools", lambda _, made=make_tools(UAE): made)
    monkeypatch.setitem(find.__globals__, "approved_plan", lambda *_: (UAE, ""))
    refused, digest = 0, digest_of(UAE)
    for _ in range(1000):
        try:
            text, role = "".join(dice.choice(signs) for _ in range(dice.randint(1, 64))), dice.choice(["owner", "purchasing"])
            assert len(find(UAE, records, role=role, text=text, approved_digest=digest)["hits"]) <= 20
        except PracticeError as exc:
            assert exc.where == "text"
            refused += 1
    assert 0 < refused < 1000


# ---- the accountant's view

@pytest.mark.parametrize("name", PLANS)
def test_every_plan_of_the_interview_has_an_accountants_view(name):
    out = accountant(PLANS[name])
    assert [s["title"]["en"] for s in out["sections"]] == ["Approval thresholds", "Tax and VAT", "E-invoicing", "Document numbering", "Posting rules", "Chart of accounts"]
    assert all(s["rows"] or s["rules"] or s["text"] for s in out["sections"])
    said = json.dumps(out, ensure_ascii=False).lower()
    assert not re.search(r"sign-off|signed|certified|approved|awaiting|اعتمادك|معتمد", said)   # nobody has checked anything


def test_the_accountants_view_shows_the_figures_of_the_plan():
    out = {s["title"]["en"]: s for s in accountant(changed({"q_sales_order_threshold": "75000", "q_discount_threshold": "12.5"}, "sa", "SAR", branches=2, vat_registered=True))["sections"]}
    assert {r["label"]["en"]: r["value"]["en"] for r in out["Tax and VAT"]["rows"]} == {
        "VAT registered": "Yes", "Default VAT rate": "15%", "VAT filing period": "Monthly", "Prices include VAT": "No", "Tax number": "300000000000003"}
    assert [r["value"]["en"] for r in out["E-invoicing"]["rows"]] == ["ZATCA phase 2", "Sandbox"]
    rules = {r["label"]["en"]: r for r in out["Approval thresholds"]["rules"]}
    large = rules["Large sales order approval"]
    assert large["applies"] == {"en": "Sales order: Confirm", "ar": "أمر بيع: تأكيد"} and [w["en"] for w in large["when"]] == ["Total above SAR 75,000.00"]
    assert [(s["role"]["en"], s["hours"], s["then"]["en"]) for s in large["steps"]] == [("General manager", 48, "Owner")]
    assert [w["en"] for w in rules["Discount approval"]["when"]] == ["Discount percent above 12.5%"] and rules["Credit note approval"]["when"] == []
    assert [(s["role"]["en"], s["hours"], s["then"]) for s in rules["Large purchase order approval"]["steps"]] == [("General manager", None, None), ("Owner", None, None)]
    assert {"label": {"en": "Tax invoice", "ar": "فاتورة ضريبية"}, "value": {"en": "INV-00001", "ar": "INV-00001"}} in out["Document numbering"]["rows"]
    off = {s["title"]["en"]: s for s in accountant(PLANS["ae, not registered"])["sections"]}
    assert [r["value"]["en"] for r in off["Tax and VAT"]["rows"] + off["E-invoicing"]["rows"]] == ["Not said", "None"]


def test_the_numbering_sentence_names_the_numbers_the_practice_records_really_have():
    records = json.dumps(company_records(UAE, sample_month(UAE)), ensure_ascii=False)
    section = next(s for s in accountant(UAE)["sections"] if s["title"]["en"] == "Document numbering")
    for number in ("CUST-001", "INV-0001"):   # the plan's own first numbers are CUS-00001 and INV-00001
        assert f'"{number}"' in records
        assert number in section["text"]["en"] and number in section["text"]["ar"]
    assert section["text"]["en"].startswith("The first number your plan sets for each type of record.")


@pytest.mark.parametrize("name", PLANS)
def test_the_list_of_accounts_is_said_as_it_is(name):
    bp = PLANS[name]
    said = {s["title"]["en"]: s for s in accountant(bp)["sections"]}["Chart of accounts"]["text"]
    if bp["company"]["country"] == "SA":
        assert said == {"en": "This page does not show the list of accounts. Seshna has a draft list for Saudi Arabia, outside this plan. "
                              "An accountant must sign it before a company uses real data.",
                        "ar": "لا تعرض هذه الصفحة دليل الحسابات. لدى Seshna مسودة دليل للسعودية، خارج هذه الخطة. ويجب أن يوقّع عليها محاسب قبل أن تستخدم أي شركة بيانات حقيقية."}
    else:
        assert said == {"en": "This page shows no list of accounts: your plan holds none, and the one list Seshna has is a draft for Saudi Arabia. "
                              "An accountant must sign a company's list of accounts before it uses real data.",
                        "ar": "لا تعرض هذه الصفحة دليل حسابات: ليس في خطتك دليل، والدليل الوحيد لدى Seshna مسودة خاصة بالسعودية. "
                              "ويجب أن يوقّع محاسب على دليل حسابات الشركة قبل أن تستخدم بيانات حقيقية."}


def test_the_saudi_list_of_accounts_is_still_a_draft():
    """The page calls it a draft. When the list is signed, the page's sentence has to change with it."""
    chart = json.loads((REPO / "apps/engine/compliance/ksa/sa_trading_chart_of_accounts.json").read_text(encoding="utf-8"))
    assert (chart["status"], chart["review"]) == ("draft", "unreviewed")


@pytest.mark.parametrize("name", PLANS)
def test_nothing_on_the_three_pages_speaks_of_later(name):
    later = re.compile(r"\b(yet|soon|later on|coming|will)\b|بعد\.|بعد،|بعد \w|قريب|سوف|سيتم|لاحقًا", re.IGNORECASE)
    said = [json.dumps(out, ensure_ascii=False) for out in every_answer(PLANS[name])]
    for lang in ("en", "ar"):
        messages = json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))
        said += [json.dumps(messages[block], ensure_ascii=False) for block in ("demoTools", "demoSearch", "demoAccountant")]
    for text in said:
        assert not later.search(text), later.search(text).group()


@pytest.mark.parametrize("name", PLANS)
def test_the_e_invoicing_of_the_plan_is_never_shown_as_working(name):
    bp = PLANS[name]
    mode = bp["compliance"]["eInvoicing"]["mode"]
    said = {s["title"]["en"]: s for s in accountant(bp)["sections"]}["E-invoicing"]["text"]
    if mode == "none" and bp["compliance"]["vat"]["registered"] and not bp["company"].get("vatNumber"):
        assert said == {"en": "E-invoicing is off, because your plan has no VAT number. To switch it on, give the number in the chat and approve the plan again.",
                        "ar": "الفوترة الإلكترونية متوقفة، لأن خطتك ليس فيها رقم ضريبي. لتشغيلها، اكتب الرقم في المحادثة واعتمد الخطة من جديد."}
    elif mode == "none":
        assert said is None
    elif mode == "zatca_phase2":
        assert said["en"] == ("Your plan sets phase 2, but it is not covered: the part that sends e-invoices is not in our library, and Seshna sends no invoice "
                              "to a tax authority. It has only the phase 1 QR code, which has not been checked with the authority's test tools. "
                              "“Sandbox” means the plan is set for testing, not for live invoices.")
        assert said["ar"] == ("تحدد خطتك المرحلة الثانية، لكن هذا غير مغطى: الجزء الذي يرسل الفواتير الإلكترونية ليس في مكتبتنا، ولا ترسل Seshna أي فاتورة إلى "
                              "هيئة ضريبية. المتوفر اليوم هو رمز QR للمرحلة الأولى فقط، ولم يُختبر بأدوات الاختبار لدى الهيئة. "
                              "و«تجريبي» يعني أن الخطة مضبوطة للاختبار لا للفواتير الفعلية.")
    else:
        assert said == {"en": "Your plan sets this, but it is not covered: the part that sends e-invoices is not in our library, and Seshna sends no invoice "
                              "to a tax authority. “Sandbox” means the plan is set for testing, not for live invoices.",
                        "ar": "هذا ما تحدده خطتك، لكنه غير مغطى: الجزء الذي يرسل الفواتير الإلكترونية ليس في مكتبتنا، ولا ترسل Seshna أي فاتورة إلى "
                              "هيئة ضريبية. و«تجريبي» يعني أن الخطة مضبوطة للاختبار لا للفواتير الفعلية."}
    if mode != "none":  # what the approval page says of it, without its "yet": this page speaks of today only
        for lang, yet in (("en", " yet."), ("ar", " بعد.")):
            page = json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]["gap"]
            assert page["item"]["einvoicing"][mode].split(": ")[1].removesuffix(yet) in said[lang]
            assert page["status"]["uncovered"].removesuffix(yet[:-1]).lower() in said[lang]


def test_a_vat_registration_that_nobody_spoke_of_is_not_a_no():
    """The plan then holds no registration and keeps the tax invoice and the VAT report for a person to check. Only the owner's own No,
    and a country where we found no VAT, make it an invoice."""
    def tax(bp):
        part = next(s for s in accountant(bp)["sections"] if s["title"]["en"] == "Tax and VAT")
        return part["text"], part["rows"][0]["value"]["en"], part["rows"][0]["value"]["ar"]
    words, en, ar = tax(plan())
    assert (en, ar) == ("Not said", "لم يُذكر")
    assert "keeps the tax invoice and the VAT report" in words["en"] and "no VAT registration and no e-invoicing" in words["en"]
    assert "تحتفظ الخطة بالفاتورة الضريبية وتقرير الضريبة" in words["ar"] and "لم تذكر هل" in words["ar"]
    assert tax(plan(no=("q_vat_registered",))) == (None, "No", "لا")
    assert tax(plan(country="qa", currency="QAR", no=("q_vat_registered",)))[:2] == (None, "No")
    assert tax(plan(vat_registered=True))[:2] == (None, "Yes")


def test_a_late_answer_never_goes_to_the_same_person():
    same = 0
    for bp in PLANS.values():
        said = {r["label"]["en"]: r for s_ in accountant(bp)["sections"] for r in s_["rules"]}
        for rule in (a for a in bp["approvals"] if a["labels"]["en"] in said):
            for step, shown in zip(rule["steps"], said[rule["labels"]["en"]]["steps"], strict=True):
                if step.get("timeoutHours") and step.get("escalateToRole") == step["approverRole"]:
                    same += 1
                    assert (shown["hours"], shown["then"]) == (None, None)
    assert same


def test_a_rule_of_a_record_type_that_is_not_there_is_refused(monkeypatch):
    def review(plan, **kw):
        out = build_review(plan, **kw)
        next(s_ for s_ in out["sections"] if s_["id"] == "approval_thresholds")["rules"][0]["entity"] = "nowhere"
        return out
    monkeypatch.setitem(accountant_rows.__globals__, "build_review", review)
    with pytest.raises(PracticeError, match="PRACTICE-PLAN accountant"):
        accountant(UAE)


def test_a_rule_that_cannot_be_read_is_refused_and_never_left_out(monkeypatch):
    monkeypatch.setitem(accountant_rows.__globals__["VALUES"], "money", None)
    with pytest.raises(PracticeError, match="PRACTICE-PLAN accountant"):
        accountant(UAE)


# ---- the fixtures of the web tests

def fixtures():
    return {"tools": tools(UAE), "accountant": accountant(UAE), "search": {"owner": search("distribution"), "purchasing": search("distribution", "purchasing"),
                                                                         "nothing": search("Blue Window", "purchasing")}}


def test_the_fixture_of_the_web_tests_is_real_output():
    """To write it again: json.dumps(fixtures(), ensure_ascii=False, indent=1)."""
    assert json.loads((FIXTURES / "answers.fixture.json").read_text(encoding="utf-8")) == fixtures()


def _refused(tool, level, tainted):
    """Whether the call service itself (`_gate` of services/operate/toolapi/calls.py) refuses the assistant this action. An action
    with several moves is refused when each move the assistant may make is."""
    req = CallRequest(tool["name"], {}, None, None, None, agent_class=True, tainted=tainted)
    if "transitions" not in tool:
        return _gate(req, tool)
    out = []
    for move in (m for m in tool["transitions"] if m["agent_creatable"]):
        narrowed, code = narrow_transition(tool, {"transition_id": move["id"]})
        out.append(code == "approval_required" or _gate(req, narrowed, narrowed=True, taint_risk=level))
    return all(out)


@pytest.mark.parametrize("name", PLANS)
def test_the_groups_of_the_page_are_what_the_call_service_does(name):
    """The page says of each group what happens to a call (web/app/src/practice-tools): "asks" is refused, "does" goes through until
    something was read and is then refused, "reads" goes through. A change of the gate or of the groups goes red here."""
    groups = Counter()
    for tool in make_tools(PLANS[name])["tools"]:
        level = int(tool["risk_class"][1])
        group = _assistant(tool, level)
        groups[group] += 1
        if group == "never":
            continue
        said = (_refused(tool, level, tainted=False), _refused(tool, level, tainted=True))
        assert said == {"asks": (True, True), "does": (False, True), "reads": (False, False)}[group], (tool["name"], group)
    rows = [a for t in tools(PLANS[name])["types"] for a in t["actions"]]
    assert Counter(a["assistant"] for a in rows) == groups
    assert [a["notAsked"] for a in rows] == [a["assistant"] == "asks" for a in rows]
