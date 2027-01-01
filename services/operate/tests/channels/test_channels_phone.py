"""Opt-in and proof of a phone (OPR-015, design sections 5 and 9): whose it is, what they agreed to, and how it ends."""
import dataclasses
import hashlib
import logging
import re
import secrets
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from channel_helpers import Rig, by_channel, note, wait_until
from channels_pg import KEY
from fakes import XorBox

import channels
from channels import (CONSENT_VERSIONS, AddressVault, IdentityPeople, NotSent, PersonRefused, PhoneOptIn, consent_text,
                      load_catalog)
from channels import phone as phone_mod
from channels.people import BoundedPeople

ROOT = Path(__file__).resolve().parents[4]
A, B = "+966500000001", "+966500000002"
U1, U2, T2 = ("t1", "u1"), ("t1", "u2"), ("t2", "u1")


def fresh(who):
    return ("fresh", *who)


class Phones(Rig):
    def __init__(self, whatsapp=True, **kw):
        super().__init__(whatsapp=whatsapp, **{"tenants": ("t1", "t2"), **kw})
        self.audit = lambda e: self.audit_log.append(e)
        self.phones = PhoneOptIn(self.people, self.store, self.svc, lambda e: self.audit(e), lambda: self.now[0])

    def ask(self, who=U1, phone=A, locale="en"):
        o = self.phones.offer(who, locale)
        self.phones.send_code(fresh(who), o.opt_in_id, phone, locale)
        return o

    def code(self):
        return re.search(r"\d{6}", self.wa.sent[-1].text)[0]

    def link(self, who=U1, phone=A):
        o = self.ask(who, phone)
        self.phones.confirm(who, o.opt_in_id, self.code())
        return o

    def rows(self):
        return [e["outcome"] for e in self.audit_log if e["event"] == "channel.opt_in"]

    def send(self, **kw):
        return by_channel(self.svc.notify(note(**kw)))["whatsapp"]


def refused(code, call, *args):
    with pytest.raises(PersonRefused) as e:
        call(*args)
    assert e.value.code == code and e.value.message_key == f"channels.person.{code}"


ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
PERSIAN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def wrong(code):
    return f"{(int(code) + 1) % 10 ** 6:06d}"


# --- the way in -------------------------------------------------------------------------------------------------------
def test_a_person_links_their_phone_and_gets_the_next_reminder_there():
    r = Phones()
    assert r.send().reason == "no_consent"
    o = r.link()
    c, b = r.consent.latest("t1", "u1", "whatsapp", "notifications"), r.bindings.get("t1", "u1", "whatsapp")
    assert (c.granted_by, c.text_version, c.language) == ("u1", o.text_version, "en") and b.address == A
    assert o.text == consent_text("whatsapp", c.text_version, c.language)
    assert r.send(event_id="evt-2").status == "sent" and r.wa.sent[-1].address == A
    assert r.rows() == ["linked"] and r.audit_log[-2]["consent_id"] == c.consent_id


def test_the_code_goes_to_the_number_and_to_no_record():
    r = Phones()
    r.ask()
    m, code = r.wa.sent[-1], r.code()
    assert (m.address, m.template_id, m.link) == (A, "phone_code", "") and "10 minutes" in m.text and "Seshna" in m.text
    rows = [e for e in r.audit_log if e.get("template_id") == "phone_code"]
    assert [e["outcome"] for e in rows] == ["attempt", "sent"] and r.budget.used == {"t1": 1}
    kept = repr(r.audit_log) + repr(r.store.rows)
    assert code not in kept.replace(A, "") and A not in repr(r.audit_log)
    hashes = {e["content_sha256"] for e in rows}
    assert hashlib.sha256(m.text.encode()).hexdigest() not in hashes  # six digits would be found from it
    tries = {hashlib.sha256(m.text.replace(code, f"{i:06d}").encode()).hexdigest() for i in range(0, 10 ** 6, 9973)}
    assert not tries & hashes


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_every_word_a_person_reads_exists_in_both_languages(locale):
    said = load_catalog()[locale]
    assert set(said["person"]) == channels.PERSON and all(said["person"].values())
    for channel, versions in CONSENT_VERSIONS.items():
        assert set(said["consent"][channel]) >= set(versions)
        assert all("Seshna" in consent_text(channel, v, locale) for v in versions)


# A published text is what people agreed to. To change one, add a version; never edit the hash of an old one.
PUBLISHED = {
    ("push", "consent-v1", "en"): "1d29ed949f55220d",
    ("push", "consent-v1", "ar"): "fe5fa32a80c3c9ac",
    ("whatsapp", "consent-v1", "en"): "51a3d56a824a1cc7",
    ("whatsapp", "consent-v1", "ar"): "0b1620cf4ad217ee",
}


def test_a_published_consent_text_is_never_edited():
    now = {(c, v, lang): hashlib.sha256(load_catalog()[lang]["consent"][c][v].encode()).hexdigest()[:16]
           for c in load_catalog()["en"]["consent"] for v in load_catalog()["en"]["consent"][c] for lang in ("en", "ar")}
    assert now == PUBLISHED


@pytest.mark.parametrize("version", ["consent-v0", "consent-v2", "", None])
def test_an_unpublished_text_is_refused(version):
    with pytest.raises(channels.ChannelFailure):
        consent_text("whatsapp", version, "en")


