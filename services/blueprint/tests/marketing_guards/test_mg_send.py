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
    "%C1%BBemail", "%C1;email", "%c0", "%81", "%FC%80%80%80%81%BBemail", "&#xD800;", "\ufffd", "%cart%", "50%date%",
    "[[ghost]]", "[[ghost", "ghost]]", "<%", "<% ghost", "%3C%25= ghost %25%3E",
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


# Signs nobody sees, inside a placeholder: a mail tool or a copy and paste may drop them.
INVISIBLE = ["\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u061c", "\u00ad", "\u2060", "\u2063", "\u202e", "\u2066", "\ufeff", "\ufe0f", "\u034f",
             "\u115f", "\u3164", "\u180b", "\u180e", "\U000e0061", "\U000e0100", "\x00", "\x1b", "\x7f", "\x90", "\ufff9",
             "\uffa0", "\u17b5", "\U0001bca0", "\U0001d173"]


@pytest.mark.parametrize("sign", INVISIBLE, ids=ascii)
@pytest.mark.parametrize("bad", ["__e·mail__", "_·_email__", "$·name", "[e·mail]", "[·email·]", "<<first· name>>", "|·|name||", "@·name@", "%·email%", "%em·ail%",
                                 "【·【x", "<·%= x", "*·|EMAIL", "{{mon·th}}", "{·{month}}", "[mon·th]", "Hi·$name"])
def test_an_invisible_sign_hides_no_placeholder(g, bad, sign):
    for text in (bad.replace("·", sign), f"Hi {bad.replace('·', sign * 3)}, 50% off"):
        assert refused(g.check_template, text).code == refused(g.check_template, button(f"https://example.com/?u={quote(text)}")).code == "MKG-006"


def test_an_invisible_sign_written_as_a_code_hides_no_placeholder(g):
    for text in ("__e&shy;mail__", "__e&#8203;mail__", "$&ZeroWidthSpace;name", "$%E2%80%8Bname", "[e&zwnj;mail]"):
        assert refused(g.check_template, text).code == "MKG-006"


def test_known_names_that_nest_do_not_add_up_to_a_known_one(g):
    """Taking `{{month}}` out of the first one must not leave `{{offer_name}}` behind."""
    for text in ("{{offer_{{month}}name}}", "{{mon{{offer_name}}th}}", "{{offer_{{month}}{{month}}name}}", "{{{month}}{month}}",
                 "{{{{month}}offer_name}}", "{{offer_name{{month}}}}"):
        assert refused(g.check_template, text).code == refused(g.check_template, button(f"https://example.com/?u={text}")).code == "MKG-006"


# The ways other tools write a field that ordinary text uses too: refused when what is inside reads like a field.
FIELDS_OF_OTHER_TOOLS = [
    "[first name]", "[First Name]", "[ name ]", "[NAME]", "[FNAME]", "[firstName]", "[your name]", "[customer name]", "[company name]", "[email]",
    "[e-mail]", "[Email address]", "[phone number]", "[mobile]", "[month]", "[offer name]", "[cart_total]", "[link]", "[unsubscribe link]",
    "[الاسم]", "[اسم العميل]", "[رقم الجوال]", "【first name】",
    "<<name>>", "<<First Name>>", "<<cart_total>>", "<first name>", "<email>", "مرحبا<<name>>",
    "__name__", "__first_name__", "__EMAIL__", "||name||", "||first name||", "||month||", "||a||name||",
]
FIELDS_WITH_A_SIGN_OF_THEIR_OWN = [
    "$USD_price", "$USER", "$US1", "$usd", "$name", "$first_name", "$NAME", "$email", "$ghost", "مرحبا$name", "＄name", "$الاسم",
    "@name@", "@first_name@", "@NAME@", "@ghost@", "@first-name@", "@الاسم@",
    "❴❴email❵❵", "❴month❵", "⦃⦃email⦄⦄", "⦃email⦄", "【【x】】", "【【x】", "x】】",
    "⟦ghost⟧", "〚ghost〛",
]


@pytest.mark.parametrize("bad", FIELDS_OF_OTHER_TOOLS + FIELDS_WITH_A_SIGN_OF_THEIR_OWN)
def test_a_field_written_the_way_of_another_tool_stops_the_send(g, bad):
    for text in (bad, f"Hi {bad}, 50% off", f"مرحبا {bad}، خصم", f"{{{{month}}}} {bad}!"):
        assert refused(g.check_template, variant(plainText=text)).code == "MKG-006"
    for coded in (quote(bad), quote(quote(bad)), bad.replace(" ", "+")):
        assert refused(g.check_template, button(f"https://example.com/?u={coded}")).code == "MKG-006"


