"""DSC-026: the one-click unsubscribe endpoint (RFC 8058, contract section 8). Synthetic data only."""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector import unsubscribe  # noqa: E402
from email_connector.gate import sha256_of  # noqa: E402
from email_connector.sandbox_provider import SandboxProvider  # noqa: E402
from test_send_gate import OTHER, T, base, confirm, make_store, refused, run  # noqa: E402

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "connector-email.schema.json").read_text())
FORM = {"content-type": "application/x-www-form-urlencoded"}
MULTIPART = ("--b1\r\nContent-Disposition: form-data; name=\"List-Unsubscribe\"\r\n\r\nOne-Click\r\n--b1--\r\n").encode()


def mailed(store=None, key="01JF0000000000000000000000", provider=None):
    """A real marketing send: returns the store and the token in the List-Unsubscribe header."""
    store = store or make_store()
    _, provider = run(store, confirm(store, dict(base(), idempotencyKey=key)), provider=provider)
    return store, re.search(r"/u/([0-9a-f]{32})>", provider.outbox[-1]["headers"]["List-Unsubscribe"])[1]


def post(store, token, body=b"List-Unsubscribe=One-Click", headers=FORM, now=NOW, ip="198.51.100.7", method="POST"):
    return unsubscribe.handle(store, token, {"method": method, "headers": headers, "body": body, "sourceIp": ip}, now)


def nothing_written(store):
    return not store.suppressions and not store.delivery_events and all(c["status"] == "granted" for c in store.consents)


def test_the_post_stops_marketing_at_once_and_leaves_invoices_alone():
    s, token = mailed()
    assert post(s, token)[0] == 200
    [entry], [event] = s.suppressions, s.delivery_events
    [revoke] = [c for c in s.consents if c["status"] == "revoked"]
    assert (entry["reason"], entry["scope"], entry["contactRef"], entry["state"]) == ("unsubscribe", "marketing", "ct_a", "active")
    assert (revoke["contactRef"], revoke["revokedBy"], revoke["country"]) == ("ct_a", "contact_request", "SA")
    assert (event["eventType"], event["unsubscribeSource"], event["suppressionId"], event["consentRevocationRef"],
            event["providerMessageId"]) == ("unsubscribed", "one_click_post", entry["suppressionId"], revoke["id"], "sbx_1")
    refused("EML-005", s, confirm(s, dict(base(), idempotencyKey="01JF0000000000000000000001")))
    invoice = confirm(s, dict(base("transactional"), idempotencyKey="01JF0000000000000000000002"))
    assert run(s, invoice)[0]["sent"] == ["ct_a"]


def test_the_event_has_the_shape_of_the_contract():
    s, token = mailed()
    post(s, token)
    [event], shape = s.delivery_events, SCHEMA["$defs"]["deliveryEvent"]
    hook, inner = event["webhook"], shape["properties"]["webhook"]
    assert set(shape["required"]) <= set(event) <= set(shape["properties"])
    assert set(inner["required"]) == set(hook) and hook["scheme"] == "one_click_token"
    assert re.search(SCHEMA["$defs"]["providerId"]["pattern"], hook["providerEventId"])


def test_the_token_is_in_no_record():
    s, token = mailed()
    post(s, token)
    post(s, token)
    records = [s.audit, s.delivery_events, s.suppressions, s.consents, s.unsubscribe_tokens, s.dedup]
    assert token not in str(records)
    assert sha256_of(token) not in str([s.audit, s.delivery_events, s.suppressions, s.consents])


@pytest.mark.parametrize("body,headers", [
    (b"List-Unsubscribe=One-Click", {}), (b"List-Unsubscribe=One-Click\r\n", {"Content-Type": "text/plain"}),
    (b"List%2DUnsubscribe=One%2DClick", FORM), (MULTIPART, {"Content-Type": "multipart/form-data; boundary=b1"})])