# --- whose session ----------------------------------------------------------------------------------------------------
def test_every_step_needs_the_signed_in_person():
    r = Phones()
    o = r.ask()
    for call, *args in ((r.phones.offer, "en"), (r.phones.send_code, o.opt_in_id, A, "en"),
                        (r.phones.confirm, o.opt_in_id, r.code())):
        for nobody in (None, ("t1", "stranger"), ("t9", "u1"), "u1"):
            refused("signed_out", call, nobody, *args)
    for nobody in (None, "u1"):
        refused("signed_out", r.phones.withdraw, nobody, "whatsapp")
    refused("confirm_identity", r.phones.send_code, U1, o.opt_in_id, A, "en")
    assert len(r.wa.sent) == 1


@pytest.mark.parametrize("other", [U2, T2])
def test_a_code_works_only_in_the_session_that_asked_for_it(other):
    r = Phones()
    o = r.ask()
    refused("code_closed", r.phones.confirm, other, o.opt_in_id, r.code())
    refused("code_closed", r.phones.send_code, fresh(other), o.opt_in_id, B, "en")
    assert r.bindings._rows == {} and r.consent.history == []


def test_a_code_is_used_once_ends_with_its_time_and_its_tries():
    r = Phones()
    o = r.link()
    refused("code_closed", r.phones.confirm, U1, o.opt_in_id, r.code())
    o = r.ask()
    r.now[0] += 600
    refused("code_closed", r.phones.confirm, U1, o.opt_in_id, r.code())
    o, bad = r.ask(), wrong(r.code())
    for _ in range(5):
        refused("code_wrong", r.phones.confirm, U1, o.opt_in_id, bad)
    refused("code_closed", r.phones.confirm, U1, o.opt_in_id, r.code())


@pytest.mark.parametrize("code", ["12345", "1234567", "12345a", "¹²³⁴⁵⁶", "१२३४५६", 123456, None, "123456\n"])
def test_something_that_is_no_code_is_no_try(code):
    r = Phones()
    o = r.ask()
    refused("code_wrong", r.phones.confirm, U1, o.opt_in_id, code)
    assert next(iter(r.store.rows.values()))["tries"] == 0


@pytest.mark.parametrize("phone", ["0500000001", "966500000001", "+0500000001", "+96650 000 0001", "+966500000001\n",
                                   "+٠٥٠٠٠٠٠٠٠١", "", None, 966500000001, "+1234567890123456"])
def test_a_number_that_is_not_complete_is_named_and_costs_nothing(phone):
    r = Phones()
    o = r.phones.offer(U1, "en")
    refused("phone_format", r.phones.send_code, fresh(U1), o.opt_in_id, phone, "en")
    r.phones.send_code(fresh(U1), o.opt_in_id, A, "en")


@pytest.mark.parametrize("digits", [ARABIC, PERSIAN])
def test_a_number_and_a_code_may_be_typed_in_arabic_digits(digits):
    r = Phones()
    o = r.ask(U1, A.translate(digits))
    assert r.wa.sent[-1].address == A
    r.phones.confirm(U1, o.opt_in_id, r.code().translate(digits))
    assert r.bindings.get("t1", "u1", "whatsapp").address == A


@pytest.mark.parametrize("why", ["budget", "provider", "audit"])
def test_a_code_that_was_not_sent_counts_for_the_person_and_not_for_the_number(why):
    r = Phones(budget=0 if why == "budget" else 99)
    r.wa.fail_with = NotSent("down") if why == "provider" else None
    sink = r.svc._audit
    r.svc._audit = (lambda e: 1 / 0) if why == "audit" else sink
    for _ in range(5):
        o = r.phones.offer(U1, "en")
        refused("code_not_sent", r.phones.send_code, fresh(U1), o.opt_in_id, A, "en")
        refused("code_closed", r.phones.confirm, U1, o.opt_in_id, "000000")
    assert r.budget.used.get("t1", 0) == 0
    r.budget.limits["t1"], r.wa.fail_with, r.svc._audit = 99, None, sink
    o = r.phones.offer(U1, "en")
    refused("too_many_tries", r.phones.send_code, fresh(U1), o.opt_in_id, A, "en")
    for _ in range(3):
        r.ask(U2, A)
    o = r.phones.offer(U2, "en")
    refused("too_many_codes", r.phones.send_code, fresh(U2), o.opt_in_id, A, "en")
    assert [x for x in r.rows() if x != "confirm_gone"] == ["code_person_limit", "code_number_limit"]


def test_a_code_that_may_have_arrived_counts_for_the_day():
    r = Phones(budget=99)
    r.wa.fail_with = TimeoutError()
    for _ in range(3):
        r.ask()
    o = r.phones.offer(U1, "en")
    refused("too_many_codes", r.phones.send_code, fresh(U1), o.opt_in_id, A, "en")


def test_the_owner_of_a_number_is_not_flooded():
    r = Phones(budget=99)
    for who in (U1, U2, T2):
        r.ask(who, A)
    o = r.phones.offer(("t2", "u3"), "en")
    refused("too_many_codes", r.phones.send_code, fresh(("t2", "u3")), o.opt_in_id, A, "en")
    assert len(r.wa.sent) == 3
    for i in range(4):
        r.ask(U1, f"+96651000000{i}")
    o = r.phones.offer(U1, "en")
    refused("too_many_tries", r.phones.send_code, fresh(U1), o.opt_in_id, B, "en")


# --- a channel that is off, full or broken ----------------------------------------------------------------------------
@pytest.mark.parametrize("off", [{"whatsapp": False}, {"cleared": False}])
def test_a_company_without_the_channel_is_offered_nothing(off):
    r = Phones(**off)
    refused("not_offered", r.phones.offer, U1, "en")
    assert r.store.rows == {}
    r.store.start(channels.Person("t1", "u1", 1), "o-1", "whatsapp", "consent-v1", "en", keep=5)
    refused("code_not_sent", r.phones.send_code, fresh(U1), "o-1", A, "en")
    assert r.wa.sent == []