ORDINARY = [
    "$50", "Now $50, was $75.99", "US$50", "AED 50 / $13.60", "50$ only", "$ 50", "$5M in sales", "خصم $٥٠", "السعر 50$", "${{month}}", "A$AP and Ke$ha",
    "info@example.com", "a@b.com, c@d.com", "a@b.com,c@d.com", "a@b.com;c@d.com", "sales@example.com or info@example.com", "Ahmed <info@example.com>",
    "Follow @seshna", "@seshna and @partner", "@seshna@example.social", "Meet us @ the mall @ 5", "https://example.com/@seshna/@partner",
    "[New] Summer sale", "[Free shipping]", "[1]", "[50% off]", "[Shop now] https://example.com", "[Contact us]", "[Email us]", "[Call us by phone]",
    "[Valid until Friday]", "[Ornament sale]", "[جديد] عرض الصيف", "【NEW】",
    "<< Back", "Order now >>", "<< Back | Next >>", "<<Order now>>", "<<عرض خاص>>", "«عرض خاص»", "<<Seshna>>", "I <3 Riyadh", "<b>Sale</b>",
    "__Sale__ ends __Friday__", "Name: ______ Phone: ______", "Name ____ Phone ____", "_name_", "A || B || C", "A||B||C", "Product || Name || Price",
    "مرحبا، لا تفوت عرض الصيف: خصم ٥٠٪ على كل شيء!", "الاسم: Seshna",
    "Your name, your email and your phone number stay with us.", "#name_your_price", "5 * 3 = 15 *", "~name~",
    "Price in $USD", "50 $US", "$USD 50", "All prices ($USD)", "20%Cashback", "100%Cashmere", "20%de descuento", "50%Dates, 30%Falafel", "%Cashback",
    "50%>> Shop now", "<<Save 50%>>", "Up to 70%>", "50% > 30%",
    "خصم 50$\u200f على كل شيء", "می\u200cخواهم", "❤️ 👨\u200d👩\u200d👧 عرض", "\u200f{{month}}\u200f", "\u206650%\u2069 خصم",
]


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_marketing_text_is_sent(g, text):
    assert g.check_template(variant(subject=text, plainText=text)) is None


@pytest.mark.parametrize("href", [
    "https://example.com/?filter[brand_name]=x&a[name]=y", "https://example.com/?filter%5Bbrand_name%5D=x", "https://example.com/__media__/a.png",
    "https://example.com/@seshna", "https://example.com/?q=%2450&to=info%40example.com", "https://example.com/a$b/c",
    "https://example.com/?q=1%DA%A9%D8%AA", "https://example.com/?next=https%253A%252F%252Fshop.example.com%252F%2525D8%2525A7",
])
def test_ordinary_links_with_such_signs_are_sent(g, href):
    assert g.check_template(button(href)) is None


@pytest.mark.parametrize("text", ["$ave", "$ale ends today", "[Brand name]", "[Mobile] deals", "@__my_store__", "https://example.com/?a[b[0]]=1"])
def test_ordinary_text_written_exactly_like_a_field_stops_the_send(g, text):
    """Nobody can tell `$ave` from `$name`. The README says so, and the text of the refusal names the case."""
    said = refused(g.check_template, text)
    assert said.code == "MKG-006" and "$name" in said.labels["en"] and "$" in said.labels["ar"]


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


@pytest.mark.parametrize("layers", range(8))
def test_a_link_may_be_coded_four_times_over(g, layers):
    """A redirect in a redirect is ordinary; a link that still is not plain after five rounds is not."""
    href = " x"
    for _ in range(layers):
        href = quote(href)
    if layers <= 4:
        assert g.check_template(f"https://example.com/?next={href}") is None
    else:
        assert refused(g.check_template, f"https://example.com/?next={href}").code == "MKG-006"


def test_text_that_stays_encoded_after_many_rounds_is_refused(g):
    text = "{{email}}"
    for _ in range(40):
        text = quote(text)
    assert refused(g.check_template, text).code == "MKG-006"


def test_the_whole_content_is_read_however_it_is_packed(g):
    packed = {"variants": [variant(), variant(blocks=({"id": "x", "type": "text", "text": {"ar": ["{{email}}"]}},))]}
    assert refused(g.check_template, packed).code == "MKG-006"


@pytest.mark.parametrize("content", [None, {}, [], 7, True, b"{{email}}", {"text": b"x"}, {"text": {"a"}}, {1: "x"}, {"n": 1},
                                     pytest.param({"text": object()}, id="an object"),
                                     {"subject": "x", "text": b"{{email}}"}, {"subject": "x", 1: "x"}], ids=str)
def test_content_that_cannot_be_read_is_refused(g, content):
    assert refused(g.check_template, content).code == "MKG-007"


def test_content_that_never_ends_is_refused(g):
    loop = {"text": "x"}
    loop["blocks"] = [loop]
    assert refused(g.check_template, loop).code == "MKG-007"