def test_both_body_forms_of_the_rfc_are_read(body, headers):
    s, token = mailed()
    assert post(s, token, body, headers)[0] == 200 and s.suppressions


@pytest.mark.parametrize("body,headers", [
    (b"", FORM), (b"List-Unsubscribe=Two", FORM), (b"a=b", FORM), (b"List-Unsubscribe=One-Click&a=b", FORM),
    (b"List-Unsubscribe=One-Click&a=", FORM),
    (b"List-Unsubscribe=One-Click&List-Unsubscribe=One-Click", FORM), (b"\xff\xfe", FORM), (None, FORM),
    (MULTIPART, {"content-type": "multipart/form-data"}), (MULTIPART, {"content-type": "multipart/form-data; boundary=x"}),
    (MULTIPART.replace(b"One-Click", b"Other"), {"content-type": "multipart/form-data; boundary=b1"}),
    (MULTIPART, {"content-type": "multipart/form-data; boundary=b1\r\nX: y"})])
def test_another_body_changes_nothing(body, headers):
    s, token = mailed()
    assert post(s, token, body, headers)[0] == 400 and nothing_written(s)


def test_a_large_body_changes_nothing():
    s, token = mailed()
    assert post(s, token, b"List-Unsubscribe=One-Click" + b" " * 4096)[0] == 413 and nothing_written(s)


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_opening_the_link_shows_a_page_and_never_reads_or_changes_the_store(method):
    """Mail scanners open links by themselves: only the button may unsubscribe."""
    s, token = mailed()
    s.fail = True
    status, headers, page = post(s, token, method=method)
    assert status == 200 and token not in page and '<form method="post">' in page
    assert 'name="List-Unsubscribe" value="One-Click"' in page
    s.fail = False
    assert nothing_written(s)


@pytest.mark.parametrize("method", ["PUT", "DELETE", "OPTIONS", "post", None])
def test_another_method_is_405(method):
    s, token = mailed()
    status, headers, _ = post(s, token, method=method)
    assert status == 405 and headers["Allow"] == "GET, HEAD, POST" and nothing_written(s)


def test_no_answer_redirects_sets_a_cookie_or_may_be_kept_or_framed():
    s, token = mailed()
    answers = [post(s, token, method="GET"), post(s, token), post(s, "0" * 32), post(s, token, b"x"), post(s, "x")]
    assert [a[0] for a in answers] == [200, 200, 404, 400, 404]
    for _, headers, _ in answers:
        assert not {"location", "set-cookie", "refresh"} & {h.lower() for h in headers}
        assert headers["Cache-Control"] == "no-store" and headers["Referrer-Policy"] == "no-referrer"
        assert "default-src 'none'" in headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]


@pytest.mark.parametrize("token", ["0" * 32, "", "x", "0" * 31, "0" * 33, "A" * 32, "0" * 32 + "\n", None, 7, "../x"])
def test_an_unknown_token_is_404_and_changes_nothing(token):
    s, _ = mailed()
    assert post(s, token)[0] == 404 and nothing_written(s)


def test_the_token_of_one_person_never_touches_another_or_another_company():
    s, first = mailed()
    send = dict(base(), idempotencyKey="01JF0000000000000000000005", contactRef="ct_b", consentRef="cr_ct_b")
    run(s, confirm(s, send))
    post(s, first)
    assert [e["contactRef"] for e in s.suppressions] == ["ct_a"]
    assert {(c["tenantId"], c["contactRef"]) for c in s.consents if c["status"] == "revoked"} == {(T, "ct_a")}
    assert all(e["tenantId"] == T for e in s.suppressions + s.delivery_events) and OTHER not in str(s.audit)


def test_a_repeat_is_200_and_writes_nothing_more():
    s, token = mailed()
    for hours in (0, 1, 24 * 30):  # also after the dedup memory has ended
        assert post(s, token, now=NOW + timedelta(hours=hours))[0] == 200
    assert (len(s.suppressions), len(s.delivery_events), len([c for c in s.consents if c["status"] == "revoked"])) == (1, 1, 1)