def test_a_code_obeys_the_budget_and_one_opt_in_sends_one():
    r = Phones(budget=1)
    r.ask()
    o = r.phones.offer(U2, "en")
    refused("code_not_sent", r.phones.send_code, fresh(U2), o.opt_in_id, B, "en")
    assert len(r.wa.sent) == 1
    d = r.svc.send_code(r.people.member(*U1), next(iter(r.store.rows)), A, "111111", "en", 10)
    assert d.reason == "duplicate" and len(r.wa.sent) == 1


def test_a_code_that_may_have_arrived_can_still_be_entered():
    r = Phones()
    send = r.wa.send

    def lost(m):
        send(m)
        raise TimeoutError

    r.wa.send = lost
    o = r.ask()
    r.phones.confirm(U1, o.opt_in_id, r.code())
    assert r.bindings.get("t1", "u1", "whatsapp").address == A


@pytest.mark.parametrize("bad", [dict(tenant_id="t 1"), dict(user_id=None), dict(opt_in_id="o/1"), dict(locale="fr"),
                                 dict(phone="+0")])
def test_the_service_checks_a_code_message_like_any_other(bad):
    r = Phones()
    args = {"tenant_id": "t1", "user_id": "u1", "opt_in_id": "o-1", "phone": A, "code": "123456", "locale": "en",
            "minutes": 10, **bad}
    person = channels.Person(args.pop("tenant_id"), args.pop("user_id"), 1)
    assert r.svc.send_code(person, **args).status == "refused" and r.wa.sent == []


def test_a_store_that_is_down_refuses_every_step_in_plain_words():
    r = Phones()
    o = r.ask()
    r.store.fail = True
    for call, *args in ((r.phones.offer, U1, "en"), (r.phones.send_code, fresh(U1), o.opt_in_id, A, "en"),
                        (r.phones.confirm, U1, o.opt_in_id, r.code()), (r.phones.withdraw, U1, "whatsapp")):
        refused("try_again", call, *args)
    for call, *args in ((r.phones.stop, A), (r.phones.leave, "t1", "u1")):
        with pytest.raises(OSError):  # their callers have to repeat them
            call(*args)


@pytest.mark.parametrize("sink", [lambda e: False, lambda e: 1 / 0])
def test_no_link_without_its_audit_row(sink, caplog):
    r = Phones()
    o, r.audit = r.ask(), sink
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        refused("try_again", r.phones.confirm, U1, o.opt_in_id, r.code())
    assert r.bindings._rows == {} and r.consent.latest("t1", "u1", "whatsapp", "notifications").revoked_at
    assert "outcome=linked" in caplog.text and "tenant_id=t1" in caplog.text and A not in caplog.text


def test_a_link_that_can_be_neither_recorded_nor_undone_is_named_in_the_log(caplog):
    r = Phones()
    o, r.audit = r.ask(), lambda e: False
    r.store.close = lambda *a: 1 / 0
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        refused("try_again", r.phones.confirm, U1, o.opt_in_id, r.code())
    consent = r.consent.latest("t1", "u1", "whatsapp", "notifications")
    assert consent.revoked_at is None and "may exist without an audit row" in caplog.text
    assert f"tenant_id=t1 user_id=u1 consent_id={consent.consent_id}" in caplog.text and A not in caplog.text


def test_a_confirm_whose_answer_is_lost_leaves_a_row_and_a_log(caplog):
    r = Phones()
    o, real = r.ask(), r.store.confirm
    r.store.confirm = lambda *a, **kw: (real(*a, **kw), 1 / 0)
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"):
        refused("try_again", r.phones.confirm, U1, o.opt_in_id, r.code())
    consent = r.consent.latest("t1", "u1", "whatsapp", "notifications")
    assert r.rows() == ["confirm_unknown"] and r.audit_log[-1]["consent_id"] == consent.consent_id in caplog.text
    assert "may exist without an audit row" in caplog.text


# --- the way out ------------------------------------------------------------------------------------------------------
def test_a_withdrawal_holds_at_once_also_when_the_audit_is_down():
    r = Phones()
    r.link()
    r.audit = lambda e: 1 / 0
    r.phones.withdraw(U1, "whatsapp")
    assert r.send().reason == "consent_revoked" and r.bindings._rows == {}
    refused("try_again", r.phones.withdraw, U1, "fax")


def test_a_stop_ends_the_link_and_every_open_code_of_that_number():
    r = Phones()
    r.link()
    o = r.ask(T2, A)
    r.phones.stop(A)
    assert r.send().reason == "consent_revoked" and r.rows() == ["linked", "stopped"]
    assert (r.audit_log[-3]["tenant_id"], r.audit_log[-3]["user_id"]) == U1
    refused("code_closed", r.phones.confirm, T2, o.opt_in_id, r.code())
    with pytest.raises(ValueError):
        r.phones.stop("STOP")
    r.now[0] += 60
    r.phones.start_again(A, r.now[0])  # START from the phone, and then a new agreement by the person themselves
    r.link()
    assert r.send(event_id="evt-9").status == "sent"


