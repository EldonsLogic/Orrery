"""OPR-015 line-by-line review of PR #518 at 02302cae: claim keyed per user, binding address checked before any claim
or spend, provider cost charged in full, platform domain checked at config time, and a lint that refuses hidden
characters by Unicode category and text glued to the link. Invisible characters are written as \\u escapes only."""
import pytest
from channel_helpers import DOMAIN, LINK_ID, Rig, by_channel, note

from channels import ChannelConfig, ChannelFailure, lint_text, render_template
from channels.models import KINDS, LOCALES, Binding

LINK = f"https://{DOMAIN}/n/{LINK_ID}"


# Item 13: one event may notify several users; each gets it once.
def test_two_users_of_one_event_both_get_it_and_a_redelivery_is_duplicate():
    r = Rig(whatsapp=True)
    for u in ("u1", "u2"):
        r.opt_in("push", user=u)
        r.opt_in("whatsapp", user=u)
    for u in ("u1", "u2"):
        assert [d.status for d in r.svc.notify(note(user_id=u))] == ["sent", "sent"]
    assert [d.reason for d in r.svc.notify(note(user_id="u2"))] == ["duplicate", "duplicate"]
    assert len(r.push.sent) == 2 and len(r.wa.sent) == 2


# Item 15: a bad binding address refuses before the claim and the reservation; nothing is spent or sent.
@pytest.mark.parametrize("address", [None, 123, "", "a\nb", "a b", "a​b", "a\u0085b", "x" * 2049, {"k": 1}, b"abc"])
def test_bad_binding_address_refuses_before_claim_and_spend(address):
    r = Rig(whatsapp=True)
    r.opt_in("whatsapp")
    r.bindings._rows[("t1", "u1", "whatsapp")] = Binding("t1", "u1", "whatsapp", address, r.now[0])
    d = by_channel(r.svc.notify(note()))["whatsapp"]
    assert (d.status, d.reason) == ("refused", "no_binding")
    assert r.wa.sent == [] and r.budget.used.get("t1", 0) == 0 and r.claims.claimed == set()


def test_address_limit_is_config_and_a_long_valid_address_passes():
    r = Rig(whatsapp=True)
    r.opt_in("whatsapp", address="https://push.example.test/send/" + "A" * 400)
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    for bad in (0, -1, None, True, 1.5):
        with pytest.raises(ValueError):
            ChannelConfig(platform_domain=DOMAIN, address_max_len=bad)


# Item 14: the budget records what the provider charged; the cap only raises a flag.
def test_cost_above_the_cap_is_charged_in_full_and_flagged():
    r = Rig(whatsapp=True, budget=10)
    r.opt_in("whatsapp")
    r.wa.cost = 50
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    sent = [e for e in r.audit_log if e["channel"] == "whatsapp" and e["outcome"] == "sent"][0]
    assert sent["cost_units"] == 50 and sent["cost_clamped"] is True and r.budget.used["t1"] == 50
    assert by_channel(r.svc.notify(note(event_id="evt-0002")))["whatsapp"].reason == "budget_exhausted"


# Item 11: a broken platform domain fails at start-up, not at every send.
@pytest.mark.parametrize("domain", ["", "localhost", "App.example.test", "app.example.test/x", "app.example.test:8443",
                                    "https://app.example.test", "a@b.example", " app.example.test", None, 5,
                                    "app..example.test", "app.example.test\n"])
def test_platform_domain_must_be_a_lower_case_host(domain):
    with pytest.raises(ValueError):
        ChannelConfig(platform_domain=domain)


# Item 19: hidden characters are refused by category, also when they split an engine name.
HIDDEN = ["⁡", "⁢", "⁣", "⁤", "⁪", "᠎", "￹", "\U000e0001", "\U000e0020", "\u0085",
          " ", " ", "​", "‮", "­", "", "\t"]


