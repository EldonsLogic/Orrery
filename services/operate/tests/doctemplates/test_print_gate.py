"""WEB-009, from #678: no branded standard tax invoice is printed without a valid VAT number of the buyer.

The invoice's own data decides. The number's rule is the one of the real country packs; no rule is written here."""
import json
import re
import threading

import pytest

from dt_support import CHECK, HOST, OTHER_HOST, PACK, REPO, call, events, invoice
from doctemplates import OPEN_COUNTRIES, PrintRefused, print_invoice, verdict

PACKS_DIR = REPO / "components/compliance/country_pack/packs"
REAL = {c: json.loads(next((PACKS_DIR / c.lower()).glob("*/pack.json")).read_text(encoding="utf-8")) for c in ("SA", "AE", "EG", "QA")}
BAD_NUMBERS = [(None, "missing"), ("", "missing"), ("   ", "missing"), ("123", "invalid"), ("123456789", "invalid"), ("39999962899999", "invalid"),
               ("399999628999993\n1", "invalid"), ("x399999628999993", "invalid"), ("VAT 399999628999993", "invalid"),
               (399999628999993, "invalid"), (["399999628999993"], "invalid"), (True, "invalid")]


def printed(inv, packs=REAL):
    """What reaches the renderer: the invoices rendered, and the refusal."""
    seen = []
    try:
        print_invoice(inv, packs.__getitem__, seen.append)
        return seen, None
    except PrintRefused as e:
        return seen, e.code


def test_a_standard_invoice_with_a_valid_number_is_printed():
    assert printed(invoice()) == ([invoice()], None)
    assert printed(invoice(number=" 399999628999993 "))[1] is None  # the renderers strip it too


@pytest.mark.parametrize("number, code", BAD_NUMBERS)
def test_a_missing_or_invalid_number_is_not_printed(number, code):
    assert printed(invoice(number=number)) == ([], code)


def test_an_invoice_without_a_buyer_is_not_printed():
    for buyer in (None, "Acme", [], {}):
        assert printed(invoice(buyer=buyer)) == ([], "missing")


def test_words_on_the_invoice_decide_nothing():
    """The type is `invoice_type`; a title, label, name or transaction type that says otherwise changes nothing."""
    words = dict(title="Simplified tax invoice", labels={"buyer_vat": "VAT number 399999628999993"},
                 transaction_type="simplified_tax_invoice", document_title="فاتورة ضريبية مبسطة")
    assert printed(invoice(number=None, **words)) == ([], "missing")
    assert printed(invoice(number=None, kind="simplified", title="Tax invoice"))[1] is None


@pytest.mark.parametrize("kind", [None, "", "Simplified", "standard ", "neutral", "tax_invoice", True, 1, ["simplified"]])
def test_a_type_that_is_not_stated_is_not_printed(kind):
    assert printed(invoice(kind=kind)) == ([], "type_unknown")
    no_type = invoice()
    del no_type["invoice_type"]
    assert printed(no_type) == ([], "type_unknown")


@pytest.mark.parametrize("source", [None, "", "inferred", "Stated", "stated ", True, ["stated"]])
def test_a_type_that_was_worked_out_is_no_stated_type(source):
    """A reader that guesses "simplified" for a sale at the till or a buyer without data must not open the door (M1)."""
    for kind in ("simplified", "standard"):
        for number in ("399999628999993", "123", None):
            guessed = invoice(number=number, kind=kind, invoice_type_source=source)
            assert printed(guessed) == ([], "type_unknown")
            del guessed["invoice_type_source"]
            assert printed(guessed) == ([], "type_unknown")
    assert printed(invoice(kind=None, invoice_type_source="stated")) == ([], "type_unknown")


def test_only_a_country_with_a_ready_layout_is_printed():
    assert OPEN_COUNTRIES == {"SA"}
    for country in ("AE", "EG", "QA", "sa", "", None, ["SA"]):
        for kind in ("standard", "simplified"):
            for number in ("100000000000003", "123456789"):  # nine digits is the form in Egypt (ADR-0170)
                assert printed(invoice(number=number, kind=kind, country=country)) == ([], "country_closed")
    two = invoice()
    two["seller"]["country_code"] = "AE"  # beside the name, and another one in the address
    assert printed(two) == ([], "country_closed")
    two["seller"]["country_code"], two["seller"]["address"]["country_code"] = "SA", "AE"
    assert printed(two) == ([], "country_closed")
    two["seller"] = {"country_code": "SA"}
    assert printed(two)[1] is None
    for bad in (None, "x", [], {"buyer": {}}):
        assert verdict(bad, REAL.__getitem__) == "country_closed"


def test_the_whole_number_has_to_match():
    """Also when a pack's pattern has no anchors of its own."""
    loose = {"SA": {"countryCode": "SA", "tax": {"vatNumberPattern": "3[0-9]{13}3"}}}
    assert printed(invoice(), loose)[1] is None
    for junk in ("VAT 399999628999993", "3999996289999931", "399999628999993 x", "399999628999993\nx"):
        assert printed(invoice(number=junk), loose) == ([], "invalid")


