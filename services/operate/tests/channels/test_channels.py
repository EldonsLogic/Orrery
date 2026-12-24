"""OPR-015: push-first channel port, WhatsApp opt-in behind a flag, consent and tenant checks, fail closed."""
import pytest
from channel_helpers import DOMAIN, LINK_ID, Rig, by_channel, note

from fakes import FakeAdapter

from channels import KINDS as TEMPLATES, ChannelFailure, lint_text, render_template


def test_push_sent_with_consent_and_binding_and_content_free():
    r = Rig()
    r.opt_in("push")
    d = by_channel(r.svc.notify(note()))
    assert d["push"].status == "sent"
    (m,) = r.push.sent
    assert m.link == f"https://{DOMAIN}/n/{LINK_ID}" and "2" in m.text
    assert m.address == "https://push.example.test/send/push-addr-u1"
    assert "t1" not in m.text and "u1" not in m.text


def test_push_without_consent_or_binding_is_refused():
    r = Rig()
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_consent"
    r.consent.grant("t1", "u1", "push", "notifications", 1.0, text_version="consent-v1", language="ar")
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_binding"
    assert r.push.sent == []


def test_whatsapp_off_by_default_even_with_consent():
    r = Rig(whatsapp=False)
    r.opt_in("push"); r.opt_in("whatsapp")
    d = by_channel(r.svc.notify(note()))
    assert d["whatsapp"].reason == "channel_disabled" and r.wa.sent == []
    assert d["push"].status == "sent"


def test_whatsapp_needs_tenant_clearance():
    r = Rig(whatsapp=True, cleared=False)
    r.opt_in("whatsapp")
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "tenant_not_cleared"
    assert r.wa.sent == []


def test_whatsapp_sent_when_flag_clearance_consent_binding():
    r = Rig(whatsapp=True)
    r.opt_in("whatsapp")
    d = by_channel(r.svc.notify(note(locale="ar")))
    assert d["whatsapp"].status == "sent"
    assert r.wa.sent[0].template_id == "approval_waiting" and r.wa.sent[0].locale == "ar"
    assert any(0x0600 <= ord(c) <= 0x06FF for c in r.wa.sent[0].text)


def test_consent_is_per_channel_and_per_user_and_tenant():
    r = Rig(whatsapp=True)
    r.opt_in("push", user="u2")
    assert by_channel(r.svc.notify(note(user_id="u1")))["push"].reason == "no_consent"
    r.opt_in("push", user="u1", tenant="t2")
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_consent"


def test_revoked_consent_stops_sends():
    r = Rig()
    r.opt_in("push")
    r.consent.revoke("t1", "u1", "push", "notifications", 5.0)
    assert by_channel(r.svc.notify(note()))["push"].reason == "consent_revoked"
    assert r.push.sent == []


def test_expired_binding_refused():
    r = Rig()
    r.opt_in("push")
    r.now[0] += 91 * 86400
    assert by_channel(r.svc.notify(note()))["push"].reason == "binding_expired"


def test_revoked_binding_refused():
    r = Rig()
    r.opt_in("push")
    r.bindings.revoke("t1", "u1", "push")
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_binding"


def test_budget_blocks_whatsapp_but_push_still_goes():
    r = Rig(whatsapp=True, budget=1)
    r.opt_in("push"); r.opt_in("whatsapp")
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    d = by_channel(r.svc.notify(note(event_id="evt-0002")))
    assert d["whatsapp"].reason == "budget_exhausted" and d["push"].status == "sent"
    assert len(r.wa.sent) == 1 and len(r.push.sent) == 2


def test_adapter_failure_fails_closed_and_does_not_leak_exception():
    r = Rig()
    r.opt_in("push")
    r.push.fail_with = RuntimeError("secret provider detail")
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "adapter_failed"
    assert "secret" not in repr(r.audit_log)


def test_store_failure_fails_closed():
    r = Rig()
    r.opt_in("push")
    r.consent.fail = True
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "store_unavailable" and r.push.sent == []


def test_audit_unavailable_blocks_send():
    r = Rig()
    r.opt_in("push")
    r.svc._audit = lambda e: (_ for _ in ()).throw(OSError("down"))
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.reason == "audit_unavailable" and r.push.sent == []


def test_audit_has_hash_not_text():
    r = Rig()
    r.opt_in("push")
    r.svc.notify(note())
    sent = [e for e in r.audit_log if e["outcome"] == "sent"][0]
    assert sent["tenant_id"] == "t1" and sent["channel"] == "push" and len(sent["content_sha256"]) == 64
    assert "text" not in sent


