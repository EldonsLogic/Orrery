"""WEB-062: each line of the plan shows the owner's words, or that it is assumed. The AI is scripted: no provider."""
from __future__ import annotations

import copy

import pytest

from services.studio import apphost  # first: it puts the interview packages on the path
from interview import Interviewer, load_catalog
from interview.apply_answers import apply_answers
from interview.session import MAX_QUOTE, Session
from services.studio.origins import READ, STATUSES, origins
from test_apphost import draft, review, say
from test_apphost_free_text import FACTS, NAME, STORY, VAT, ai, at, host, session  # noqa: F401

CATALOG = load_catalog()


def rows(srv):
    return {r["id"]: r for r in draft(srv)[1]["origins"]}


def finish(srv):
    for text in ("hello", STORY, "yes", "usual settings"):
        say(srv, text)


def test_a_line_shows_the_owners_words_and_the_rest_is_assumed(host):  # noqa: F811
    finish(host)
    got = rows(host)
    for qid, _values, quote in FACTS:
        assert (got[qid]["status"], got[qid]["quote"]) == ("said", quote)
    assert got["q_sales_order_threshold"]["value"]["en"] == "AED\u00a075,000"
    assert got["q_country"]["value"] == {"en": "United Arab Emirates", "ar": "الإمارات العربية المتحدة"}
    assert got["q_po_threshold"] == {"id": "q_po_threshold", "status": "assumed", "value": {"en": "AED\u00a0100,000", "ar": "AED\u00a0100,000"}}
    assert got["q_cr_number"] == {"id": "q_cr_number", "status": "missing", "value": None}
    assert got["q_currency"]["status"] == "assumed" and got["q_currency"]["value"] == {"en": "AED", "ar": "AED"}  # the country decides
    assert "q_vat_filing" not in got  # not registered for VAT: the plan has no such line


def test_the_review_carries_the_same_lines_and_the_plan_is_unchanged(host):  # noqa: F811
    finish(host)
    _, shown = review(host)
    _, body = draft(host)
    assert shown["origins"] == body["origins"] and shown["canCorrect"] is body["canCorrect"] is True
    assert "Orders above 75,000" not in str(body["blueprint"]) and "origins" not in body["blueprint"]


def test_a_correction_after_the_draft_turns_an_assumed_line_into_the_owners_words(host, ai):  # noqa: F811
    finish(host)
    words = "Purchases over 20,000 need two approvals"
    ai.on(words, [("q_po_threshold", {"q_po_threshold": 20000}, words)])
    assert "to AED\u00a020,000?" in say(host, words)  # "two approvals": asked, not listed
    say(host, "yes")
    row = rows(host)["q_po_threshold"]
    assert (row["status"], row["value"]["en"], row["quote"], row["around"]) == ("said", "AED\u00a020,000", "20,000", ["Purchases over ", " need two approvals"])


def test_a_changed_answer_shows_the_new_words(host, ai):  # noqa: F811
    finish(host)
    ai.on("Make it 60 days", [("q_customer_terms", {"q_customer_terms": 60}, "Make it 60 days")])
    say(host, "Make it 60 days")
    say(host, "yes")
    row = rows(host)["q_customer_terms"]
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", "60", "Make it 60 days")


THREE = "We're Al Noor Trading in Dubai with 3 branches"
BRANCHES = {THREE: (3, "3 branches"), "Actually 5": (5, "Actually 5"), "3 after all": (3, "3 after all"), "7 now": (7, "7 now")}


@pytest.mark.parametrize("typed,value,quote", [
    ((THREE, "yes", "Actually 5", "3 after all"), "3", "3 after all"),
    ((THREE, "Actually 5", "3 after all", "yes"), "3", "3 after all"),
    ((THREE, "yes", "Actually 5", "no"), "3", "3 branches"),
    ((THREE, "yes", "Actually 5", "yes"), "5", "Actually 5"),
    ((THREE, "yes", "Actually 5", "7 now", "yes"), "7", "7 now"),
    ((THREE, "yes", "Actually 5", "3 after all", "7 now", "no"), "3", "3 after all")])
def test_a_corrected_answer_shows_the_words_that_go_with_the_stored_value(host, ai, typed, value, quote):  # noqa: F811
    say(host, "hello")
    for text, (n, words) in BRANCHES.items():
        ai.on(text, [*([NAME, FACTS[1]] if text == THREE else []), ("q_branches", {"branches": n}, words)])
    for text in (*typed, "usual settings"):
        say(host, text)
    row = rows(host)["q_branches"]
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", value, quote)
    assert session(host).pending == session(host).said == {}


