"""OPR-015 line-by-line review fixes (PR #518): adapter order, post-send record, budget port, binding clock,
audit time and attempt id, isolate nesting, catalog text. Invisible characters are written as \\u escapes only."""
import uuid

import pytest
from channel_helpers import DOMAIN, LINK_ID, Rig, by_channel, note

import channels
import channels.service as service_mod
from channels import TABLE, ChannelFailure, lint_text, load_catalog, render, render_template

FSI, PDI = "\u2068", "\u2069"


# Item 12: a missing or wrong adapter refuses before any attempt row, and the refusal is audited.
@pytest.mark.parametrize("swap", ["missing", "wrong"])
def test_missing_or_wrong_adapter_refuses_before_attempt_and_is_audited(swap):
    r = Rig()
    r.opt_in("push")
    if swap == "missing":
        del r.svc._adapters["push"]
    else:
        r.svc._adapters["push"] = r.wa
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.status == "refused" and d.reason == "adapter_failed"
    assert r.outcomes("push") == ["adapter_failed"] and r.wa.sent == []


def test_every_attempt_has_exactly_one_outcome_with_the_same_attempt_id():
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    r.wa.fail_with = channels.NotSent("provider")
    r.svc.notify(note())
    attempts = [e for e in r.audit_log if e["outcome"] == "attempt"]
    assert len(attempts) == 2
    for a in attempts:
        rows = [e for e in r.audit_log if e["attempt_id"] == a["attempt_id"]]
        assert [e["outcome"] for e in rows][0] == "attempt" and len(rows) == 2


# Item 13: once the provider accepted the message, the result is always "sent" and audited as sent.
def test_spend_record_failure_after_send_still_returns_and_audits_sent():
    r = Rig(whatsapp=True, budget=10)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: channels.SendResult(message_id="wa-1", cost_units=3)
    r.budget.fail_charge = True
    d = by_channel(r.svc.notify(note()))["whatsapp"]
    assert d.status == "sent" and d.message_id == "wa-1"
    assert r.outcomes("whatsapp") == ["attempt", "sent", "spend_record_failed"]
    failed = [e for e in r.audit_log if e["outcome"] == "spend_record_failed"][0]
    assert failed["cost_units"] == 2  # the units above the reservation that could not be recorded


def test_actual_cost_above_reservation_is_charged():
    r = Rig(whatsapp=True, budget=10)
    r.opt_in("whatsapp")
    r.wa.send = lambda m: channels.SendResult(message_id="wa-1", cost_units=3)
    assert by_channel(r.svc.notify(note()))["whatsapp"].status == "sent"
    assert r.budget.used == {"t1": 3}


def test_sent_audit_failure_does_not_turn_a_sent_message_into_a_refusal():
    r = Rig()
    r.opt_in("push")
    calls = []

    def audit(e):
        calls.append(e)
        if e["outcome"] == "sent":
            raise OSError("down")
    r.svc._audit = audit
    assert by_channel(r.svc.notify(note()))["push"].status == "sent" and len(r.push.sent) == 1