@pytest.mark.parametrize("bad", [
    dict(kind="approve_invoice"), dict(count=0), dict(count=1000), dict(count=True), dict(locale="fr"),
    dict(link_id="x"), dict(link_id="a/../b" * 5), dict(tenant_id=""), dict(user_id=None)])
def test_invalid_notification_refused_without_sending(bad):
    r = Rig()
    r.opt_in("push")
    ds = r.svc.notify(note(**bad))
    assert {d.reason for d in ds} == {"invalid_notification"} and r.push.sent == []


def test_every_template_exists_in_both_languages_and_passes_lint():
    assert set(TEMPLATES) == {"approval_waiting", "report_ready", "run_failed"}
    for kind in TEMPLATES:
        for loc in ("en", "ar"):
            text = render_template(kind, loc, 3, f"https://{DOMAIN}/n/{LINK_ID}")
            lint_text(text, DOMAIN)
        assert render_template(kind, "ar", 3, "https://x") != render_template(kind, "en", 3, "https://x")


def test_arabic_brand_and_link_use_bidi_isolates_and_brand_is_latin():
    text = render_template("report_ready", "ar", 1, f"https://{DOMAIN}/n/{LINK_ID}")
    assert "Seshna" in text and "\u2068" in text and "\u2069" in text


@pytest.mark.parametrize("text", [
    "Open Frappe now", "see ERPNext", "go to https://evil.example/x", "http://app.example.test.evil.com/x",
    "bad \u202e override", "token sk-abcdefghijklmnop"])
def test_lint_rejects(text):
    with pytest.raises(ChannelFailure):
        lint_text(text, DOMAIN)


def test_lint_allows_platform_domain_link():
    lint_text(f"Open https://{DOMAIN}/n/{LINK_ID}", DOMAIN)


def test_no_approval_capability_exists():
    r = Rig()
    assert not any(hasattr(r.svc, n) for n in ("approve", "decide", "submit", "post", "pay"))
    assert not any(hasattr(FakeAdapter("push"), n) for n in ("approve", "receive"))


def test_unknown_adapter_channel_refused():
    with pytest.raises(ValueError):
        FakeAdapter("sms")


class _BadResult:
    message_id = None
    cost_units = None


def test_bad_adapter_result_still_counts_as_sent_and_spends_budget():
    r = Rig(whatsapp=True, budget=1)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: _BadResult()
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    assert r.budget.used == {"t1": 1}
    assert by_channel(r.svc.notify(note(event_id="evt-0002")))["whatsapp"].reason == "budget_exhausted"


def test_wrong_purpose_consent_refused():
    r = Rig()
    r.opt_in("push")
    r.consent.grant("t1", "u1", "push", "marketing", 1.0, text_version="consent-v1", language="ar")
    r.consent._rows[("t1", "u1", "push", "notifications")] = r.consent._rows.pop(("t1", "u1", "push", "marketing"))
    assert by_channel(r.svc.notify(note()))["push"].reason == "no_consent"


def test_flag_must_be_literal_true():
    r = Rig(whatsapp="false")
    r.opt_in("whatsapp")
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "channel_disabled"


def test_binding_and_settings_faults_fail_closed():
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    r.bindings.fail = True
    assert by_channel(r.svc.notify(note()))["push"].reason == "store_unavailable"
    r.bindings.fail = False
    r.settings.whatsapp_cleared = lambda t: (_ for _ in ()).throw(OSError())
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "store_unavailable"
    assert r.wa.sent == []


def test_adapter_with_wrong_channel_refused_by_service():
    r = Rig()
    r.opt_in("push")
    r.svc._adapters["push"] = r.wa
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.reason == "adapter_failed" and r.wa.sent == []


def test_invalid_notification_is_audited_and_audit_carries_no_text_or_error_type():
    r = Rig()
    r.opt_in("push")
    r.svc.notify(note(count=0))
    assert r.audit_log[0]["outcome"] == "invalid_notification"
    r.push.fail_with = RuntimeError("x")
    r.svc.notify(note())
    blob = repr(r.audit_log)
    assert "RuntimeError" not in blob and "waiting for you" not in blob


@pytest.mark.parametrize("text", [
    "ERP Next", "fr\u200bappe", "Open https://app.example.test:x@evil.com/", "x \u2068 unbalanced",
    "zero\u2060width", "https://app.example.test:8443/n/x"])
def test_lint_rejects_more(text):
    with pytest.raises(ChannelFailure):
        lint_text(text, DOMAIN)


def test_valid_link_id_with_secret_like_word_is_not_refused():
    r = Rig()
    r.opt_in("push")
    d = by_channel(r.svc.notify(note(link_id="otp-code-key_sk-abcdefghij")))["push"]
    assert d.status == "sent"