@pytest.mark.parametrize("ch", HIDDEN)
def test_lint_refuses_hidden_characters(ch):
    with pytest.raises(ChannelFailure):
        lint_text(f"Open{ch} the app {LINK}", DOMAIN, link=LINK)


@pytest.mark.parametrize("ch", HIDDEN + ["͏", "️", "̲", "ᅟ", "ᅠ", "ㅤ", "ﾠ", "ـ",
                                         " ", " ", "_", ".", "-"])
@pytest.mark.parametrize("word", ["frappe", "ERPNext"])
def test_lint_refuses_a_split_engine_name(ch, word):
    with pytest.raises(ChannelFailure):
        lint_text(f"Runs on {word[:3]}{ch}{word[3:]} {LINK}", DOMAIN, link=LINK)


@pytest.mark.parametrize("tail", ["/../../other/path", "?next=evil", "#x", "extra", ".", "/"])
def test_lint_refuses_text_glued_after_the_link(tail):
    with pytest.raises(ChannelFailure):
        lint_text(f"Open {LINK}{tail}", DOMAIN, link=LINK)


def test_lint_accepts_link_before_space_newline_isolate_or_end():
    for text in (f"Open {LINK}", f"Open {LINK} now", f"Open {LINK}\nnow", f"Open ⁨{LINK}⁩ now"):
        lint_text(text, DOMAIN, link=LINK)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("count", [1, 2, 3, 11, 100, 999])
def test_every_catalog_template_still_passes_the_lint(kind, locale, count):
    lint_text(render_template(kind, locale, count, LINK), DOMAIN, link=LINK)


# Sam's fix-check at a25ce487, Low 1: a combining mark that NFKC would recompose into one letter still splits nothing.
@pytest.mark.parametrize("word", ["ERṔNext", "fráppe", "érpnext", "frappé"])
def test_lint_refuses_an_engine_name_with_a_composing_mark(word):
    with pytest.raises(ChannelFailure):
        lint_text(f"Runs on {word} {LINK}", DOMAIN, link=LINK)


# Sam's fix-check at a25ce487, Low 2: an IPv4 address that ends a sentence is still an address.
@pytest.mark.parametrize("text", ["1.2.3.4.", "see 192.168.1.1. now", "see 10.0.0.1, now", "(10.0.0.1)"])
def test_lint_refuses_an_ipv4_address_before_punctuation(text):
    with pytest.raises(ChannelFailure):
        lint_text(f"{text} {LINK}", DOMAIN, link=LINK)


# Delta review of #518, Low 1: any non-letter, non-digit character between the letters of the engine name hides nothing.
_SPLIT_NAMES = ["fr\u2011appe", "fr\u2010appe", "fr\u2013appe", "fr\u00b7appe", "fr'appe", "fr/appe", "f,r,a,p,p,e",
                "fr\u2800appe", "fr\u02c8appe",
                "".join(chr(0x249C + ord(c) - 97) for c in "frappe")]  # parenthesised letters, NFKD "(f)(r)..."


@pytest.mark.parametrize("word", _SPLIT_NAMES)
def test_lint_refuses_an_engine_name_split_by_any_non_letter(word):
    with pytest.raises(ChannelFailure):
        lint_text(f"Runs on {word} {LINK}", DOMAIN, link=LINK)


# Delta review of #518, Low 2: an address glued to a letter, digit, dot-word or underscore is still an address.
@pytest.mark.parametrize("text", ["10.0.0.1\u0628", "\u062810.0.0.1", "10.0.0.1.\u0628", "10.0.0.1.x", "10.0.0.1_", "_10.0.0.1", "v1.2.3.4"])
def test_lint_refuses_an_ipv4_address_glued_to_other_characters(text):
    with pytest.raises(ChannelFailure):
        lint_text(f"{text} {LINK}", DOMAIN, link=LINK)


def test_lint_accepts_an_ordinary_number():
    lint_text(f"You have 12 new messages, 3.5 stars, v1.2 {LINK}", DOMAIN, link=LINK)