def test_unexpected_fault_before_send_is_audited_as_store_unavailable(monkeypatch):
    r = Rig()
    r.opt_in("push")
    monkeypatch.setattr(service_mod, "render_template", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.reason == "store_unavailable" and r.push.sent == []
    assert r.outcomes("push") == ["store_unavailable"]


# Item 10: the budget is a required port; missing, faulty or non-True answers refuse WhatsApp only.
def test_spend_port_is_required():
    r = Rig()
    with pytest.raises(TypeError):
        channels.ChannelService(config=r.svc._cfg, adapters={}, consent=r.consent, bindings=r.bindings,
                                settings=r.settings, audit=lambda e: None, clock=lambda: 0.0)


@pytest.mark.parametrize("fault", ["none", "raises", "not_true"])
def test_budget_store_missing_or_faulty_refuses_whatsapp_and_push_still_goes(fault):
    r = Rig(whatsapp=True)
    r.opt_in("push"); r.opt_in("whatsapp")
    if fault == "none":
        r.svc._spend = None
    elif fault == "raises":
        r.budget.fail_reserve = True
    else:
        r.budget.reserve = lambda *a: "yes"
    d = by_channel(r.svc.notify(note()))
    assert d["whatsapp"].reason == "budget_exhausted" and r.wa.sent == []
    assert d["push"].status == "sent"
    assert "attempt" not in r.outcomes("whatsapp")


# Item 14: spent + expected cost may never pass the budget; a binding verified in the future refuses.
def test_budget_counts_the_next_message_before_sending():
    r = Rig(whatsapp=True, budget=3)
    r.opt_in("whatsapp")
    r.budget.used["t1"] = 3
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "budget_exhausted"
    r.budget.used["t1"] = 2
    assert by_channel(r.svc.notify(note(event_id="evt-0002")))["whatsapp"].status == "sent"
    assert r.budget.used["t1"] == 3


def test_zero_budget_blocks_whatsapp():
    r = Rig(whatsapp=True, budget=0)
    r.opt_in("whatsapp")
    assert by_channel(r.svc.notify(note()))["whatsapp"].reason == "budget_exhausted"


def test_binding_verified_in_the_future_is_refused():
    r = Rig()
    r.opt_in("push")
    r.now[0] -= 1
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.reason == "binding_expired" and r.push.sent == []


def test_spend_is_isolated_per_tenant():
    r = Rig(whatsapp=True, budget=1, tenants=("t1", "t2"))
    r.opt_in("whatsapp", tenant="t1"); r.opt_in("whatsapp", tenant="t2")
    assert by_channel(r.svc.notify(note(tenant_id="t1")))["whatsapp"].status == "sent"
    assert by_channel(r.svc.notify(note(tenant_id="t1", event_id="evt-0002")))["whatsapp"].reason == "budget_exhausted"
    assert by_channel(r.svc.notify(note(tenant_id="t2")))["whatsapp"].status == "sent"
    assert r.budget.used == {"t1": 1, "t2": 1}


# Item 15: every audit event carries the time and an attempt id.
def test_every_audit_event_has_time_and_attempt_id():
    r = Rig(whatsapp=True)
    r.opt_in("push")
    r.svc.notify(note())
    r.svc.notify(note(count=0))
    assert r.audit_log
    for e in r.audit_log:
        assert e["at"] == 1000.0
        uuid.UUID(e["attempt_id"])
    push_ids = {e["attempt_id"] for e in r.audit_log if e.get("channel") == "push"}
    wa_ids = {e["attempt_id"] for e in r.audit_log if e.get("channel") == "whatsapp"}
    assert len(push_ids) == 1 and push_ids.isdisjoint(wa_ids)


# Item 17: isolates must nest in order.
@pytest.mark.parametrize("text", [f"x {PDI}a{FSI} y", f"{FSI}a{PDI}{PDI}{FSI}", f"{FSI}{FSI}a{PDI}", f"a{PDI}"])
def test_lint_rejects_isolates_out_of_order(text):
    with pytest.raises(ChannelFailure):
        lint_text(text, DOMAIN)


@pytest.mark.parametrize("text", [f"{FSI}a{PDI} {FSI}b{PDI}", f"{FSI}a {FSI}b{PDI}{PDI}", "plain"])
def test_lint_allows_isolates_in_order(text):
    lint_text(text, DOMAIN)


# Items 5 and 16: text lives in the web catalog; Python keeps codes and keys only.
def test_error_render_returns_key_only():
    out = render("budget_exhausted")
    assert out == {"code": "budget_exhausted", "message_key": "channels.errors.budget_exhausted"}
    assert render("nonsense")["code"] == "invalid_notification"


def test_catalog_has_every_error_and_template_key_in_both_locales():
    for loc in ("en", "ar"):
        cat = load_catalog()[loc]
        assert set(TABLE) <= set(cat["errors"]) and all(cat["errors"][c] for c in TABLE)
        assert set(channels.KINDS) == set(cat["templates"])


@pytest.mark.parametrize("count,word", [(1, "عنصر واحد"), (2, "عنصران"), (3, "3 عناصر"), (11, "11 عنصرًا"),
                                        (100, "100 عنصر"), (103, "103 عناصر")])
def test_arabic_plural_forms(count, word):
    assert word in render_template("approval_waiting", "ar", count, f"https://{DOMAIN}/n/{LINK_ID}")


def test_english_plural_forms():
    link = f"https://{DOMAIN}/n/{LINK_ID}"
    assert "1 item waiting" in render_template("approval_waiting", "en", 1, link)
    assert "2 items waiting" in render_template("approval_waiting", "en", 2, link)
    assert "(s)" not in render_template("report_ready", "en", 2, link)


def test_missing_catalog_refuses(monkeypatch, tmp_path):
    r = Rig(catalog_dir=str(tmp_path))
    r.opt_in("push")
    d = by_channel(r.svc.notify(note()))["push"]
    assert d.reason == "template_unavailable" and r.push.sent == []


def test_template_module_holds_no_invisible_literals():
    import pathlib
    for mod in (channels.templates, channels.errors, channels.service):
        src = pathlib.Path(mod.__file__).read_text(encoding="utf-8")
        assert not any(c in src for c in (FSI, PDI, "\u202e", "\u200b"))
