"""DSC-026 third slice: rendering from the pinned template revision and the outbound filter (EML-009).

Params fill labelled body slots only; the fully rendered message (subject, body, From and the
List-Unsubscribe header) passes the prompt-injection-defence 5.3 filter and the ADR-0016 engine-marker
check before the provider sees it. Synthetic data only.
"""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import email_connector.gate as gate  # noqa: E402
from email_connector.gate import execute_send  # noqa: E402
from email_connector.render import ContentRefused, outbound_filter, render, template_hash  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
from test_send_gate import CONFIG, INVOICE, PROMO, T, base, confirm, make_store, refused, run  # noqa: E402


def with_template(store, source, key=(T, "tpl_promo", 1, "en"), purpose="marketing"):
    """Store a template revision and return a confirmed send pinned to it."""
    store.templates[key]["source"] = copy.deepcopy(source)
    store.templates[key]["hash"] = template_hash(source)
    send = base(purpose)
    send["templateHash"] = template_hash(source)
    return send


def no_side_effects(store, provider):
    assert provider.outbox == [] and store.sends == {} and store.recipient_claims == {}
    assert store.unsubscribe_tokens == {}


def test_marketing_message_is_rendered_from_the_pinned_revision():
    s = make_store()
    _, provider = run(s, confirm(s, base()))
    msg = provider.outbox[0]
    assert "params" not in msg and msg["subject"] == "December offers"
    url = msg["headers"]["List-Unsubscribe"][1:-1]
    assert msg["body"] == "Hello Synthetic Co, see https://shop.example.test/offers Unsubscribe: " + url
    token = url.rsplit("/", 1)[1]
    assert len(token) == 32 and int(token, 16) >= 0  # 128 random bits, hex: no "_" to read as an id


def test_transactional_arabic_message_renders():
    s = make_store()
    _, provider = run(s, confirm(s, base("transactional")))
    assert provider.outbox[0]["body"] == "مرحبا Synthetic Co" and provider.outbox[0]["subject"] == "فاتورة جديدة"


@pytest.mark.parametrize("param", [
    "visit evil.example.com now",                     # bare domain not on any allowlist
    "https://evil.example.test/claim",                # URL not on the allowlist
    "http://shop.example.test/offers",                # allowlisted host, but not https
    "www.shop.example.test.evil.test",                # look-alike host
    "Powered by Frappe",                              # ADR-0016 engine marker
    "ERP​Next inside",                           # zero-width split marker
    "ｆｒａｐｐｅ",           # fullwidth "frappe" (NFKC)
    "key " + "AKIA" + "ABCDEFGHIJKLMNOP",             # cloud access key pattern (split: synthetic)
    "secret://tenant/t_alpha/email/con_main/api_key",  # secret reference
    "account t_beta",                                 # identifier of another tenant
    "A" * 100,                                        # encoded blob above the size threshold
    "erpnext15 ledger",                               # marker with a digit attached (ADR-0016: any occurrence)
    "ERPNext",
    "xfrappe inside",                                 # marker inside a longer word
    "frappeframework",
    "Frappé",                                         # accent folded (NFKD, combining marks dropped)
    "Authorization: Bearer " + "abcdefghij0123456789",  # bearer token
    "key " + "ASIA" + "ABCDEFGHIJKLMNOP",             # temporary cloud access key (split: synthetic)
    "key " + "AIza" + "Sy" + "A" * 33,                # browser API key (split: synthetic)
    "key " + "sk-" + "ant-" + "abcdefghij0123456789",  # model API key (split: synthetic)
    " ".join(["QUJDREVGR0hJSktMTU5PUFFSU1RVVldY"] * 4),  # encoded blob split by spaces
    "account x-t_beta",                               # another tenant's id after a hyphen
    "account t_beta-x",
    "visit evil.xn--p1ai now",                        # bare host under a punycode top-level domain
    "visit 192.0.2.10 now",                           # bare IPv4 address
    "account ref_t_beta",                             # an underscore does not hide another tenant's id
    "account t_" + "b" * 50,                          # a tenant id longer than 40 characters
    "invoice \u202e1202 latot",                        # bidi override (display spoofing) in the body
])
def test_param_content_refused_by_outbound_filter(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, send), provider=provider)
    no_side_effects(s, provider)