def test_every_stop_leaves_a_row_that_names_whose_link_it_ended():
    r = Phones()
    r.phones.stop(A)
    r.now[0] += 60
    r.phones.start_again(A, r.now[0])
    r.link()
    real = r.store.stop
    r.store.stop = lambda *a: (real(*a), 1 / 0)
    with pytest.raises(ZeroDivisionError):  # the first answer is lost, and the provider sends the STOP again
        r.phones.stop(A)
    r.store.stop = real
    r.phones.stop(A)
    r.phones.stop(A)
    assert [(e["outcome"], e["tenant_id"], e["user_id"]) for e in r.audit_log if e["event"] == "channel.opt_in"] == [
        ("stopped_without_link", None, None), ("started", None, None), ("linked", *U1), ("stopped", *U1),
        ("stopped", *U1)]
    assert A not in repr(r.audit_log)


@pytest.mark.parametrize("sink", [lambda e: False, lambda e: 1 / 0])
def test_a_stop_while_the_audit_is_down_ends_the_link_and_its_row_comes_with_the_repeat(sink, caplog):
    r = Phones()
    r.link()
    r.audit = sink
    for number in (A, B):
        with caplog.at_level(logging.CRITICAL, logger="seshna.channels"), pytest.raises(channels.ChannelFailure) as e:
            r.phones.stop(number)  # the webhook answers with an error, so the provider sends the STOP again
        assert e.value.code == "audit_unavailable"
    assert r.bindings._rows == {} and r.send().reason == "consent_revoked" and r.rows() == ["linked"]
    assert "outcome=stopped " in caplog.text and A not in caplog.text
    r.audit = lambda e: r.audit_log.append(e)
    r.phones.stop(A)
    r.phones.stop(B)
    assert [(e["outcome"], e["tenant_id"], e["user_id"]) for e in r.audit_log if e["event"] == "channel.opt_in"][1:] == [
        ("stopped", *U1), ("stopped_without_link", None, None)]


def test_the_messaging_connector_knows_the_words_of_the_consent_text():
    sys.path.insert(0, str(ROOT / "connectors" / "messaging"))
    try:
        from messaging_connector.sanitise import sanitise
    finally:
        sys.path.pop(0)
    for word in ("STOP", "stop.", "ايقاف", "إيقاف"):
        assert "opt_out_keyword" in sanitise(word, 4096)[1], word


@pytest.mark.parametrize("step", ["claim", "reserve", "attempt"])
@pytest.mark.parametrize("end", ["withdraw", "stop", "leave", "member", "role"])
def test_an_end_that_comes_while_a_reminder_is_on_its_way_out_wins(step, end):
    """The reminder has passed every check when the person ends it, a moment before the send."""
    r = Phones()
    r.link()
    sent, spent = len(r.wa.sent), dict(r.budget.used)

    def end_now():
        {"withdraw": lambda: r.phones.withdraw(U1, "whatsapp"), "stop": lambda: r.phones.stop(A),
         "leave": lambda: r.phones.leave("t1", "u1"), "member": lambda: r.people.versions.pop(U1),
         "role": lambda: r.people.roles[U1].clear()}[end]()

    if step == "attempt":
        r.svc._audit = lambda e: (r.audit_log.append(e), e["outcome"] == "attempt" and end_now())[0]
    else:
        port, name = (r.claims, "claim") if step == "claim" else (r.budget, "reserve")
        real = getattr(port, name)
        setattr(port, name, lambda *a: (end_now(), real(*a))[1])
    d = r.send(event_id="evt-7")
    assert d.reason == ("no_binding" if end in ("member", "role") else "consent_revoked") and len(r.wa.sent) == sent
    assert r.budget.used == spent and not r.claims.is_claimed("t1", "evt-7", "u1", "whatsapp")
    assert [e["outcome"] for e in r.audit_log if e.get("event_id") == "evt-7" and e["channel"] == "whatsapp"] == [
        "attempt", d.reason]


@pytest.mark.parametrize("step", ["claim", "reserve", "attempt"])
@pytest.mark.parametrize("end", ["withdraw", "stop", "leave", "member", "role", "version", "store"])
def test_an_end_that_comes_while_a_code_is_on_its_way_out_wins(step, end):
    r = Phones()
    o = r.phones.offer(U1, "en")

    def end_now():
        {"withdraw": lambda: r.phones.withdraw(U1, "whatsapp"), "stop": lambda: r.phones.stop(A),
         "leave": lambda: r.phones.leave("t1", "u1"), "member": lambda: r.people.versions.pop(U1),
         "role": lambda: r.people.roles[U1].clear(), "version": lambda: r.people.versions.update({U1: 2}),
         "store": lambda: setattr(r.store, "is_open", lambda *a: 1 / 0)}[end]()

    if step == "attempt":
        r.svc._audit = lambda e: (r.audit_log.append(e), e["outcome"] == "attempt" and end_now())[0]
    else:
        port, name = (r.claims, "claim") if step == "claim" else (r.budget, "reserve")
        real = getattr(port, name)
        setattr(port, name, lambda *a: (end_now(), real(*a))[1])
    refused("code_not_sent", r.phones.send_code, fresh(U1), o.opt_in_id, A, "en")
    assert r.wa.sent == [] and r.budget.used.get("t1", 0) == 0 and not r.claims.claimed
    assert [e["outcome"] for e in r.audit_log if e.get("template_id") == "phone_code"] == [
        "attempt", "store_unavailable" if end == "store" else "no_binding"]


def test_a_reminder_never_goes_to_a_number_that_was_replaced_a_moment_ago():
    r = Phones()
    r.link()
    real = r.claims.claim
    r.claims.claim = lambda *a: (r.bindings.bind("t1", "u1", "whatsapp", B, r.now[0]), real(*a))[1]
    assert r.send().reason == "no_binding" and all(m.template_id == "phone_code" for m in r.wa.sent)


