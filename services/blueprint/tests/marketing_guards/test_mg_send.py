"""BPL-090, guards 2 and 4: a send with an unknown placeholder or with unreadable required blocks is refused. Also the texts."""
import copy
import json
import re
from pathlib import Path
from urllib.parse import quote

import pytest
from mg_world import World, refused

import marketing_guards
from marketing_guards import MarketingGuards, MarketingRefused, guards
from marketing_guards.refusals import CODES, PARTS

EXAMPLE = json.loads((Path(__file__).resolve().parents[4] / "contracts/examples/blueprint-modules-minimal.json").read_text(encoding="utf-8"))
VARIANT = next(v for v in EXAMPLE["modules"]["marketing"]["emailTemplates"][0]["variants"] if v["locale"] == "en")
READABLE = {"text": "#111111", "surface": "#FFFFFF", "background": "#F3F4F6"}
THEMES = {"light": READABLE, "dark": {"text": "#F9FAFB", "surface": "#1F2937", "background": "#111827"}}


@pytest.fixture
def g():
    return World().guards


def variant(**changes):
    return {**copy.deepcopy(VARIANT), **changes}


def button(href="https://example.com/offer", label="Order now"):
    return variant(blocks=[{"id": "cta", "type": "button", "label": label, "href": href}])


# ---- 2. placeholders -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["Offer", "Offer of {{month}}", "{{month}}{{offer_name}} {{month}}", "خصم 50% في {{month}}",
                                  "50% off, 100% yours & more [1] <b> $5 * 2 | 3"])
def test_plain_text_and_known_placeholders_are_sent(g, text):
    assert g.check_template(variant(subject=text, plainText=text)) is None
    assert g.check_template(text) is None


@pytest.mark.parametrize("href", [
    "https://example.com/offer", "https://example.com/{{month}}?utm={{offer_name}}#{{month}}", "https://example.com/?q=50%25&x=1&y=2",
    "https://example.com/%D8%B9%D8%B1%D8%B6_menu%20a", "https://example.com/caf%C3%A9_menu%20x", "https://example.com/?a%5B0%5D=1&copy=2",
])
def test_ordinary_links_and_known_placeholders_in_links_are_sent(g, href):
    assert g.check_template(button(href)) is None


UNKNOWN = [
    "{{email}}", "{{ghost}}", "{{Month}}", "{{MONTH}}", "{{ month }}", "{{month }}", "{{mon\u200bth}}", "{{month|upper}}", "{{contact.email}}",
    "{{{month}}}", "{{{{month}}}}", "{{mon{{month}}th}}", "{{month}", "{month}}", "{month}", "{", "}", "${month}", "#{month}", "{% if x %}", "{{}}",
    "%7B%7Bemail%7D%7D", "%7b%7bemail%7d%7d", "%257B%257Bemail%257D%257D", "%7B%7Bmonth%7D%7D", "&#123;&#123;email&#125;&#125;",
    "&#x7b;email&#x7d;", "&lcub;email&rcub;", "%26%23123%3Bemail", "\uff5b\uff5bemail\uff5d\uff5d", "\ufe5bemail\ufe5c", "%EF%BD%9Bemail%EF%BD%9D",
    "*|EMAIL|*", "[[email]]", "%5B%5Bemail%5D%5D", "<%= email %>", "%%email%%", "%email%", "%date%", "%ad_id%", "%25email%25", "\uff05email\uff05",
    "%C1%BBemail",
]


@pytest.mark.parametrize("bad", UNKNOWN)
def test_an_unknown_placeholder_anywhere_stops_the_send(g, bad):
    places = {"subject": variant(subject=f"Hi {bad}"), "preheader": variant(preheader=bad), "plainText": variant(plainText=f"a {{{{month}}}} {bad} b"),
              "text": variant(blocks=[{"id": "body", "type": "text", "text": bad}]), "label": button(label=bad),
              "alt": variant(blocks=[{"id": "pic", "type": "image", "asset": {}, "alt": bad}])}
    for part, content in places.items():
        said = refused(g.check_template, content)
        assert (said.code, said.where.split("/")[-1]) == ("MKG-006", part)
        assert PARTS["en"][part] in said.labels["en"] and PARTS["ar"][part] in said.labels["ar"]


@pytest.mark.parametrize("bad", UNKNOWN)
@pytest.mark.parametrize("href", ["https://example.com/%s", "https://example.com/?u=%s", "https://example.com/?a=1&b=2&u=x%s#top", "https://example.com/#%s"])
def test_an_unknown_placeholder_in_a_link_stops_the_send(g, bad, href):
    said = refused(g.check_template, button(href.replace("%s", bad)))
    assert (said.code, said.where) == ("MKG-006", "blocks/cta/href")