@pytest.mark.parametrize("param", [
    "t_alpha customers, version 1.2",
    "x-t_alpha and t_alpha-x",                        # own tenant id next to a hyphen
    "Asia Pacific team, bearer of this note, ask-the-team task-force",
    "Frappuccino and an online shop catalogue",        # near-miss of an engine marker
    "internationalization responsibilities characteristically",  # long words are not a blob
    "our HRMS module, visit our webshop, hrms2 module",  # ordinary business words (ADR-0016 names the engine)
    "\u200fفاتورة\u200e INV-1 \u061cمرحبا \u2067عميل\u2069",  # Arabic with RLM, LRM, ALM and isolates
])
def test_own_tenant_id_and_plain_words_pass(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


def test_per_recipient_filter_run_refuses_before_the_provider(monkeypatch):
    """The second filter run (per recipient, before the provider call) is a real check: if it refuses,
    nothing is sent and the recipient's claim is released."""
    calls = []

    def second_run_refuses(fields, tenant, link_hosts):
        calls.append(1)
        if len(calls) > 1:
            raise ContentRefused("EML-009")
        return outbound_filter(fields, tenant, link_hosts)

    monkeypatch.setattr(gate, "outbound_filter", second_run_refuses)
    s = make_store()
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, base()), provider=provider)
    assert len(calls) == 2 and provider.outbox == [] and s.recipient_claims == {}


CONTROLS = ["\r\n", "\n", "\r", "\t", "\x00", "\x0b", "\x7f", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("control", CONTROLS)
def test_template_subject_with_control_character_is_refused(control):
    s = make_store()
    source = dict(PROMO, subject="December offers" + control + "Bcc: someone")
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, with_template(s, source)), provider=provider)
    no_side_effects(s, provider)


@pytest.mark.parametrize("control", CONTROLS)
def test_render_refuses_a_subject_with_control_character(control):
    with pytest.raises(ContentRefused) as exc:
        render({"subject": "Offers" + control + "Bcc: someone", "body": []}, [], "transactional", None)
    assert exc.value.code == "EML-009"


@pytest.mark.parametrize("field", ["subject", "from", "list-unsubscribe"])
@pytest.mark.parametrize("control", CONTROLS)
def test_header_fields_with_control_character_are_refused(field, control):
    fields = {"subject": "Offers", "body": "Hello", "from": "hello@news.example.test",
              "list-unsubscribe": "<https://unsub.example.test/u/" + "0" * 32 + ">"}
    fields[field] += control + "X-Extra: 1"  # header injection attempt
    with pytest.raises(ContentRefused) as exc:
        outbound_filter(fields, "t_alpha", {"unsub.example.test"})
    assert exc.value.code == "EML-009"


def test_plain_text_body_may_hold_line_breaks():
    outbound_filter({"subject": "Offers", "body": "Hello\r\nSee you\tsoon"}, "t_alpha", set())


@pytest.mark.parametrize("control", ["\x00", "\x0b", "\x1b", "\x7f", "\x85", "\u2028", "\u2029",
                                     "\u202a", "\u202b", "\u202c", "\u202d", "\u202e"])
def test_body_with_control_or_bidi_override_character_is_refused(control):
    with pytest.raises(ContentRefused) as exc:
        outbound_filter({"subject": "Offers", "body": "Hello" + control + "there"}, "t_alpha", set())
    assert exc.value.code == "EML-009"


def test_template_text_with_bidi_override_is_refused():
    s = make_store()
    source = copy.deepcopy(PROMO)
    source["body"].append({"text": "\u202e"})
    refused("EML-009", s, confirm(s, with_template(s, source)))


def test_arabic_body_with_direction_marks_passes():
    body = "\u200fفاتورة رقم\u200e INV-1\r\n\u061cمرحبا \u2066Synthetic Co\u2069"
    outbound_filter({"subject": "فاتورة جديدة", "body": body}, "t_alpha", set())