def test_the_same_link_works_again_after_the_person_opted_in_again():
    s, token = mailed()
    post(s, token)
    later = NOW + timedelta(days=1)
    stamp = later.strftime("%Y-%m-%dT%H:%M:%SZ")
    s.consents.append(dict(s.consents[0], id="cr_again", recordedAt=stamp, capturedAt=stamp))
    assert post(s, token, now=later + timedelta(hours=1))[0] == 200
    assert len(s.suppressions) == 2 and max(s.consents, key=lambda c: c["recordedAt"])["status"] == "revoked"


@pytest.mark.parametrize("table", ["unsubscribe_tokens", "dedup", "suppressions", "consents", "delivery_events", "audit"])
def test_a_store_failure_is_503_never_a_false_yes_and_the_next_try_works(table):
    s, token = mailed()
    s.fail_tables = {table}
    if table == "dedup":
        s.fail = True
    assert post(s, token)[0] == 503
    s.fail_tables, s.fail = set(), False
    assert post(s, token)[0] == 200
    assert (len(s.suppressions), len([c for c in s.consents if c["status"] == "revoked"])) == (1, 1)


def test_it_works_after_the_connection_the_contact_and_the_send_record_are_gone():
    """A person can press the link in an old email at any time."""
    s, token = mailed()
    for table in (s.capabilities, s.contacts, s.recipient_claims, s.provider_messages):
        table.clear()
    assert post(s, token)[0] == 200 and s.suppressions[0]["contactRef"] == "ct_a"
    assert [c for c in s.consents if c["status"] == "revoked"]


def test_guessing_tokens_is_slowed_but_a_real_token_from_the_same_address_always_works():
    """Large mail providers post for many people from a few addresses: they must never be turned away."""
    s, token = mailed()
    answers = [post(s, "%032x" % n)[0] for n in range(unsubscribe.UNKNOWN_PER_MINUTE + 2)]
    assert answers[0] == 404 and answers[-3:] == [404, 429, 429]
    assert post(s, "0" * 32)[1]["Retry-After"] == "60"
    assert post(s, "0" * 32, ip="203.0.113.9")[0] == 404  # counted for each address
    assert post(s, token)[0] == 200 and s.suppressions
    assert post(s, "0" * 32, now=NOW + timedelta(seconds=61))[0] == 404


@pytest.mark.parametrize("request_", [{"method": "POST"}, {"method": "POST", "body": None, "headers": None}])
def test_a_post_without_a_body_is_refused_in_plain_words(request_):
    s, token = mailed()
    status, _, page = unsubscribe.handle(s, token, request_, NOW)
    assert status == 400 and unsubscribe.LABELS["en"]["unreadable"] in page and nothing_written(s)


def test_a_label_is_shown_as_text_everywhere_on_the_page(monkeypatch):
    words = {key: "<b>" + text for key, text in unsubscribe.LABELS["en"].items()}
    monkeypatch.setattr(unsubscribe, "LABELS", {"ar": words, "en": words})
    page = post(make_store(), "0" * 32, method="GET")[2]
    assert "<b>" not in page and page.count("&lt;b&gt;") == 8  # two texts and a button for each language, title twice


def test_every_text_is_there_in_both_languages_and_names_no_engine():
    labels = unsubscribe.LABELS
    assert set(labels) == {"en", "ar"} and set(labels["en"]) == set(labels["ar"])
    assert all(re.search("[\u0600-\u06ff]", text) for text in labels["ar"].values())
    page = post(make_store(), "0" * 32, method="GET")[2]
    assert 'lang="ar" dir="rtl"' in page and 'lang="en" dir="ltr"' in page
    assert labels["ar"]["confirm"] in page and labels["en"]["confirm"] in page
    assert not re.search("frappe|erpnext|orrery", (page + str(labels)).lower())
    assert not re.search(r"#[0-9a-f]{3,6}\b|rgb|font-family|<script", page)