@pytest.mark.parametrize("locale,back,no", [("en", "we are not registered", "no"), ("ar", "نحن غير مسجلين", "لا")])
def test_a_vat_yes_that_was_taken_is_assumed_and_taking_it_back_shows_the_owners_words(host, locale, back, no):  # noqa: F811
    s = at(host, "q_vat_registered")
    s.answers["q_vat_number"] = {"values": {"vat_number": VAT}, "source": "owner", "status": "confirmed", "quote": VAT}
    say(host, apphost.LABELS[locale]["usual_reply"], locale=locale)
    got = rows(host)
    assert got["q_vat_registered"] == {"id": "q_vat_registered", "status": "assumed", "value": {"en": "Yes", "ar": "نعم"}}
    assert (got["q_vat_number"]["status"], got["q_vat_number"]["quote"]) == ("said", VAT)
    say(host, back, locale=locale)
    say(host, no, locale=locale)  # there is no number
    got = rows(host)
    assert got["q_vat_registered"] == {"id": "q_vat_registered", "status": "said", "value": {"en": "No", "ar": "لا"}, "quote": back}
    assert not {"q_vat_number", "q_vat_filing", "q_prices_include_vat", "q_einvoice_environment"} & set(got)


def test_a_yes_to_registration_changed_at_the_number_question_shows_the_later_words(host):  # noqa: F811
    at(host, "q_vat_registered")
    for text in ("yes", "we are not registered", "yes", "usual settings"):
        say(host, text)
    row = rows(host)["q_vat_registered"]
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", "No", "we are not registered")


@pytest.mark.parametrize("ai_on", [True, False])
def test_a_question_never_shows_as_the_owners_words(host, ai, ai_on):  # noqa: F811
    at(host, "q_country")
    for text in ("do you support Egypt", "is it Egypt?"):
        if ai_on:
            ai.on(text)
        say(host, text)
    for text in ("Egypt", "usual settings"):
        say(host, text)
    row = rows(host)["q_country"]
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", "Egypt", "Egypt")


@pytest.mark.parametrize("ai_on", [True, False])
def test_a_yes_beside_i_dont_know_is_never_shown_as_an_assumed_no(host, ai, ai_on):  # noqa: F811
    at(host, "q_vat_registered")
    typed = "yes, not sure when"
    if ai_on:  # the AI reads it, and the owner confirms the list
        ai.on(typed, [("q_vat_registered", {"vat_registered": True}, "yes")])
    for text in (typed, "yes", "no", "usual settings"):
        say(host, text)
    row = rows(host)["q_vat_registered"]
    assert (row["status"], row["value"]["en"], row["quote"]) == ("said", "Yes", "yes")


def test_a_number_that_was_left_out_is_not_in_the_words_beside_a_line(host, ai):  # noqa: F811
    at(host, "q_languages")
    typed, heard = "Our licence is 1010 123 456 and we have 4 branches", "Our licence is [pd:number] and we have 4 branches"
    ai.on(heard, [("q_branches", {"branches": 4}, heard)])
    for text in (typed, "yes", "usual settings"):
        say(host, text)
    row = rows(host)["q_branches"]
    assert (row["status"], row["quote"]) == ("said", "Our licence is … and we have 4 branches")
    assert "123" not in str(rows(host))


SISTER = {"en": "We are not registered for VAT yet, only the sister company is registered for VAT",
          "ar": "لسنا مسجلين في الضريبة حتى الآن، الشركة الشقيقة فقط مسجلين في الضريبة"}


@pytest.mark.parametrize("locale,quote,yes", [("en", "registered for VAT", "yes"), ("ar", "مسجلين في الضريبة", "نعم")])
def test_the_chat_list_and_the_plan_show_the_whole_sentence_around_the_quoted_words(host, ai, locale, quote, yes):  # noqa: F811
    finish(host)
    text, words = SISTER[locale], apphost.LABELS[locale]
    ai.on(text, [("q_vat_registered", {"vat_registered": True}, quote), ("q_price_lists", {"q_price_lists": True}, quote)])
    session(host).answers.pop("q_vat_registered")
    session(host).answers.pop("q_price_lists")
    reply = say(host, text, locale=locale)
    assert reply.count(text) == 2 and f"“{quote}”" not in reply and f"«{quote}»" not in reply
    assert words["fact_unread"].split("{quote}")[1] in reply  # the check still reads the quoted words only
    say(host, yes, locale=locale)
    row = rows(host)["q_price_lists"]
    before, after = row["around"]
    assert (row["status"], row["quote"], before + quote + after) == ("said", quote, text)
    assert ai.calls[-1]["untrusted_text"] == text