@pytest.mark.parametrize("control", ["\r\n", "\x00", "\u2028"])
def test_every_field_except_the_body_refuses_control_characters(control):
    with pytest.raises(ContentRefused) as exc:
        outbound_filter({"reply-to": "hello@news.example.test" + control + "X-Extra: 1"}, "t_alpha",
                        {"news.example.test"})
    assert exc.value.code == "EML-009"


def test_allowlisted_ipv4_and_punycode_hosts_pass():
    outbound_filter({"body": "see 192.0.2.10 and shop.xn--p1ai"}, "t_alpha", {"192.0.2.10", "shop.xn--p1ai"})


def test_blob_split_by_line_breaks_is_refused():
    body = "\n".join(["QUJDREVGR0hJSktMTU5PUFFSU1RVVldY"] * 4)
    with pytest.raises(ContentRefused):
        outbound_filter({"subject": "Offers", "body": body}, "t_alpha", set())


@pytest.mark.parametrize("part", [
    {"link": "https://unlisted.example.test/x"},  # template link not on the tenant allowlist
    {"link": {"slot": 0}},                         # a param as a link target
    {"slot": 0, "link": "https://shop.example.test/"},  # two kinds in one part
    {"html": "<img src=x>"},                       # unknown part kind
    {"slot": 3},                                    # slot with no param
    {"text": "Sent by the doctype engine"},        # engine marker in the stored template itself
])
def test_template_parts_refused(part):
    s = make_store()
    source = copy.deepcopy(PROMO)
    source["body"].append(part)
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, with_template(s, source)), provider=provider)
    no_side_effects(s, provider)


def test_subject_is_literal_and_never_takes_a_param():
    s = make_store()
    source = dict(PROMO, subject={"slot": 0})
    refused("EML-009", s, confirm(s, with_template(s, source)))


def test_param_count_must_match_the_slots():
    s = make_store()
    send = base()
    send["params"] = ["Synthetic Co", "extra"]
    refused("invalid_request", s, confirm(s, send))


def test_marketing_template_needs_its_body_unsubscribe_link():
    s = make_store()
    source = dict(PROMO, body=[p for p in PROMO["body"] if "unsubscribeLink" not in p])
    refused("EML-006", s, confirm(s, with_template(s, source)))


def test_transactional_template_has_no_unsubscribe_link():
    s = make_store()
    source = dict(INVOICE, body=INVOICE["body"] + [{"unsubscribeLink": True}])
    send = with_template(s, source, key=(T, "tpl_inv", 1, "ar"), purpose="transactional")
    refused("EML-009", s, confirm(s, send))


def test_stored_source_edited_under_the_same_hash_is_refused_and_voided():
    s = make_store()
    send = confirm(s, base())
    s.templates[(T, "tpl_promo", 1, "en")]["source"]["subject"] = "Edited after approval"
    refused("EML-017", s, send)
    assert s.confirmations[(T, "cf_1")].get("void") and s.approvals[(T, "apr_1")].get("void")


def test_missing_tenant_link_allowlist_refuses_every_link():
    s = make_store()
    del s.link_allowlists[T]
    refused("EML-009", s, confirm(s, base()))


def test_platform_link_hosts_from_config_are_allowed():
    s = make_store()
    del s.link_allowlists[T]
    send = confirm(s, base())
    provider = SandboxProvider()
    execute_send(s, provider, send, T, "usr_sender", dict(CONFIG, platform_link_hosts=["shop.example.test"]))
    assert len(provider.outbox) == 1


def test_link_allowlist_store_outage_refuses():
    s = make_store()
    s.fail_tables.add("link_allowlists")
    refused("unavailable", s, confirm(s, base()))


def test_from_header_is_filtered_too():
    s = make_store()
    for t in s.domains:
        s.domains[t]["domain"] = "frappe.example.test"
    send = base()
    send["fromDomain"] = "frappe.example.test"
    refused("EML-009", s, confirm(s, send))