# --- an identity service that does not answer -------------------------------------------------------------------------
@pytest.mark.parametrize("look", [1, 2])
def test_a_question_about_the_person_that_hangs_sends_nothing(monkeypatch, look):
    r = Phones()
    r.link()
    gate, asked, real = threading.Event(), [], r.people.member
    sent, spent = len(r.wa.sent), dict(r.budget.used)

    def member(*a):
        asked.append(a)
        return real(*a) if len(asked) != look else gate.wait(20)

    r.people.member = member
    if look == 1:
        monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 0.05)
    else:  # the first answer may take its time on a slow machine
        r.svc._audit = lambda e: (r.audit_log.append(e), monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 0.05))[0]
        r.svc.notify = lambda n: (r.svc._one(n, "whatsapp", r.svc._prepare),)
    assert r.send(event_id="evt-7").reason == "store_unavailable" and len(r.wa.sent) == sent and len(asked) == look
    assert r.budget.used == spent and not r.claims.is_claimed("t1", "evt-7", "u1", "whatsapp")
    gate.set()
    r.people.member, r.svc._audit = real, lambda e: r.audit_log.append(e)
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 120)
    assert r.send(event_id="evt-7").status == "sent"


def test_a_sign_in_that_is_not_answered_refuses_every_step(monkeypatch):
    r = Phones()
    o, code, gate = r.ask(), r.code(), threading.Event()
    r.people.signed_in = lambda *a, **kw: gate.wait(20)
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 0.02)
    inbox = channels.Inbox(r.people, r.inbox_store, r.svc)
    for call, *args in ((r.phones.offer, U1, "en"), (r.phones.send_code, fresh(U1), o.opt_in_id, A, "en"),
                        (r.phones.confirm, U1, o.opt_in_id, code), (inbox.items, U1), (inbox.open, U1, "x" * 32)):
        refused("try_again", call, *args)
    r.phones.withdraw(U1, "whatsapp")  # it only takes rights away, so it waits for nobody
    assert r.rows() == ["withdrawn"]
    gate.set()
    assert len(r.wa.sent) == 1 and r.bindings._rows == {}


def test_a_holder_is_not_taken_for_gone_when_nobody_answers(monkeypatch):
    r = Phones()
    r.link()
    o, code, gate = r.ask(T2, A), r.code(), threading.Event()
    r.people.has_left = lambda *a: gate.wait(20)
    real = r.store.confirm
    r.store.confirm = lambda *a, **kw: (real(*a, **kw), monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 0.02))[0]
    refused("try_again", r.phones.confirm, T2, o.opt_in_id, code)
    gate.set()
    assert r.bindings.get("t1", "u1", "whatsapp").address == A


def test_questions_that_never_return_use_up_the_places_of_their_own_company_first(monkeypatch):
    monkeypatch.setattr("channels.people.MAX_TENANT_QUESTIONS", 2)
    monkeypatch.setattr("channels.people.MAX_QUESTIONS", 5)
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 0.02)
    gate, asked = threading.Event(), []

    class Stuck:
        def member(self, *a):
            asked.append(a[0])
            return gate.wait(20)

        has_left = member

        def signed_in(self, claims, *, fresh):
            return self.member(*claims)

        def whose(self, claims):
            return claims

    people = BoundedPeople(Stuck())
    for tenant in ("t1", "t2", "t3"):
        for ask in (lambda: people.member(tenant, "u1"), lambda: people.signed_in((tenant, "u1")),
                    lambda: people.has_left(tenant, "u1")) * 2:
            with pytest.raises(TimeoutError):
                ask()
    assert wait_until(lambda: len(asked) == 5) and sorted(asked) == ["t1", "t1", "t2", "t2", "t3"]
    gate.set()
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 120)
    assert wait_until(lambda: not people._open) and people.member("t1", "u1") is True


@pytest.mark.parametrize("kind", ["member", "has_left", "signed_in"])
def test_each_kind_of_question_counts_for_the_company_it_is_about(monkeypatch, kind):
    monkeypatch.setattr("channels.people.MAX_TENANT_QUESTIONS", 1)
    fake, gate = Rig(tenants=("t1", "t2")).people, threading.Event()
    real = fake.has_left
    fake.has_left = lambda tenant, user: gate.wait(20) if user == "stuck" else real(tenant, user)
    people = BoundedPeople(fake)

    def ask(who):
        return getattr(people, kind)(*((who,) if kind == "signed_in" else who))

    with monkeypatch.context() as m, pytest.raises(TimeoutError):
        m.setattr("channels.people.PEOPLE_SECONDS", 0.02)
        people.has_left("t1", "stuck")
    with pytest.raises(TimeoutError), monkeypatch.context() as m:
        m.setattr(people._change, "wait", lambda *a: pytest.fail("it waits behind a question that is overdue"))
        ask(U1)
    assert people.whose(U1) == U1  # no question, so no place
    assert ask(T2) is not None
    gate.set()