@pytest.mark.parametrize("text,shown", [
    ("We leave ERP" + "Next and have 3 branches", "We leave … and have 3 branches"),
    ("We sell tables in 3 branches", "We sell tables in 3 branches"),  # a word that the chat stream refuses in our own text
    ("We sell \ud83d tiles in 3 branches", "We sell … tiles in 3 branches")])
def test_a_word_that_cannot_be_sent_is_left_out_of_the_sentence_and_the_fact_stays(host, ai, text, shown):  # noqa: F811
    finish(host)
    ai.on(text, [("q_branches", {"branches": 3}, "3 branches")])
    session(host).answers.pop("q_branches")
    assert f"(you said: “{shown}”)" in say(host, text)
    say(host, "yes")
    row = rows(host)["q_branches"]
    assert (row["status"], row["around"][0] + row["quote"] + row["around"][1]) == ("said", shown)


def test_a_long_message_without_a_mark_is_shown_whole_and_the_reply_arrives(host, ai):  # noqa: F811
    """A dictated message has no full stop, and it holds a "not": each line of the list shows all of it, more than one event of the stream may hold.
    The owner's "SQL" passes in the later events too."""
    text = "we are in dubai with 3 branches that teach SQL and customers pay in 45 days not later " + "and we sell many kinds of tiles " * 100
    ids = [q.id for q in CATALOG.questions if q.type == "boolean"][:9]
    ai.on(text, [(q, {CATALOG.get(q).keys[0]: True}, "many kinds of tiles") for q in ids])
    say(host, "hello")
    reply = say(host, text)
    assert reply.count(text.strip()) == 9 and len(reply) > 20_000 and "Is that right?" in reply


def test_a_name_and_a_country_asked_again_show_the_answer_that_was_taken(host):  # noqa: F811
    """The country is asked until it is answered; a name that no draft can hold is asked again."""
    long = " ".join(["Al Noor Trading"] * 9)
    for text in ("hello", "Al Noor", "yes", *["we are based in Cairo"] * 4, "Egypt"):
        say(host, text)
    session(host).answers["q_company_name"].update(values={"name_en": long, "name_ar": long}, quote=long)
    assert "1/35" in say(host, "usual settings")
    say(host, "Al Noor Foods")
    say(host, "yes")
    got = rows(host)
    assert (got["q_company_name"]["value"]["en"], got["q_company_name"]["quote"]) == ("Al Noor Foods", "Al Noor Foods")
    assert (got["q_country"]["value"]["en"], got["q_country"]["quote"]) == ("Egypt", "Egypt")


def test_a_typed_correction_shows_its_own_words_too():
    iv = Interviewer(CATALOG)
    s = iv.start("s", "en")
    for text in ("3", "5", "3 after all"):
        iv.answer(s, text, "q_branches")
    assert (s.answers["q_branches"]["values"], s.answers["q_branches"]["quote"]) == ({"branches": 3}, "3 after all")
    assert s.pending == s.said == {}


def test_the_words_of_an_answer_are_kept_on_one_line():
    """The chat lists them in a bullet, and the plan in one line."""
    iv = Interviewer(CATALOG)
    s = iv.start("s", "en")
    iv.answer(s, "we have\n  4 branches", "q_branches", sure=False)
    assert (s.answers["q_branches"]["status"], s.answers["q_branches"]["quote"]) == ("proposed", "we have 4 branches")


def test_the_engine_name_in_the_owners_words_is_left_out(host):  # noqa: F811
    finish(host)
    session(host).answers["q_branches"]["quote"] = "2 branches in ERP" + "Next"
    row = rows(host)["q_branches"]
    assert row["status"] == "said" and "quote" not in row


ANSWERS = {  # every question the interview can put in the plan, answered away from the usual setting
    "q_size_band": "25-49", "q_finance_department": False, "q_sales_order_threshold": 7000, "q_discount_threshold": 5,
    "q_po_threshold": 9000, "q_sales_approver": "owner", "q_quotes": False, "q_customer_terms": 45,
    "q_credit_limits": False, "q_supplier_terms": 15, "q_default_unit": "kg", "q_reorder_levels": False,
    "q_stock_transfers": False, "q_price_lists": False, "q_prices_include_vat": True, "q_vat_filing": "quarterly",
    "q_hijri_display": False, "q_delivery_notes": True, "q_credit_notes": True, "q_purchase_orders": True,
    "q_goods_receipts": True, "q_stock_tracking": True, "q_einvoice_environment": "sandbox"}