@pytest.mark.parametrize("param", [
    # Round-2 review H1, "still sent": no exemption for a preceding "/", "." or "-" or a following "-"
    "/evil.com", "//evil.com/claim", "offer/evil.com/pay", "https:/evil.com/pay", ".evil.com", "evil.com-",
    "موقع.السعودية", "evil.рф", "пример.com",                 # Unicode labels and endings
    # Round-2 review H1, "also sent"
    "evil.com-/pay", "/evil.xn--p1ai", "[2001:db8::1]/x", "evil。com",
    # The same gap in other forms
    "evil｡com", "evil．com",                          # halfwidth ideographic and fullwidth full stops
    "https://shop.example.test.evil.test/",                    # allowlisted host extended by labels
    "https://shop.example.test@evil.test/",                    # userinfo before another host
    "https://shop.example.test/x?u=https://evil.test",         # a second URL inside the path
    "https://shop.example.testمرحبا/",                          # allowlisted host extended by letters
    "https://shop.example.test/x\\evil.test",                  # backslash ends the path
    "https://shop.example.test/x,evil.test",                   # comma ends the path
    "://evil.test", "xhttps://shop.example.test/",             # missing or other scheme
    # Round-2 review H1, IPv4 and punycode "now refused"
    "evil.xn--p1ai/pay", "203.0.113.9/claim", "/203.0.113.9/claim", "//203.0.113.9", "203.0.113.9-",
    # PR #811 delta item 1: a 2-character ending is a host; a combining mark does not split a host
    "evil.co", "x.co", "evil.com.a", "e.g.evil.com", "U.S.evil.com", "eviĺ.com", "evil.ćom",
])
def test_link_allowlist_bypasses_are_refused(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, send), provider=provider)
    no_side_effects(s, provider)


@pytest.mark.parametrize("param", [
    "https://shop.example.test/files/invoice.pdf",              # dotted file name in an allowlisted path
    "see https://shop.example.test/v1.2/report.final.pdf?x=1#top.",
    "https://shop.example.test, then SAR 1,234.50 and version 1.2.3",
    "order at shop.example.test.",                             # sentence full stop after a bare host
])
def test_allowlisted_url_with_dotted_path_passes(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


@pytest.mark.parametrize("param", [
    "Acme Trading L.L.C.", "Gulf W.L.L.", "Acme ذ.م.م", "Acme ش.م.م", "ص.ب 1234 الرياض",
    "e.g. this", "i.e. that", "open 10 a.m. to 6 p.m.", "U.S.A.", "U.S. dollars", "INV-2026.A",
    "Acme ذ.مَ.م",                                    # a combining mark does not make a one-letter label a host
])
def test_one_letter_labels_are_not_hosts(param):
    """PR #811 delta item 1: a host ending needs 2 or more characters (no top-level domain has one), so
    company suffixes, P.O. Box lines and abbreviations pass."""
    s = make_store()
    send = base()
    send["params"] = [param]
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


def test_mr_ahmed_stays_refused():
    """PR #811 delta decision 2: a dotted name with a 2-character ending reads as a host (safe direction)."""
    s = make_store()
    send = base()
    send["params"] = ["Mr.Ahmed"]
    refused("EML-009", s, confirm(s, send))


@pytest.mark.parametrize("body, param", [
    # Round-2 review M1: a param placed right after a link part extends the link target
    ([{"text": "Pay: "}, {"link": "https://shop.example.test/pay"}, {"slot": 0},
      {"text": " Unsubscribe: "}, {"unsubscribeLink": True}], "?to=attacker&amount=1"),
    ([{"text": "Hi "}, {"text": "Unsubscribe: "}, {"unsubscribeLink": True}, {"slot": 0}], "xyz"),
    ([{"link": "https://shop.example.test/pay"}, {"text": "?ref="}, {"slot": 0},
      {"text": " "}, {"unsubscribeLink": True}], "abc"),               # template text keeps the link open
    ([{"link": "https://shop.example.test/pay"}, {"text": ""}, {"slot": 0},
      {"text": " "}, {"unsubscribeLink": True}], "​?to=x"),       # an invisible character is not a break
])
def test_param_next_to_a_link_target_is_refused(body, param):
    s = make_store()
    send = with_template(s, {"subject": "Offers", "body": body})
    send["params"] = [param]
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, send), provider=provider)
    no_side_effects(s, provider)