def test_more_questions_than_places_wait_for_one_while_none_is_overdue(monkeypatch):
    """Twelve questions, two places. Each answer is let go by hand, once the two places are seen to be taken again."""
    monkeypatch.setattr("channels.people.MAX_TENANT_QUESTIONS", 2)
    monkeypatch.setattr("channels.people.PEOPLE_SECONDS", 120)  # a slow machine is no overdue question
    go, at_once, most, answered = threading.Semaphore(0), [], [], []

    class Slow:
        def member(self, *a):
            at_once.append(a)
            most.append(len(at_once))
            go.acquire(timeout=120)
            at_once.pop()
            answered.append(a)
            return "here"

    people = BoundedPeople(Slow())
    waiting = []
    real = people._change.wait
    people._change.wait = lambda seconds: waiting.append(seconds) or real(seconds)
    with ThreadPoolExecutor(12) as pool:
        got = [pool.submit(people.member, "t1", f"u{i}") for i in range(12)]
        try:
            assert wait_until(lambda: len(at_once) + len(waiting) == 12) and (len(at_once), len(waiting)) == (2, 10)
            for done in range(1, 13):
                go.release()
                assert wait_until(lambda: len(answered) == done and len(at_once) == min(2, 12 - done))
        finally:
            go.release(12)
        assert [g.result() for g in got] == ["here"] * 12
    assert max(most) == 2 and not people._open