COMPANY = {"q_company_name": {"name_en": "Al Noor", "name_ar": "النور"}, "q_country": {"country": "sa"},
           "q_languages": {"languages": ["en", "ar"]}, "q_currency": {"currency": "USD"},
           "q_cr_number": {"cr_number": "1010123456"}, "q_branches": {"branches": 3},
           "q_vat_registered": {"vat_registered": True}, "q_vat_number": {"vat_number": "300012345600003"}}


def plan(answers):
    bp = apphost.instantiate(apphost.TEMPLATE, {k: v for a in COMPANY.values() for k, v in a.items()},
                             now="2026-12-21T00:00:00Z")
    return apply_answers(bp, answers)


def said(answers):
    s = Session("s", state="complete")
    for qid, values in {**COMPANY, **{q: {q: v} for q, v in answers.items()}}.items():
        s.answers[qid] = {"values": values, "source": "owner", "status": "confirmed", "quote": "my words"}
    return s


def test_every_question_is_read_from_the_plan():
    assert set(READ) == {q.id for q in CATALOG.questions}
    result = plan(ANSWERS)
    got = {r["id"]: r for r in origins(CATALOG, said(ANSWERS), result.blueprint, result.held)}
    assert result.held == () and {q: got[q]["status"] for q in {**ANSWERS, **COMPANY}} == dict.fromkeys({**ANSWERS, **COMPANY}, "said")
    assert got["q_sales_order_threshold"]["value"]["en"] == "USD\u00a07,000" and got["q_discount_threshold"]["value"]["en"] == "5%"
    assert got["q_warehouses"]["status"] == "assumed" and "Branch 3 warehouse" in got["q_warehouses"]["value"]["en"]
    assert {r["status"] for r in got.values()} <= set(STATUSES)


@pytest.mark.parametrize("qid", sorted(ANSWERS))
def test_a_line_the_plan_does_not_hold_is_never_shown_as_said(qid):
    """The plan is built without this answer: the line must say that a person is needed, not repeat the answer."""
    template = plan({}).blueprint
    row = {r["id"]: r for r in origins(CATALOG, said({qid: ANSWERS[qid]}), template, ())}[qid]
    done = apply_answers(template, {qid: ANSWERS[qid]})
    in_plan = done.blueprint == template and not done.held  # a "no" to price lists changes nothing while quotes need one
    assert row["status"] == ("said" if in_plan else "held")


def test_an_answer_kept_for_a_person_is_marked_and_the_plan_is_not_modified():
    answers = {"q_stock_tracking": False, "q_sales_approver": "accountant"}
    result = plan(answers)
    before = copy.deepcopy(result.blueprint)
    got = {r["id"]: r for r in origins(CATALOG, said(answers), result.blueprint, result.held)}
    assert result.blueprint == before
    assert got["q_stock_tracking"] == {"id": "q_stock_tracking", "status": "held", "quote": "my words",
                                       "value": {"en": "Yes", "ar": "نعم"}}
    assert got["q_sales_approver"]["value"]["en"] == "General manager"


def test_one_question_at_a_time_keeps_the_typed_answer_and_a_long_one_shows_its_cut():
    iv = Interviewer(CATALOG)
    s = iv.start("s", "en")
    iv.answer(s, "4 branches", "q_branches")
    assert s.answers["q_branches"]["quote"] == "4 branches"
    iv.answer(s, "5 branches", "q_branches")
    s = Session.from_dict(s.to_dict(), CATALOG)  # the words behind an open change survive a save
    iv.resolve_contradiction(s, "q_branches", True)
    assert s.answers["q_branches"] == {"values": {"branches": 5}, "source": "owner", "status": "confirmed", "quote": "5 branches"}
    q = CATALOG.get("q_quotes")
    iv.propose(s, q, {"q_quotes": True}, "y" * 400)
    assert len(s.answers["q_quotes"]["quote"]) == MAX_QUOTE and s.answers["q_quotes"]["quote"].endswith("…")


# the usual setting of these names a rule of the template or the country pack, not a value
RULES = {"q_currency", "q_warehouses", "q_roles", "q_branch_manager_scope", "q_vat_filing", "q_hijri_display"}
USUAL = {q.id: q.default for q in CATALOG.questions if q.default is not None and q.id not in RULES}


def built(answers, usual=True, held=()):
    """(plan, its lines) as the host builds them; the questions not in `answers` take the usual setting or stay open."""
    runtime = apphost.DiscoveryRuntime()
    s = Session("s")
    for qid, values in answers.items():
        s.answers[qid] = {"values": values, "source": "owner", "status": "confirmed", "quote": "my words"}
    if usual:
        runtime.interviewer.use_defaults(s)
    else:
        s.state = "complete"
    blueprint, _refused, error, kept = runtime._build(s)
    assert blueprint and kept == held, error
    return blueprint, {r["id"]: r for r in origins(CATALOG, s, blueprint, kept)}