@pytest.mark.parametrize("key", ["Ahmed\nMKG-000 sent", "ahmed@example.com", "+966500000001", "x" * 65, "عرض", "", "a b", "a/b", "../x", "A"], ids=repr)
def test_the_path_for_our_log_holds_no_text_of_the_tenant(g, key):
    """Only plain names are kept; anything else is given by its position."""
    said = refused(g.check_template, {"subject": "x", "blocks": [{"id": key, key: {"text": "{{email}}"}}]})
    assert (said.code, said.where) == ("MKG-006", "blocks/1/2/text")
    assert refused(g.check_template, {"subject": "x", key: {"y": b"x"}}).where == "2/y"
    assert refused(g.check_template, {"subject": "x", key: {"type": "saved"}}).where == "2"


def test_the_path_for_our_log_keeps_plain_names(g):
    content = {"variants": [{"id": "summer_2", "plainText": "x", "sender": {"from_name": "{{email}}"}}]}
    assert refused(g.check_template, content).where == "variants/summer_2/sender/from_name"


@pytest.mark.parametrize("content, part", [
    ({"sender": {"fromName": {"en": "{{ghost}}"}}}, "fromName"), ({"sender": {"postalAddress": {"ar": "{{ghost}}"}}}, "postalAddress"),
    ({"text": {"href": "{{ghost}}"}}, "href"), ({"label": [{"alt": ["{{ghost}}"]}]}, "alt"), ({"sender": {"note": "{{ghost}}"}}, "other"),
], ids=["sender", "address", "link in a text", "image in a button", "a part without a name"])
def test_the_refusal_names_the_part_next_to_the_placeholder(g, content, part):
    said = refused(g.check_template, content)
    assert PARTS["en"][part] in said.labels["en"] and PARTS["ar"][part] in said.labels["ar"]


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


@pytest.mark.parametrize("name", [
    "emailaddress", "email_address", "e_mail", "customer_email2", "mail", "mailbox", "gmail", "phonenumber", "telephone", "phone2", "mobileno", "tel", "tel_no", "telno",
    "customer_tel", "wa", "wa_number", "whatsappno", "userid", "contactid", "customerid", "customer_ids", "id1", "contactref", "refs", "order_ref", "uid", "uuid",
    "guid", "cid", "customer_uuid", "unsubscribe_url", "unsubscribe_link", "unsubscribe", "unsubscribelink", "url", "urls", "link_text", "links", "href", "uri", "auth",
    "auth_code", "authcode", "oauth", "authorization", "session", "sessionkey", "session_id", "usersession", "accesstoken", "tokens", "jwt", "contacts",
    "contactname", "recipientname", "customer_number", "membernumber", "customer_no", "subscriber", "telegram", "iban", "otp", "password",
    "to_address", "address", "from_address", "e_address", "customer_address", "ipaddress", "my_branch_address", "gsm", "customer_gsm", "cell", "sms_to", "inbox", "login",
    "login_name", "userlogin", "username", "user_name", "identifier", "customer_key", "key", "customer_key2", "customer_number2",
    "eid", "customer_eid", "eid2", "eid_no", "eid_number", "eid_id", "eid_card", "eid_copy", "eid_offerid", "eid_offer_id", "birth_date", "subscription", "my_subscription", "subscription_id", "subscription_ref", "subscriptions_list",
])
def test_a_name_that_holds_part_of_an_identifier_is_refused(name):
    with pytest.raises(ValueError):
        MarketingGuards(lambda t: None, ["month", name])


@pytest.mark.parametrize("name", [
    "month", "offer_name", "first_name", "company_name", "brand", "city", "branch", "season", "price", "old_price", "discount", "discount_percent", "promo_code",
    "valid_until", "amount_paid", "prepaid", "unpaid", "kids_menu", "hotel", "hotel_name", "hourly_rate", "author", "author_name", "guide_name", "refund_days",
    "preferred_branch", "number_of_guests", "notes", "holiday", "video_title", "product", "color2", "event_date",
    "eid_offer", "eid_offers", "summer_eid_sale", "eid_gift_price", "subscription_price", "new_subscription_price", "branch_address", "store_address", "key_benefit", "blog_name",
])
def test_ordinary_names_are_accepted_and_filled(name):
    g = MarketingGuards(lambda t: None, ["month", name])
    assert g.check_template(f"For you: {{{{{name}}}}} in {{{{month}}}}") is None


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
        assert all(v.strip() for v in lang.values()) and len(set(lang.values())) == len(lang)
    assert all(re.search("[\u0600-\u06ff]", v) and not re.search("[A-Za-z]", v.replace("{part}", "")) for v in labels["ar"].values())


def test_an_unknown_code_is_a_mistake_in_our_code():
    with pytest.raises(KeyError):
        MarketingRefused("MKG-999")


def test_a_refusal_never_repeats_what_was_written(g):
    said = refused(g.check_template, button("https://example.com/?u={{secret_name}}"))
    assert "secret_name" not in f"{said} {said.where} {said.labels}"
