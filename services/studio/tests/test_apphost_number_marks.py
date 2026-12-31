"""WEB-062: a typed number that can be read in two ways is not used, and the chat says how to write it: without the AI, with
it and while it is down, in both languages. A limit with a fraction never leaves a looser one in the plan."""
from __future__ import annotations

import threading

import pytest

from services.studio import apphost, currency
from test_apphost import TOKEN, draft, say
from test_apphost_decide import body_for, decide, enrolled, fresh, serve, view
from test_apphost_free_text import ScriptedAI, session
from test_apphost_try import finish_with, tried

LIMIT, DISCOUNT, ORDERS = "q_sales_order_threshold", "q_discount_threshold", "q_po_threshold"
FORM = {lang: words["number_form"] for lang, words in apphost.LABELS.items()}
ALONE = {lang: words.get("number_alone", "?") for lang, words in apphost.LABELS.items()}
LONG = {lang: words.get("number_long", "?").format(digits=15) for lang, words in apphost.LABELS.items()}


def started(ai=None):
    srv = apphost.make_server(port=0, token=TOKEN, **({"ai": ai} if ai else {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture()
def plain():
    srv = started()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture()
def ai():
    return ScriptedAI()


@pytest.fixture()
def talking(ai):
    srv = started(ai)
    yield srv
    srv.shutdown()
    srv.server_close()


def at(srv, qid, country="ae"):
    """The chat with `qid` as the last open question."""
    if not srv.deps.runtime._sessions:
        say(srv, "hello")
    s, iv = session(srv), srv.deps.runtime.interviewer
    for q, values in (("q_company_name", {"name_en": "Al Noor", "name_ar": "النور"}), ("q_country", {"country": country})):
        s.answers[q] = {"values": values, "source": "owner", "status": "confirmed", "quote": "typed"}
    iv.use_defaults(s)
    s.answers.pop(qid, None)
    s.retries.pop(qid, None)
    s.state = "asking"
    iv.advance(s)
    assert s.current == qid
    return s


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("qid,typed,shown", [(DISCOUNT, "7,5", "7,5"), (LIMIT, "1000,50", "1000,50"), (ORDERS, "١٠٠٠،٥٠", "1000,50"),
                                             ("q_customer_terms", "1,5", "1,5"), (LIMIT, "50.000", "50.000")])
def test_without_the_ai_the_question_comes_back_with_how_to_write_the_number(plain, lang, qid, typed, shown):
    s = at(plain, qid)
    for _ in range(5):  # as often as it takes: it never falls back to the usual setting
        reply = say(plain, typed, locale=lang)
        assert FORM[lang].format(number=shown) in reply and apphost.LABELS[lang]["retry"] in reply
        assert s.current == qid and qid not in s.answers
    say(plain, "8", locale=lang)
    assert s.answers[qid]["values"] == {qid: 8}


@pytest.mark.parametrize("claimed", [75, 7.5])
def test_with_the_ai_no_reading_of_it_is_taken(talking, ai, claimed):
    text = "We have 3 branches and I approve discounts above 7,5"
    ai.on(text, [("q_branches", {"branches": 3}, "3 branches"), (DISCOUNT, {DISCOUNT: claimed}, "discounts above 7,5")])
    say(talking, "hello")
    reply = say(talking, text)
    assert FORM["en"].format(number="7,5") in reply and apphost.LABELS["en"]["left_out"] in reply
    assert session(talking).answers["q_branches"]["values"] == {"branches": 3} and DISCOUNT not in session(talking).answers


def test_with_the_ai_it_is_said_also_when_the_ai_passes_over_it(talking, ai):
    text = "We have 3 branches and I approve discounts above 7,5"
    ai.on(text, [("q_branches", {"branches": 3}, "3 branches")])
    say(talking, "hello")
    assert FORM["en"].format(number="7,5") in say(talking, text)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_while_the_ai_is_down_the_question_comes_back_too(talking, lang):
    s = at(talking, DISCOUNT)
    for _ in range(5):
        reply = say(talking, "7,5", locale=lang)
        assert apphost.LABELS[lang]["retry"] in reply and FORM[lang].format(number="7,5") in reply
        assert s.current == DISCOUNT and DISCOUNT not in s.answers


def test_a_name_with_such_a_number_is_a_name(plain):
    say(plain, "hello")
    reply = say(plain, "Studio 7,5 / ستوديو 7,5")
    assert session(plain).answers["q_company_name"] and FORM["en"].format(number="7,5") not in reply


def test_a_name_with_such_a_number_is_a_name_for_the_ai_too(talking, ai):
    text = "We are Studio 7,5"
    ai.on(text, [("q_company_name", {"name_en": "Studio 7,5", "name_ar": "Studio 7,5"}, "Studio 7,5")])
    say(talking, "hello")
    reply = say(talking, text)
    assert session(talking).answers["q_company_name"]["values"]["name_en"] == "Studio 7,5" and FORM["en"].format(number="7,5") not in reply


def test_a_clear_number_a_list_or_a_first_greeting_gets_no_such_line(plain):
    assert "1000.50" not in say(plain, "hello 7,5")
    s = at(plain, LIMIT)
    assert "1000.50" not in say(plain, "2, 3") and "1000.50" not in say(plain, "1,000.50") and s.answers[LIMIT]["values"] == {LIMIT: 1000.5}


@pytest.mark.parametrize("text,qid,value,quote,unclear", [
    ("I approve discounts above 2,5", DISCOUNT, 5, "5", "2,5"), ("I approve discounts above 7,5", DISCOUNT, 7, "above 7", "7,5"),
    ("Sales orders above 50.000 need me", LIMIT, 50, "above 50", "50.000"), ("Sales orders above 1.000.000 need me", LIMIT, 1, "above 1", "1.000.000"),
    ("Sales orders above ١٠٠٠،٥٠ need me", LIMIT, 50, "٥٠", "1000,50")])
def test_with_the_ai_a_part_of_it_is_not_taken_either(talking, ai, text, qid, value, quote, unclear):
    ai.on(text, [(qid, {qid: value}, quote)])
    say(talking, "hello")
    reply = say(talking, text)
    assert FORM["en"].format(number=unclear) in reply and apphost.LABELS["en"]["left_out"] in reply
    say(talking, "yes")
    assert qid not in session(talking).answers


def test_a_number_that_was_read_or_is_no_amount_gets_no_such_line(plain, talking):
    s = at(talking, "q_vat_registered")
    s.retries.pop("q_vat_number", None)
    say(talking, "yes")
    assert s.current == "q_vat_number"
    reply = say(talking, "300.000.000.000.003")
    assert s.answers["q_vat_number"]["values"] == {"vat_number": "300000000000003"} and "1000.50" not in reply
    at(plain, "q_cr_number")
    assert not [t for t in ("1.234.567", "1.234") if "1000.50" in say(plain, t)]
    s = at(plain, "q_branches")
    assert "1000.50" not in say(plain, "300.000.000.000.003")
    for text in ("our branches are 1,2 and 3", "1,2,3", "3,4 و 5"):
        assert "1000.50" not in say(plain, text) and "q_branches" not in s.answers
    assert FORM["en"].format(number="2,5") in say(plain, "2,5 and 10")
    assert FORM["en"].format(number="4,5") in say(plain, "3 shops and 4,5")


def test_a_registration_number_in_a_sentence_gets_no_such_line(talking, ai):
    text = "our licence is 123 456 and we have 3 branches"
    ai.on("our licence is [pd:number] and we have 3 branches", [("q_branches", {"branches": 3}, "3 branches")])
    say(talking, "hello")
    reply = say(talking, text)
    assert apphost.LABELS["en"]["hidden_number"] in reply and "1000.50" not in reply
    say(talking, "yes")
    assert session(talking).answers["q_branches"]["values"] == {"branches": 3}
    assert "1000.50" not in say(talking, "the licence number is 123 456")  # the AI is down for this one


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("typed,shown", [("50 000", "50 000"), ("50'000", "50'000"), ("1,000SAR", None), ("-5", None), ("minus 5", None), ("50 thousand", None),
                                         ("5-", None), ("100%", None), ("0551234567", None), ("PO 12345", None)])
def test_an_amount_that_was_not_read_comes_back_with_how_to_write_it(plain, talking, lang, typed, shown):
    for srv in (plain, talking):  # without the AI, and while it is down
        s = at(srv, LIMIT)
        reply = say(srv, typed, locale=lang)
        if srv is talking and typed == "50 thousand":  # code reads it, and it waits for a yes
            assert s.answers[LIMIT]["values"] == {LIMIT: 50000} and s.answers[LIMIT]["status"] == "proposed"
            continue
        if typed == "5-":  # it may be 5, or the start of "5-6": asked
            assert list(s.offers[LIMIT]["values"]) == [5] and LIMIT not in s.answers
            continue
        hidden = srv is talking and typed == "0551234567"  # it may be a phone number: the chat says how to write an amount
        assert (FORM[lang].format(number=shown) if shown else apphost.LABELS[lang]["number_not_asked"] if hidden else ALONE[lang]) in reply
        assert s.current == LIMIT and LIMIT not in s.answers


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("typed", ["0.99999999999999999", "12345678901234567", "1,000,000,000,000,000.5", "above 9999999999999999", "٠٫٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩٩"])
def test_a_number_that_is_too_long_to_keep_is_never_rounded_and_the_chat_says_why(plain, talking, ai, lang, typed):
    for srv in (plain, talking):  # without the AI, and while it is down
        for qid in (LIMIT, DISCOUNT, ORDERS):
            s = at(srv, qid)
            for _ in range(5 if srv is plain else 1):  # as often as it takes: it never falls back to the usual setting
                reply = say(srv, typed, locale=lang)
                assert LONG[lang] in reply and ALONE[lang] not in reply and FORM[lang][:20] not in reply
                assert s.current == qid and qid not in s.answers
            say(srv, "999,999,999,999.999" if qid != DISCOUNT else "8", locale=lang)
            assert s.answers[qid]["values"] == {qid: 999999999999.999 if qid != DISCOUNT else 8}
            if srv is talking:
                say(srv, "yes", locale=lang)  # to the list that the chat shows
    at(plain, "q_company_name")
    assert LONG[lang] not in say(plain, typed, locale=lang)
    s = at(talking, LIMIT)  # the AI is up, and rounds
    ai.on(f"{typed} is my limit", [(LIMIT, {LIMIT: 1}, typed)])
    assert LONG[lang] in say(talking, f"{typed} is my limit", locale=lang) and LIMIT not in s.answers and s.current == LIMIT
    ai.on("We have 3 branches", [("q_branches", {"branches": 3}, "3 branches")])
    say(talking, "We have 3 branches", locale=lang)
    assert s.answers["q_branches"]["status"] == "proposed" and LONG[lang] not in say(talking, typed, locale=lang)  # the chat shows a list, not that question


def test_that_line_is_for_a_number_question_and_a_message_with_one_number(plain, talking, ai):
    at(plain, LIMIT)
    assert ALONE["en"] not in say(plain, "it depends") and ALONE["en"] not in say(plain, "why 5?")
    at(plain, "q_sales_approver")
    assert ALONE["en"] not in say(plain, "all 5 of us")
    at(talking, LIMIT)
    ai.on("We have 3 branches", [("q_branches", {"branches": 3}, "3 branches")])
    assert ALONE["en"] not in say(talking, "We have 3 branches")  # the AI read the message
    assert session(talking).answers["q_branches"]["status"] == "proposed" and session(talking).current == LIMIT
    assert ALONE["en"] not in say(talking, "-5")  # the AI is down, and the chat waits for a yes to the list


# ---- a currency word beside the amount
@pytest.mark.parametrize("country,own,other", [
    ("sa", ["SAR 1,000", "1,000 SAR", "1000 riyals", "1000 ريال", "1000 ر.س", "SR 1000"], ["AED 1,000", "$1000", "1000 دولار", "1000 dirhams", "1000 QAR", "1000 ريال قطري"]),
    ("ae", ["AED 1,000", "1000 dirhams", "Dhs 1000", "1000 درهم", "1000 د.إ"], ["SAR 1,000", "1,000 riyals", "1000 ريال", "USD 1000", "1000€", "1000 KWD"]),
    ("eg", ["EGP 1,000", "1000 pounds", "1000 جنيه", "LE 1000", "1000 ج.م"], ["1,000 US dollars", "1000 ريال سعودي", "£1000", "1000 pounds sterling"]),
    ("qa", ["QAR 1,000", "QR 1000", "1000 riyals", "1000 ريال", "1000 ر.ق"], ["1000 SAR", "1000 Saudi riyals", "1000 درهم", "1000 EGP"])])
def test_an_amount_in_another_currency_is_never_taken_as_the_companys(plain, country, own, other):
    code = {"sa": "SAR", "ae": "AED", "eg": "EGP", "qa": "QAR"}[country]
    for qid in (LIMIT, ORDERS):
        for typed in own:
            s = at(plain, qid, country)
            say(plain, typed)
            assert s.answers[qid]["values"] == {qid: 1000}, typed
        for lang, words in apphost.LABELS.items():
            for typed in other:
                s = at(plain, qid, country)
                assert words["other_currency"].format(currency=code) in say(plain, typed, locale=lang), typed
                assert s.current == qid and qid not in s.answers


@pytest.mark.parametrize("quote", ["1,000", "above USD 1,000", "Sales orders above USD 1,000 need me"])
def test_with_the_ai_too_and_also_as_a_change(talking, ai, quote):
    s, line = at(talking, LIMIT, "ae"), apphost.LABELS["en"]["other_currency"].format(currency="AED")
    text = "Sales orders above USD 1,000 need me"
    ai.on(text, [(LIMIT, {LIMIT: 1000}, quote)])
    assert line in say(talking, text) and LIMIT not in s.answers and s.current == LIMIT
    say(talking, "5000")
    assert line in say(talking, text) and s.answers[LIMIT]["values"] == {LIMIT: 5000} and not s.pending


UNKNOWN = ["US$ 50,000", "US$50,000", "50,000 PKR", "50,000 pkr", "Rs. 50,000", "Rs 50,000", "50,000 KD", "50,000 (SEK)", "50,000 د.ك", "S$ 50,000",
           "₹50,000", "50,000 IDR", "50,000 ARS", "about 50,000 in PKR", "50,000 USDT", "50,000 cad", "CAD 50,000", "Canadian dollars 50,000", "50,000 بالدولار", "50,000 baht"]
OWN = {"sa": ["SR. 50,000", "S.R. 50,000", "50,000 ريال سعودي", "50,000 ﷼", "50,000 Saudi riyals", "50,000 بالريال", "50,000 SAR/order", "KSA riyals 50,000"],
       "ae": ["50,000 Dhs.", "DH 50,000", "50,000 د.إ.", "50,000 UAE dirhams", "50,000 درهم إماراتي", "50,000 aed"],
       "eg": ["L.E. 50,000", "50,000 L.E.", "E£50,000", "50,000 جنيه مصري", "50,000 ج.م.", "50,000 جنيهًا"],
       "qa": ["Q.R. 50,000", "50,000 ر.ق.", "50,000 Qatari riyals", "50,000 ريال قطري", "50,000 qar"]}
ORDINARY = ["50,000", "Any sales order above 50,000 needs my approval, I'm the owner", "أي طلب بيع فوق 50,000 يحتاج موافقتي، فأنا المالك",
            "above 50,000 GM approval", "50,000 or more, e.g. big orders", "orders over 50,000 CEO signs", "PO above 50,000", "SALES ORDERS ABOVE 50,000 PUT ME IN",
            "above 50,000. ABC Trading is our supplier", "50,000/-", "(50,000)", "more than 50,000 by the owner", "من 50,000 وفوق", "الطلبات فوق 50,000 لازم توافق عليها الإدارة",
            "بين 50,000 و 100,000 المدير يوافق", "فوق 50,000 دا محتاج موافقتي", "orders above 50,000 need the Sr manager", "every deal won above 50,000",
            "above 50,000, scan the QR code", "it can't pass 50,000", "our Omani customers, above 50,000", "LPO above 50,000 FM signs"]
EVERYDAY = [  # what an owner writes beside a limit, with the short words that look like a currency code
    "The VP approves above 50,000", "Above 50,000 VP approval", "Above 50,000 HQ decides", "Orders over 50,000 BM signs first", "TV orders of 50,000 need me",
    "Over 50,000 DXB branch asks me", "RUH 50,000 and above", "More than 50,000 kg needs me", "50,000 pcs and up", "Above 50,000 أ. سالم يوافق",
    "فوق 50,000 ق.م يوافق المدير", "Above 50,000 the K.S.A. manager signs", "50,000 K.S.A. branches ask me", "Above 50,000 CTO and CFO", "Up to 50,000 AGM, then me",
    "Above 50,000 LLC customers", "Above 50,000 HO approves", "Orders of 50,000 sqm", "By 5 PM, above 50,000 PM calls me", "Above 50,000 FYI only",
    "فوق 50,000 ش.م.م فقط", "فوق 50,000 م. أحمد يوافق", "Above 50,000 Mr. Ali signs", "PR above 50,000 needs me", "Above 50,000 RFQ first",
    "Above 50,000 B2B only", "Above 50,000 KSA team", "Above 50,000 GCC customers", "50,000 VIP orders", "Above 50,000 ASAP to me",
    "LC above 50,000 needs the CEO", "Above 50,000 CIF", "أي أمر شراء فوق 50,000 يعتمده المدير العام"]
SAMPLE = {  # the sample company of the demo, as its button types it
    "en": "We're Al Noor Trading in Dubai, a wholesale company with two branches and 40 people. Any sales order above 75,000 needs my approval, "
          "I'm the owner. Customers pay within 45 days. We keep a minimum stock for each item and want a warning when one runs short. "
          "We are registered for VAT.",
    "ar": "نحن شركة النور للتجارة في دبي، نبيع بالجملة ولدينا فرعان و40 موظفًا. أي طلب بيع فوق 75,000 يحتاج موافقتي، فأنا المالك. "
          "ويدفع العملاء خلال 45 يومًا. لكل صنف لدينا حد أدنى للمخزون، ونريد تنبيهًا عندما ينخفض مخزونه. نحن مسجلون في ضريبة القيمة المضافة."}


@pytest.mark.parametrize("country,own", currency.MARKET_CURRENCY.items())
def test_an_amount_is_taken_only_when_what_stands_beside_it_is_known(country, own):
    def asked(text, value=50000):
        return currency.another({"quote": text}, own, value)
    for text in ORDINARY + OWN[country.lower()]:
        assert not asked(text), text
    assert not [t for t in SAMPLE.values() if asked(t, 75000)]
    assert len(EVERYDAY) == 33 and not [t for t in EVERYDAY if asked(t)]
    for code in "KWD BHD OMR JOD PKR LBP SYP IQD YER SDG LYD TND DZD MAD INR BDT LKR CNY JPY HKD SGD MYR THB PHP KRW CHF SEK NOK DKK PLN CZK HUF ZAR NGN".split():
        assert asked(f"Orders above 50,000 need me. Amounts are in {code}.") and asked(f"50,000 {code}"), code  # also away from the amount
    for words in ("50,000 د. ك", "L. L. 50,000", *(["50,000 ر. س"] if own != "SAR" else []), "50,000 دك", "50,000 bucks", "50,000 quid", "50,000 forint", *(["50,000 جم"] if own != "EGP" else [])):
        assert asked(words), words
    assert not currency.another({"quote": "50,000 جم"}, "EGP", 50000) and not currency.another({"quote": "50,000 ر. س"}, "SAR", 50000)
    for own_code, pair in (("SAR", "ر س"), ("AED", "د إ"), ("AED", "د ا"), ("EGP", "ج م"), ("QAR", "ر ق"), ("KWD", "د ك"), ("BHD", "د ب"), ("OMR", "ر ع"), ("LBP", "ل ل")):
        for text in (f"50,000 {pair}", f"{pair} 50,000", f"فوق 50,000 {pair} يحتاج موافقتي"):  # with a space and no dots
            assert asked(text) == (own_code != own), text
    for text in ("50,000 ق م", "فوق 50,000 ش م م", "50,000 و 100,000", "فوق 50,000 و أ سالم يوافق", "فوق 50,000 م م يوافق", "50,000 أ ب", "فوق 50,000 د سارة توافق"):
        assert not asked(text), text  # papers, "and", initials and titles
    shared = ("50,000 ﷼", "50,000 بالريال") if own == "QAR" else ()  # a riyal without a country is the company's
    for text in UNKNOWN + [t for c, words in OWN.items() if c != country.lower() for t in words if t not in shared]:
        assert asked(text), text
    # the company's own currency beside the amount settles it; a known other one elsewhere in the sentence does not
    assert not asked(f"above {own} 50,000 even when the supplier bills in USD") and asked("above 50,000, always counted in US dollars")
    assert not asked(f"above {own} 50,000. USD prices come later")
    assert asked(f"above 50,000 USD, purchases above {own} 10,000") and not asked(f"above 50,000 USD, purchases above {own} 10,000", 10000)
    assert asked("above fifty thousand dollars") and asked("50 thousand PKR") and not asked("above fifty thousand need me")
    # with the AI the quote is a part, and the rest of the sentence counts just as much
    for quote, around in (("50,000", ["Orders above US$ ", " need me"]), ("above 50,000", ["Orders ", ", in US dollars"]), ("above 50,000", ["Orders ", " PKR need me"])):
        assert currency.another({"quote": quote, "around": around}, own, 50000), around
    assert not currency.another({"quote": "50,000", "around": ["Orders above ", " need me"]}, own, 50000)
    assert not currency.another({"quote": f"above {own} 50,000", "around": ["Purchases above USD 50,000, orders ", ""]}, own, 50000)
    assert currency.another({"quote": "a long message that was cut…"}, own, 50000)  # the amount cannot be seen


@pytest.mark.parametrize("typed", ["US$ 50,000", "50,000 PKR", "L.E. 50,000", "50,000 KD"])
def test_an_unknown_sign_or_letter_group_is_asked_with_the_ai_and_without(plain, talking, ai, typed):
    line, text = apphost.LABELS["en"]["other_currency"].format(currency="SAR"), f"Orders above {typed} need me"
    s = at(plain, LIMIT, "sa")
    assert line in say(plain, typed) and LIMIT not in s.answers
    s = at(talking, LIMIT, "sa")
    ai.on(text, [(LIMIT, {LIMIT: 50000}, "50,000")])
    assert line in say(talking, text) and LIMIT not in s.answers and s.current == LIMIT


def test_the_currency_the_owner_named_for_the_books_is_the_companys(talking, ai):
    text = "Our books are in USD and sales orders above $1,000 need me"
    ai.on(text, [("q_currency", {"currency": "USD"}, "USD"), (LIMIT, {LIMIT: 1000}, "above $1,000")])
    s = at(talking, LIMIT, "ae")
    s.answers.pop("q_currency", None)
    say(talking, text)
    assert LIMIT not in s.answers
    say(talking, "yes")  # to the currency
    assert "USD\u00a01,000" in say(talking, "thanks")
    say(talking, "yes")  # to the amount
    assert s.answers[LIMIT]["values"] == {LIMIT: 1000} and s.answers["q_currency"]["values"] == {"currency": "USD"}


def test_an_amount_said_before_the_country_is_checked_when_the_country_is_known(talking, ai):
    say(talking, "hello")
    s, text = session(talking), "Sales orders above 1,000 SAR need me"
    ai.on(text, [(LIMIT, {LIMIT: 1000}, text)])
    say(talking, text)
    assert s.answers[LIMIT]["values"] == {LIMIT: 1000}  # nothing says yet that it is another one
    ai.on("We are in Dubai", [("q_country", {"country": "ae"}, "in Dubai")])
    assert apphost.LABELS["en"]["other_currency"].format(currency="AED") in say(talking, "We are in Dubai") and LIMIT not in s.answers


# ---- an amount in words
@pytest.mark.parametrize("country,text,quote,value,part,shown,other", [
    ("ae", "Any order above one hundred and fifty thousand dirhams needs me", "above one hundred and fifty thousand", 150000, "fifty thousand", "150,000", "dollars"),
    ("sa", "Any order above two and a half million riyals needs me", "two and a half million", 2500000, "half million", "2,500,000", "euros"),
    ("qa", "Any order above 1.5 million riyals needs me", "1.5 million", 1500000, "1.5", "1,500,000", "dollars"),
    ("eg", "أي طلب فوق مية وخمسين ألف جنيه يحتاج موافقتي", "فوق مية وخمسين ألف", 150000, "خمسين ألف", "150,000", "دولار"),
    ("ae", "أي طلب فوق مئة وخمسون ألف درهم يحتاج موافقتي", "مئة وخمسون ألف", 150000, "وخمسون ألف", "150,000", "ريال")])
def test_an_amount_in_words_is_listed_whole_or_asked_again(talking, ai, country, text, quote, value, part, shown, other):
    lang = "ar" if "طلب" in text else "en"
    own = next(w for w in ("dirhams", "riyals", "جنيه", "درهم") if w in text)
    s, wrong = at(talking, LIMIT, country), {"fifty thousand": 50000, "half million": 500000, "1.5": 1.5, "خمسين ألف": 50000, "وخمسون ألف": 50000}[part]
    for claimed, words in ((wrong, part), (wrong, quote), (wrong, text)):
        ai.on(text, [(LIMIT, {LIMIT: claimed}, words)])
        reply = say(talking, text, locale=lang)
        assert apphost.LABELS[lang]["left_out"] in reply  # the chat says so
        if LIMIT in s.answers:  # code read the whole amount beside "approval", and lists it (`limits`)
            assert s.answers[LIMIT]["values"] == {LIMIT: value} and s.answers[LIMIT]["status"] == "proposed" and shown in reply, words
            say(talking, {"en": "no", "ar": "لا"}[lang], locale=lang)
        assert LIMIT not in s.answers and s.current == LIMIT  # the question stands
    ai.on(text.replace(own, other), [(LIMIT, {LIMIT: value}, quote)])
    code = currency.MARKET_CURRENCY[country.upper()]
    assert apphost.LABELS[lang]["other_currency"].format(currency=code) in say(talking, text.replace(own, other), locale=lang) and LIMIT not in s.answers
    ai.on(text, [(LIMIT, {LIMIT: value}, quote)])
    assert shown in say(talking, text, locale=lang) and s.answers[LIMIT]["values"] == {LIMIT: value} and s.answers[LIMIT]["status"] == "proposed"
    say(talking, {"en": "yes", "ar": "نعم"}[lang], locale=lang)
    assert s.answers[LIMIT]["status"] == "confirmed"


@pytest.mark.parametrize("typed", ["one hundred and fifty thousand", "150 thousand", "مية وخمسين ألف", "12 ألفًا", "2 and a half million", "one hundred 5"])
def test_without_the_ai_an_amount_in_words_is_asked_again(plain, typed):
    s = at(plain, LIMIT)
    assert apphost.LABELS["en"]["retry"] in say(plain, typed) and s.current == LIMIT and LIMIT not in s.answers


# ---- a limit with a fraction
@pytest.fixture()
def host():
    idn, clock = enrolled()
    srv = serve(idn)
    yield srv, idn, clock
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("country,qid,typed,shown,kind,key,at_limit,above", [
    ("Saudi Arabia", LIMIT, "1,000.50", "SAR\u00a01,000", "sales_order", "amount", "1000", "1000.01"),
    ("UAE", LIMIT, "0.5", "AED\u00a00", "sales_order", "amount", None, "0.01"),
    ("Egypt", ORDERS, "2,000.25", "EGP\u00a02,000", "purchase_order", "amount", "2000", "2000.01"),
    ("Qatar", DISCOUNT, "7.5", "7%", "discount", "percent", "7", "7.01"),
    ("Qatar", DISCOUNT, "0.5", "0%", "discount", "percent", "0", "0.01")])
def test_the_plan_takes_the_whole_number_below_and_the_chat_says_both(host, lang, country, qid, typed, shown, kind, key, at_limit, above):
    srv, idn, clock = host
    finish_with(srv, country, qid, typed)
    last = say(srv, "thanks", locale=lang)
    words = apphost.LABELS[lang]
    assert words["held"] in last and words["held_limit"].format(said=typed, plan=shown) in last
    assert {"en": "not in the draft", "ar": "ليست في المسودة"}[lang] not in last  # the draft does hold a limit, a stricter one
    row = next(r for r in draft(srv)[1]["origins"] if r["id"] == qid)
    assert (row["status"], row["value"], row["quote"]) == ("held", {"en": shown, "ar": shown}, typed)
    assert decide(srv, body_for(view(srv), code=fresh(idn, clock)))[0] == 200
    if at_limit is not None:
        assert tried(srv, {"kind": kind, key: at_limit})[1]["steps"] == []
    for number in (above, typed):  # what the owner typed waits for an approval too: the plan is never looser than their words
        status, got = tried(srv, {"kind": kind, key: number})
        assert status == 200 and got["steps"]