@pytest.mark.parametrize("usual", [True, False], ids=["usual settings", "no answer"])
@pytest.mark.parametrize("registered", [True, False])
def test_the_draft_gets_every_usual_setting_of_the_interview(registered, usual):
    own = {k: COMPANY[k] for k in ("q_company_name", "q_country", *(("q_vat_registered", "q_vat_number") if registered else ()))}
    blueprint, lines = built(own, usual)
    checked = {q: v for q, v in USUAL.items() if q not in own
               and (registered or q not in ("q_prices_include_vat", "q_einvoice_environment"))}
    assert {q: READ[q](blueprint) for q in checked} == checked
    assert lines["q_reorder_levels"] == {"id": "q_reorder_levels", "status": "assumed", "value": {"en": "No", "ar": "لا"}}


@pytest.mark.parametrize("wanted", [True, False])
def test_reorder_levels_follow_the_owners_answer(wanted):
    own = {k: COMPANY[k] for k in ("q_company_name", "q_country")}
    blueprint, lines = built({**own, "q_reorder_levels": {"q_reorder_levels": wanted}})
    assert READ["q_reorder_levels"](blueprint) is wanted
    assert (lines["q_reorder_levels"]["status"], lines["q_reorder_levels"]["value"]["en"]) == ("said", "Yes" if wanted else "No")


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_a_plan_without_e_invoicing_has_no_line_for_its_mode(country):
    own = {"q_company_name": COMPANY["q_company_name"], "q_country": {"country": country}}
    qid = "q_einvoice_environment"
    blueprint, lines = built(own)
    assert blueprint["compliance"]["eInvoicing"] == {"mode": "none"} and qid not in lines
    assert qid not in built({**own, qid: {qid: "sandbox"}})[1]  # the usual setting: nothing for a person to do
    _, lines = built({**own, qid: {qid: "production"}}, held=(qid,))  # the chat names it for a person, and so does the list
    assert lines[qid] == {"id": qid, "status": "held", "value": None, "quote": "my words"}


def test_a_vat_answer_of_a_company_not_registered_says_what_it_needs():
    own = {"q_company_name": COMPANY["q_company_name"], "q_country": {"country": "sa"}}
    said_vat = {"q_prices_include_vat": {"q_prices_include_vat": True}, "q_vat_filing": {"q_vat_filing": "quarterly"}}
    _, lines = built({**own, **said_vat}, held=tuple(said_vat))
    for qid in said_vat:
        assert lines[qid] == {"id": qid, "status": "held", "value": None, "quote": "my words", "needs": "vat"}
    assert lines["q_vat_registered"]["needs"] == "vat_check"  # nobody answered it: a person checks
    assert not any("needs" in r for q, r in lines.items() if q not in (*said_vat, "q_vat_registered"))


@pytest.mark.parametrize("text,first,second,short", [
    ("Our two shops are in Cairo", "in Cairo", "two shops", True),
    ("Our two shops are not in Cairo", "in Cairo", "two shops", False),
    ("Our two shops were only planned in Cairo", "in Cairo", "two shops", False),
    ("Nobody runs our two shops in Cairo", "in Cairo", "two shops", False),
    *[(f"We {word} open our two shops in Cairo", "in Cairo", "two shops", False) for word in ("can't", "couldn’t", "wouldn't", "shouldn't", "ain't", "hadn't")],
    *[(f"محلاتنا في القاهرة {word} نفتح فرعين", "في القاهرة", "فرعين", False) for word in ("ولا", "ولم", "ولن", "فلا", "مش", "مو", "ومش", "وليس", "بلا")]])
def test_a_sentence_stands_once_in_full_unless_a_word_in_it_turns_the_rest_around(host, ai, text, first, second, short):  # noqa: F811
    finish(host)
    ai.on(text, [("q_country", {"country": "eg"}, first), ("q_branches", {"branches": 2}, second)])
    for q in ("q_country", "q_branches"):
        session(host).answers.pop(q)
    reply = say(host, text)
    assert reply.count(text) == (1 if short else 2) and (f"(you said: “{second}”)" in reply) is short
    say(host, "yes")
    row = rows(host)["q_branches"]
    assert (row["status"], row["around"][0] + row["quote"] + row["around"][1]) == ("said", text)   # the plan keeps the whole sentence