@pytest.mark.parametrize("pack", [None, {}, {**PACK, "countryCode": "AE"}, {"countryCode": "SA", "tax": {}},
                                  {"countryCode": "SA", "tax": {"vatNumberPattern": "("}},
                                  {"countryCode": "SA", "tax": {"vatNumberPattern": None}}])
def test_without_the_countrys_rule_nothing_is_printed(pack):
    assert printed(invoice(), {"SA": pack}) == ([], "unavailable")
    assert printed(invoice(), {}) == ([], "unavailable")


def test_what_was_checked_is_what_is_printed():
    """A pack lookup that changes the invoice after the check has read it does not change the print."""
    inv = invoice()

    def packs(country):
        inv["buyer"]["vat_number"] = None
        return REAL[country]
    seen = []
    print_invoice(inv, packs, seen.append)
    assert seen[0]["buyer"]["vat_number"] == "399999628999993" and inv["buyer"]["vat_number"] is None


def test_every_tax_invoice_renderer_in_our_lane_is_behind_the_gate():
    """A new job or route that prints a tax invoice has to go through `print_invoice`. The engine's own print formats
    belong to the partner's lane. A renderer may be imported and called only inside a `print_invoice(...)` call."""
    names = re.compile(r"\brender_\w*(?:tax|sales)_invoice\w*")
    lane = [p for d in ("services", "connectors", "scripts", "evals") for p in (REPO / d).rglob("*.py")
            if "node_modules" not in p.parts and p.name != "test_print_gate.py"]
    every = {p.relative_to(REPO).as_posix(): p.read_text(encoding="utf-8") for p in lane}
    using = {p: text for p, text in every.items() if names.search(text)}
    assert set(using) == {"services/studio/tests/test_product_samples.py"}
    # whatever a renderer is called: nothing else in the lane imports the engine's print formats
    reads = re.compile(r"^\s*(?:from|import)\b.*\bprint_formats\b|import_module\(.*\bprint_formats\b", re.M)
    assert {p for p, text in every.items() if reads.search(text)} == set(using)
    (text,) = using.values()
    uses = [m for m in names.finditer(text) if not re.search(r"\bimport\s+$", text[:m.start()])]
    assert uses and all(re.search(r"print_invoice\([^=]*?lambda \w+: $", text[:m.start()], re.S) for m in uses)


# ---- the route ------------------------------------------------------------------------------------------------------

def ask(d, invoice_id="INV-1", **kw):
    return call(d, "POST", path=CHECK, body={"invoiceId": invoice_id}, **kw)


def test_the_route_answers_with_the_same_check(deps):
    d = deps()
    assert ask(d) == (200, {"invoiceId": "INV-1", "allowed": True, "code": "ok"})
    assert ask(d, "INV-2") == (200, {"invoiceId": "INV-2", "allowed": False, "code": "missing"})
    for number, code in BAD_NUMBERS:
        d = deps(invoices=lambda session, i, n=number: invoice(number=n))
        assert ask(d)[1] == {"invoiceId": "INV-1", "allowed": False, "code": code}
    assert events(d) == []


def test_the_invoice_is_read_with_the_callers_rights(deps):
    asked = []

    def invoices(session, invoice_id):
        asked.append((session.tenant_id, session.user_id, sorted(session.role_ids), invoice_id))
        return None
    d = deps(invoices=invoices)
    assert ask(d, who="tok-clerk") == (403, {"code": "DTP-007"})  # missing and not allowed answer alike
    assert asked == [("t_acme", "u_clerk", ["accountant"], "INV-1")]


def test_another_company_gets_no_verdict(deps):
    d = deps()
    assert ask(d, who="tok-globex", host=HOST) == (401, {"code": "denied"})
    assert ask(d, who="tok-globex", host=OTHER_HOST) == (403, {"code": "DTP-007"})


@pytest.mark.parametrize("body", [{}, {"invoiceId": ""}, {"invoiceId": " INV-1"}, {"invoiceId": "x" * 141}, {"invoiceId": 5},
                                  {"invoiceId": "a\nb"}, {"invoiceId": "INV-1", "invoice_type": "simplified"},
                                  {"invoiceId": "INV-1", "country": "SA"}])
def test_the_caller_states_nothing_but_the_invoice(deps, body):
    assert call(deps(), "POST", path=CHECK, body=body) == (400, {"code": "bad_request"})


def test_no_answer_is_no_pass(deps):
    def down(*_):
        raise OSError("down")
    hang = threading.Event()
    try:
        for over in ({"invoices": None}, {"packs": None}, {"invoices": down},
                     {"invoices": lambda *_: hang.wait(10), "time_limit_s": 0.1}):
            assert ask(deps(**over)) == (503, {"code": "DTP-006"})
    finally:
        hang.set()
    assert ask(deps(packs=down))[1] == {"invoiceId": "INV-1", "allowed": False, "code": "unavailable"}
