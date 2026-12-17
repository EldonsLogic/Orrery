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

from email_connector.gate import execute_send  # noqa: E402
from email_connector.render import template_hash  # noqa: E402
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
    assert store.unsubscribe_tokens == []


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
])
def test_param_content_refused_by_outbound_filter(param):
    s = make_store()
    send = base()
    send["params"] = [param]
    provider = SandboxProvider()
    refused("EML-009", s, confirm(s, send), provider=provider)
    no_side_effects(s, provider)


def test_own_tenant_id_and_plain_words_pass():
    s = make_store()
    send = base()
    send["params"] = ["t_alpha customers, version 1.2"]
    assert run(s, confirm(s, send))[0]["sent"] == ["ct_a"]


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