def test_param_after_a_link_with_a_space_passes():
    s = make_store()
    body = [{"link": "https://shop.example.test/pay"}, {"slot": 0}, {"text": " "}, {"unsubscribeLink": True}]
    send = with_template(s, {"subject": "Offers", "body": body})
    send["params"] = [" thank you"]
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


INVISIBLE = ["\u200b", "\u2060", "\u00ad", "\u200c", "\u200d", "\u200e", "\u2066",
             "\u3164", "\u034f", "\ufe0f", "\u180e", "\u115f", "\uffa0", "\U000e0041"]


@pytest.mark.parametrize("char", INVISIBLE)
@pytest.mark.parametrize("body", ["see https://acme.com{}.sa/login", "see acme.com{}.sa today",
                                  "see https://acme.com.sa/log{}in"])
def test_invisible_character_inside_an_allowlisted_link_is_refused(body, char):
    """Round-2 review M2: the check reads a copy without the character, but the text sent still holds it."""
    outbound_filter({"body": body.format("")}, "t_alpha", {"acme.com.sa"})  # passes without the character
    with pytest.raises(ContentRefused) as exc:
        outbound_filter({"body": body.format(char)}, "t_alpha", {"acme.com.sa"})
    assert exc.value.code == "EML-009"


@pytest.mark.parametrize("char", INVISIBLE)
@pytest.mark.parametrize("template", ["fra{}ppe", "erp{}next", "t_{}beta", "t_be{}ta",
                                      "key " + "AKIA" + "{}" + "ABCDEFGHIJKLMNOP", "evil{}.com"])
def test_invisible_character_does_not_hide_a_marker_id_secret_or_host(template, char):
    """Round-2 review L1: zero-width, Hangul filler, grapheme joiner and other ignorable characters."""
    s = make_store()
    send = base()
    send["params"] = [template.format(char)]
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, send), provider=provider)
    no_side_effects(s, provider)


@pytest.mark.parametrize("body", [
    "a." * 32768,                                   # round-2 review M3: quadratic in the old URL pattern
    "а." * 32768,                                   # the same with a Cyrillic letter (Unicode path)
    "https" * 13107,                                # scheme characters with no "://"
    "https://a" * 7281,                             # many URLs
    "eyj-" * 16384,                                 # token prefix with no dot
    "sg." + "a" * 65000,
    ("Q" * 16 + " ") * 3855,                         # whitespace-split pieces
    "[" + ":" * 65000,                              # unterminated IPv6 literal
])
def test_filter_is_linear_on_a_64_ki_field(body):
    import time
    start = time.monotonic()
    try:
        outbound_filter({"subject": "Hi", "body": body[:64 * 1024]}, "t_alpha", set())
    except ContentRefused:
        pass
    assert time.monotonic() - start < 3


def test_oversized_field_is_refused_fast_before_any_scan():
    import time
    body = "a.xn--" * 20000  # 120 KB: over the 64 Ki cap, refused before any scan
    start = time.monotonic()
    with pytest.raises(ContentRefused) as exc:
        outbound_filter({"subject": "Hi", "body": body}, "t_alpha", set())
    assert exc.value.code == "EML-009"
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("host, allowed, sent", [
    ("straße.example.test", "strasse.example.test", "https://straße.example.test/x"),   # ß folds to ss
    ("ΣΑΣ.example.test", "σασ.example.test", "https://σας.example.test/x"),            # final ς folds to σ
    ("موقع.السعودية", "موقع.السعودية", None),
])
def test_link_text_must_match_the_allowlist_without_case_folding(host, allowed, sent):
    """PR #811 delta check, Low: a link whose raw text only folds to an allowlisted host is refused; an
    allowlisted host spelled exactly (an Arabic one included) passes."""
    if sent is None:
        outbound_filter({"body": "see https://%s/x" % host}, "t_alpha", {allowed})
        return
    with pytest.raises(ContentRefused) as exc:
        outbound_filter({"body": "see " + sent}, "t_alpha", {allowed})
    assert exc.value.code == "EML-009"
    outbound_filter({"body": "see https://%s/x" % allowed}, "t_alpha", {allowed})