def test_a_place_is_free_again_after_an_answer_and_when_no_thread_can_start(monkeypatch):
    people = BoundedPeople(Rig().people)
    with monkeypatch.context() as m:
        m.setattr("channels.people.Thread", lambda **kw: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            people.member("t1", "u1")
    assert not people._open and people.member("t1", "u1").user_id == "u1"
    assert not people._open


# --- a role that is gone ----------------------------------------------------------------------------------------------
def test_a_person_who_loses_a_role_loses_the_link_and_does_not_get_it_back_with_the_role():
    r = Phones()
    r.people.roles[U1] = {"approver", "sales"}
    r.link()
    r.people.roles[U1].add("stock")  # one more changes nothing
    assert r.send(event_id="e-1").status == "sent"
    r.people.roles[U1].remove("approver")
    assert r.send(event_id="e-2").reason == "no_binding" and r.bindings._rows == {}
    (row,) = [e for e in r.audit_log if e.get("event_id") == "e-2" and e["channel"] == "whatsapp"]
    assert row["detail"] == "role_removed"
    r.people.roles[U1].add("approver")
    assert r.send(event_id="e-3").reason == "consent_revoked"
    r.link()
    assert r.send(event_id="e-4").status == "sent"


def test_a_lost_role_sends_nothing_also_when_the_link_cannot_be_ended():
    r = Phones()
    r.link()
    r.people.roles[U1] = {"stock"}
    r.store.fail = True
    assert r.send().reason == "store_unavailable" and all(m.template_id == "phone_code" for m in r.wa.sent)


def test_a_person_without_a_role_is_offered_nothing_and_can_still_withdraw():
    r = Phones()
    o = r.ask()
    r.people.roles[U1].clear()
    for call, *args in ((r.phones.offer, U1, "en"), (r.phones.send_code, fresh(U1), o.opt_in_id, A, "en"),
                        (r.phones.confirm, U1, o.opt_in_id, r.code())):
        refused("no_role", call, *args)
    r.phones.withdraw(U1, "whatsapp")
    assert r.bindings._rows == {} and r.rows() == ["withdrawn"]


# --- a leaver, with the real identity service --------------------------------------------------------------------------
@pytest.fixture
def world():
    here = ROOT / "services" / "control-plane"
    sys.path.insert(0, str(here))
    try:
        from identity import (AuditLog, IdentityService, InMemoryRepository, Membership, MembershipStatus, Person, Realm,
                              RealmConfig, RoleInfo, StaffIdentity, TenantState, TestOnlyHmacSha256Signer)
        from identity import bindings
        from identity.mfa import InMemoryFactorRepository, MfaService, stepup
        from identity.policy import COMPANY_SCOPE, resolve_roles
        from identity.tokens import check_live
    finally:
        sys.path.remove(str(here))

    class Roles:
        names = ("sales",)

        def roles_for(self, tenant_id, person_id):
            names = ("owner",) if person_id == "boss" else self.names
            return tuple(RoleInfo(name, functions=frozenset({name}), scope_type=COMPANY_SCOPE) for name in names)

        def permissions_for(self, tenant_id, person_id):
            return frozenset()

    r, repo = Phones(), InMemoryRepository()
    r.now[0] = 1_900_000_000
    cfg = [RealmConfig(realm, f"https://{realm.value}.example.test", realm.value, TestOnlyHmacSha256Signer(k * 32, "k"))
           for realm, k in ((Realm.CUSTOMER, b"c"), (Realm.STAFF, b"s"))]
    idn = IdentityService(repo=repo, customer=cfg[0], staff=cfg[1], roles=Roles(), audit=AuditLog(),
                          clock=lambda: int(r.now[0]),
                          staff_roles=SimpleNamespace(staff_roles_for=lambda _: frozenset({"platform_admin"})))
    factors = InMemoryFactorRepository()
    mfa = MfaService(idn=idn, factors=factors, box=XorBox(), passwords=None, notices=lambda n: None,
                     sources=SimpleNamespace(allow=lambda *a: True))
    idn.step_up_redeemer = mfa.redeem_step_up
    for t in ("t1", "t2"):
        repo.put_tenant(TenantState(t))
    repo.put_person(Person("u1", "One", mfa_enrolled=True))
    repo.put_membership(Membership("u1", "t1"))
    repo.put_person(Person("boss", "Owner", mfa_enrolled=True))
    repo.put_membership(Membership("boss", "t1"))
    for sid in ("s1", "s2"):
        repo.put_staff(StaffIdentity(sid, "Staff", mfa_enrolled=True))
    people = IdentityPeople(idn, check_live, resolve_roles)
    r.people = r.svc._people = r.phones._people = BoundedPeople(people)

    def sign_in(tenant="t1", mfa=True, ago=0, who="u1"):
        token = idn.issue_customer_token(who, tenant, mfa_satisfied=mfa, auth_time=int(r.now[0]) - ago).access_token
        return idn.verify_customer_token(token, tenant)

    def staff(sid="s1"):
        return idn.verify_staff_human_token(
            idn.issue_staff_token(sid, mfa_satisfied=True, auth_time=int(r.now[0])).access_token)

    def ticket(claims, action, target, digest):
        """As `MfaService.step_up_for` stores it after a code; the service redeems it for real."""
        t = secrets.token_hex(32)
        factors.put_step_up(stepup.ticket_hash(t), stepup.StepUpGrant(
            claims.realm.value, claims.subject, claims.tenant, claims.session_id, action, target, digest,
            int(r.now[0]) + 60))
        return t

    def by_owner(act):
        """`remove_membership`, `suspend_membership` or `revoke_sessions` of u1 in t1, by the owner of the company."""
        action, reason = {"remove_membership": (bindings.MEMBER_REMOVE, ()),
                          "suspend_membership": (bindings.MEMBER_SUSPEND, ()),
                          "revoke_sessions": (bindings.SESSION_REVOKE, ("admin",))}[act]
        c = sign_in(who="boss")
        getattr(idn, act)(c, "u1", "t1", *reason, ticket(c, action, "u1", bindings.member_act_digest(
            action, "t1", "u1", *reason)))

    def by_two_staff(suspend):
        """Suspend t1, or lift that: one admin asks, another one approves."""
        c, why = staff("s1"), ("Unpaid for 90 days",) if suspend else ()
        ask = idn.request_tenant_suspension if suspend else idn.request_tenant_lift
        cid = ask(c, "t1", *why, ticket(c, bindings.TENANT_REQUEST, "t1", bindings.tenant_request_digest(
            "t1", suspend, *why)))
        c = staff("s2")
        idn.approve_tenant_change(c, cid, ticket(c, bindings.TENANT_APPROVE, cid, bindings.tenant_change_digest(
            repo.get_tenant_change(cid))))

    def join():
        repo.put_membership(Membership("u1", "t1", session_version=idn.next_session_version("u1", "t1")))

    r.roles, r.staff, r.by_owner, r.by_two_staff = idn.roles, staff, by_owner, by_two_staff
    r.idn, r.repo, r.sign_in, r.join, r.Status, r.Membership = idn, repo, sign_in, join, MembershipStatus, Membership
    return r


def link(r, claims, phone=A):
    o = r.phones.offer(claims, "ar")
    r.phones.send_code(claims, o.opt_in_id, phone, "ar")
    r.phones.confirm(claims, o.opt_in_id, r.code())


def test_a_leaver_loses_the_link_at_once_and_does_not_get_it_back_by_joining_again(world):
    r, claims = world, world.sign_in()
    link(r, claims)
    assert r.send(event_id="e-1").status == "sent"
    r.by_owner("remove_membership")
    assert r.send(event_id="e-2").reason == "no_binding"
    refused("signed_out", r.phones.offer, claims, "en")
    r.join()
    assert r.send(event_id="e-3").reason == "no_binding"
    refused("signed_out", r.phones.offer, claims, "en")  # the old session stays dead
    link(r, r.sign_in())
    assert r.send(event_id="e-4").status == "sent"


ENDS = {
    "suspend_membership": lambda r: r.by_owner("suspend_membership"),
    "revoke_sessions": lambda r: r.by_owner("revoke_sessions"),
    "suspend_tenant": lambda r: r.by_two_staff(True),
    "suspend_tenant and lift": lambda r: (r.by_two_staff(True), r.by_two_staff(False)),
    "end_own_sessions": lambda r: r.idn.end_own_sessions(r.sign_in()),
    "disable": lambda r: r.repo._store_person(dataclasses.replace(r.repo.get_person("u1"), active=False)),
}


@pytest.mark.parametrize("end", ENDS)
def test_whatever_ends_every_session_of_a_person_ends_their_link(world, end):
    r = world
    link(r, r.sign_in())
    assert r.send(event_id="e-1").status == "sent"
    ENDS[end](r)
    assert r.send(event_id="e-2").reason == "no_binding"


def test_a_removal_that_identity_refuses_leaves_the_link(world):
    r = world
    link(r, r.sign_in())
    # no right; leaving and removing without a ticket
    for caller, code in ((r.staff(), "IDN-006"), (r.sign_in(), "IDN-065"), (r.sign_in(who="boss"), "IDN-065")):
        with pytest.raises(Exception) as e:
            r.idn.remove_membership(caller, "u1", "t1")
        assert e.value.code == code
    assert r.send().status == "sent"


@pytest.mark.parametrize("odd", [None, {"sales": 1}, "sales", [SimpleNamespace(name="sales")], iter(())])
def test_a_directory_whose_answer_is_no_list_of_roles_sends_nothing(world, odd):
    r = world
    link(r, r.sign_in())
    r.roles.roles_for = lambda *a: odd
    assert r.send().reason == "store_unavailable" and r.bindings.get("t1", "u1", "whatsapp")


def test_a_withdrawal_needs_a_verified_session_and_asks_the_directory_nothing(world):
    r, claims = world, world.sign_in()
    link(r, claims)
    staff = r.staff()
    r.idn.end_own_sessions(claims)
    for question in ("get_membership", "get_person", "get_tenant"):
        setattr(r.repo, question, lambda *a: 1 / 0)
    r.idn.roles = None
    made_up = SimpleNamespace(**{name: getattr(claims, name) for name in claims.__dataclass_fields__})
    for nobody in (None, U1, made_up, staff):
        refused("signed_out", r.phones.withdraw, nobody, "whatsapp")
    assert r.bindings.get("t1", "u1", "whatsapp").address == A
    r.phones.withdraw(claims, "whatsapp")
    assert r.bindings.get("t1", "u1", "whatsapp") is None and r.rows() == ["linked", "withdrawn"]
    r.now[0] += 3600
    refused("signed_out", r.phones.withdraw, claims, "whatsapp")  # past its time


def test_the_number_of_a_leaver_goes_to_the_person_who_has_the_phone_now(world):
    r = world
    r.repo.put_membership(r.Membership("u1", "t2"))
    link(r, r.sign_in())
    o, there = r.phones.offer(r.sign_in("t2"), "en"), r.sign_in("t2")
    r.phones.send_code(there, o.opt_in_id, A, "en")
    refused("phone_taken", r.phones.confirm, there, o.opt_in_id, r.code())  # still a member of the first company
    assert r.bindings.get("t1", "u1", "whatsapp").address == A
    r.by_owner("remove_membership")
    r.phones.confirm(there, o.opt_in_id, r.code())
    assert r.bindings.get("t2", "u1", "whatsapp").address == A and r.bindings.get("t1", "u1", "whatsapp") is None
    assert r.rows() == ["linked", "confirm_taken", "membership_ended", "linked"]


@pytest.mark.parametrize("still", ["end_own_sessions", "suspend_membership"])
def test_a_holder_who_is_still_a_member_keeps_the_number_until_they_unlink_it(world, still):
    r = world
    r.repo.put_membership(r.Membership("u1", "t2"))
    link(r, r.sign_in())
    ENDS[still](r)
    o, claims = r.phones.offer(r.sign_in("t2"), "en"), r.sign_in("t2")
    r.phones.send_code(claims, o.opt_in_id, A, "en")
    refused("phone_taken", r.phones.confirm, claims, o.opt_in_id, r.code())
    assert r.rows() == ["linked", "confirm_taken"] and r.bindings.get("t1", "u1", "whatsapp").address == A
    r.repo.bump_membership_session("u1", "t1", status=r.Status.ACTIVE)
    r.phones.withdraw(r.sign_in("t1"), "whatsapp")
    r.phones.confirm(claims, o.opt_in_id, r.code())
    assert r.rows()[2:] == ["withdrawn", "linked"]


def test_the_right_code_on_the_last_try_still_counts_when_the_holder_has_left(world):
    r = world
    r.repo.put_membership(r.Membership("u1", "t2"))
    link(r, r.sign_in())
    r.by_owner("remove_membership")
    there = r.sign_in("t2")
    o = r.phones.offer(there, "en")
    r.phones.send_code(there, o.opt_in_id, A, "en")
    for _ in range(4):
        refused("code_wrong", r.phones.confirm, there, o.opt_in_id, wrong(r.code()))
    r.phones.confirm(there, o.opt_in_id, r.code())
    assert r.bindings.get("t2", "u1", "whatsapp").address == A


def test_the_roles_are_asked_of_the_identity_service_at_every_message(world):
    r = world
    link(r, r.sign_in())
    assert r.send(event_id="e-1").status == "sent"
    for broken in ((None,), 5):
        r.roles.names = broken
        assert r.send(event_id="e-2").reason == "store_unavailable"
    r.roles.names = ("stock",)
    assert r.send(event_id="e-2").reason == "no_binding"
    r.roles.names = ()
    refused("no_role", r.phones.offer, r.sign_in(), "en")


def test_a_number_needs_a_recent_second_factor(world):
    r = world
    for claims in (r.sign_in(ago=3600), r.sign_in(mfa=False)):
        o = r.phones.offer(claims, "en")
        refused("confirm_identity", r.phones.send_code, claims, o.opt_in_id, A, "en")
    assert r.wa.sent == []


def test_an_identity_service_that_is_down_sends_nothing(world):
    r = world
    link(r, r.sign_in())
    r.repo.get_membership = lambda *a: 1 / 0
    assert r.send().reason == "store_unavailable"
    with pytest.raises(ZeroDivisionError):
        r.people.member("t1", "u1")
    with pytest.raises(ZeroDivisionError):
        r.people.has_left("t1", "u1")


def test_leaving_wipes_the_number_and_the_inbox():
    r = Phones()
    r.link()
    r.inbox_store.put("t1", "u1", "e1", "report_ready", 1, "h", 60)
    r.phones.leave("t1", "u1")
    assert r.bindings._rows == {} and r.inbox_store.rows == {} and r.rows() == ["linked", "membership_ended"]


# --- the vault --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", [b"short", "k" * 32, None])
def test_a_weak_lookup_key_is_refused(key):
    with pytest.raises(ValueError):
        AddressVault(XorBox(), key)


def test_hashes_differ_by_key_channel_and_use_and_are_never_the_plain_one():
    v, other = AddressVault(XorBox(), KEY), AddressVault(XorBox(), b"x" * 32)
    seen = [v.lookup("whatsapp", A), other.lookup("whatsapp", A), v.lookup("push", A), v.code("whatsapp", A),
            v.code("o-1", "123456"), v.code("o-2", "123456"), hashlib.sha256(A.encode()).hexdigest()]
    assert len(set(seen)) == len(seen) and v.lookup("whatsapp", A) == seen[0]


def test_limits_of_a_guesser():
    assert phone_mod.CODES_PER_PERSON * phone_mod.CODE_TRIES <= 25 and phone_mod.CODE_MINUTES <= 10