CODES_FOR_BRACES = {
    "percent": quote, "every sign": lambda t: "".join(f"%{b:02x}" for b in t.encode()), "number": lambda t: "".join(f"&#{ord(c)};" for c in t),
    "hex": lambda t: "".join(f"&#X{ord(c):x};" for c in t), "name": lambda t: t.replace("&", "&amp;").replace("{", "&lbrace;").replace("}", "&rbrace;"),
    "wide": lambda t: "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in t)}


@pytest.mark.parametrize("inner", CODES_FOR_BRACES)
@pytest.mark.parametrize("outer", CODES_FOR_BRACES)
@pytest.mark.parametrize("written", ["{{email}}", "{{month}}", "{email}", "[[email]]", "*|EMAIL|*", "%email%"])
def test_a_placeholder_written_in_codes_twice_over_is_still_found(g, written, inner, outer):
    coded = CODES_FOR_BRACES[outer](CODES_FOR_BRACES[inner](written))
    assert refused(g.check_template, button(f"https://example.com/?u={coded}")).code == "MKG-006"


def test_text_that_stays_encoded_after_many_rounds_is_refused(g):
    text = "{{email}}"
    for _ in range(40):
        text = quote(text)
    assert refused(g.check_template, text).code == "MKG-006"


def test_the_whole_content_is_read_however_it_is_packed(g):
    packed = {"variants": [variant(), variant(blocks=({"id": "x", "type": "text", "text": {"ar": ["{{email}}"]}},))]}
    assert refused(g.check_template, packed).code == "MKG-006"


@pytest.mark.parametrize("content", [None, {}, [], 7, True, b"{{email}}", {"text": b"x"}, {"text": {"a"}}, {1: "x"}, {"n": 1}, {"text": object()},
                                     {"subject": "x", "text": b"{{email}}"}, {"subject": "x", 1: "x"}], ids=str)
def test_content_that_cannot_be_read_is_refused(g, content):
    assert refused(g.check_template, content).code == "MKG-007"


def test_content_that_never_ends_is_refused(g):
    loop = {"text": "x"}
    loop["blocks"] = [loop]
    assert refused(g.check_template, loop).code == "MKG-007"


def test_a_saved_block_that_is_only_named_is_refused(g):
    """Its text would go out unread: the caller puts the block itself in first."""
    said = refused(g.check_template, variant(blocks=[{"id": "header", "type": "saved", "ref": "brand_header"}]))
    assert said.code == "MKG-007"


def test_without_a_list_every_placeholder_is_unknown():
    assert refused(MarketingGuards(lambda t: None).check_template, "{{month}}").code == "MKG-006"


@pytest.mark.parametrize("names", [["email"], ["contact_email"], ["phone"], ["mobile_no"], ["contact_id"], ["contactRef"], ["contact"], ["id"], ["token"],
                                   ["unsubscribe_token"], ["recipient"], ["Month"], ["month "], [""], [None], ["a}}{{b"], "month", None, 7], ids=repr)
def test_the_list_of_placeholders_holds_plain_names_and_no_identifier(names):
    with pytest.raises(ValueError):
        MarketingGuards(lambda t: None, names)


def test_the_list_cannot_be_changed_afterwards():
    names = ["month"]
    g = MarketingGuards(lambda t: None, names)
    names.append("ghost")
    refused(g.check_template, "{{ghost}}")


# ---- 4. contrast of the unsubscribe and footer blocks ----------------------------------------------------------------
def test_a_readable_email_is_sent(g):
    assert g.check_email(variant(), THEMES) is None


@pytest.mark.parametrize("themes", [
    None, {}, [], "light", {"light": READABLE}, {"dark": READABLE}, {**THEMES, "light": {**READABLE, "text": "#999999"}},
    {**THEMES, "dark": {**READABLE, "text": "#F0F0F0"}}, {**THEMES, "dark": {**READABLE, "text": "red"}},
    {**THEMES, "dark": {**READABLE, "text": "#11111100"}}, {**THEMES, "light": {"text": "#111111"}}, {**THEMES, "light": None},
], ids=repr)
def test_unreadable_missing_or_broken_colours_stop_the_send(g, themes):
    assert refused(g.check_email, variant(), themes).code == "MKG-008"


@pytest.mark.parametrize("answer", [["light text on surface"], None, (), "", False], ids=repr)
def test_only_an_empty_list_of_failures_lets_the_email_go(g, monkeypatch, answer):
    monkeypatch.setattr(guards, "fixed_block_contrast_failures", lambda themes: answer)
    assert refused(g.check_email, variant(), THEMES).code == "MKG-008"


def test_a_contrast_check_that_fails_stops_the_send(g, monkeypatch):
    def boom(themes):
        raise OSError("tokens gone")
    monkeypatch.setattr(guards, "fixed_block_contrast_failures", boom)
    assert refused(g.check_email, variant(), THEMES).code == "MKG-008"


def test_an_email_is_checked_for_placeholders_too(g):
    assert refused(g.check_email, button("https://example.com/?u={{email}}"), THEMES).code == "MKG-006"


# ---- the texts -------------------------------------------------------------------------------------------------------
def test_every_refusal_has_a_text_in_both_languages_and_nothing_else():
    labels = json.loads(Path(marketing_guards.__file__).with_name("labels.json").read_text(encoding="utf-8"))
    assert set(labels) == {"en", "ar"}
    for lang in labels.values():
        assert set(lang) == {f"refusal.{c}" for c in CODES} | {f"part.{p}" for p in PARTS["en"]}
        assert all(v.strip() for v in lang.values())
    assert all(re.search("[\u0600-\u06ff]", v) and not re.search("[A-Za-z]", v.replace("{part}", "")) for v in labels["ar"].values())


def test_an_unknown_code_is_a_mistake_in_our_code():
    with pytest.raises(KeyError):
        MarketingRefused("MKG-999")


def test_a_refusal_never_repeats_what_was_written(g):
    said = refused(g.check_template, button("https://example.com/?u={{secret_name}}"))
    assert "secret_name" not in f"{said} {said.where} {said.labels}"
