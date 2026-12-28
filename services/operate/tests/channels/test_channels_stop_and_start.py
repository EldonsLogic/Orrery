"""After a STOP nothing goes to that number, no code either, until a START comes from the phone (OPR-015, ADR-0151)."""
import json
import logging

import pytest
from test_channels_phone import A, B, ROOT, T2, U1, U2, Phones, fresh, refused
from test_channels_store_contract import DAY, OTHER, P1, P2, pg, w  # noqa: F401  (pg and w are fixtures)

import channels
from channels.phone import sender_number


# --- the stores -------------------------------------------------------------------------------------------------------
def test_a_number_that_answered_stop_gets_no_code_from_anybody_until_its_start(w):  # noqa: F811
    w.link(P1, A)
    w.s.opt_ins.stop("whatsapp", A)
    for person in (P1, P2, OTHER):
        w.clock[0] += 1
        oid, answer = w.coded(person, A)
        assert answer == "stopped" and w.confirm(oid, person) == "gone" and w.binding(person) is None
        assert w.s.opt_ins.is_open(person, oid) is False
        assert w.coded(person, A, oid=oid)[1] == "stopped"  # the same call again, after its first answer was lost
    assert w.coded(P1, B)[1] == "ok"
    w.clock[0] += 40 * DAY
    w.s.opt_ins.sweep(opt_in_age=2 * DAY, link_kept=7 * DAY, link_age=30 * DAY)
    assert w.coded(P2, A)[1] == "stopped"  # it does not run out
    w.started(A)
    w.link(P2, A)
    assert w.binding(P2).address == A


def test_a_stop_from_a_number_that_nobody_linked_counts_too(w):  # noqa: F811
    assert w.s.opt_ins.stop("whatsapp", A) == [] and w.coded(P1, A)[1] == "stopped"
    assert w.coded(P1, A, oid="push-1", channel="push")[1] == "ok"  # another channel


def test_a_try_for_a_number_that_answered_stop_counts_for_the_person(w):  # noqa: F811
    w.s.opt_ins.stop("whatsapp", A)
    assert [w.coded(P1, A, oid=f"o-{i}", per_person=3)[1] for i in range(4)] == ["stopped"] * 3 + ["person_limit"]


def test_a_start_lifts_only_a_stop_that_was_there_before_it(w):  # noqa: F811
    first = w.clock[0]
    w.s.opt_ins.stop("whatsapp", A)
    for sent in (first - 1, first):
        w.s.opt_ins.start_again("whatsapp", A, sent)
    w.clock[0] += 60
    w.s.opt_ins.start_again("whatsapp", B, w.clock[0])
    assert w.coded(P1, A)[1] == "stopped"
    w.s.opt_ins.start_again("whatsapp", A, first + 30)
    w.clock[0] += 1
    assert w.coded(P1, A)[1] == "ok"
    w.s.opt_ins.stop("whatsapp", A)
    w.s.opt_ins.start_again("whatsapp", A, first + 30)  # the START is delivered a second time
    w.clock[0] += 1
    assert w.coded(P1, A)[1] == "stopped"
    w.s.opt_ins.start_again("whatsapp", A, w.clock[0])
    w.s.opt_ins.start_again("whatsapp", A, w.clock[0])
    w.clock[0] += 1
    assert w.coded(P1, A)[1] == "ok"


def test_the_last_stop_counts_when_a_start_from_before_it_comes_late(w):  # noqa: F811
    first = w.clock[0]
    w.s.opt_ins.stop("whatsapp", A)
    w.clock[0] += 60
    w.s.opt_ins.stop("whatsapp", A)
    w.s.opt_ins.start_again("whatsapp", A, first + 30)
    assert w.coded(P1, A)[1] == "stopped"


# --- the phone opt-in -------------------------------------------------------------------------------------------------
def test_no_code_goes_to_a_number_that_answered_stop_and_nobody_learns_why():
    r = Phones()
    r.link()
    r.phones.stop(A)
    sent = len(r.wa.sent)
    for who in (U1, U2, T2):
        o = r.phones.offer(who, "en")
        refused("code_not_sent", r.phones.send_code, fresh(who), o.opt_in_id, A, "en")  # as when the provider is down
    assert len(r.wa.sent) == sent and r.rows()[2:] == ["code_stopped"] * 3 and A not in repr(r.audit_log)
    r.now[0] += 60
    r.phones.start_again(A, r.now[0])
    assert r.rows()[-1] == "started" and A not in repr(r.audit_log) and r.bindings._rows == {}  # it links nobody
    r.link(T2)
    assert r.bindings.get(*T2, "whatsapp").address == A


def test_a_withdrawal_in_the_product_is_no_stop():
    r = Phones()
    r.link()
    r.phones.withdraw(U1, "whatsapp")
    r.link()
    assert r.send(event_id="evt-9").status == "sent"


@pytest.mark.parametrize("sink", [lambda e: False, lambda e: 1 / 0])
def test_a_start_without_its_audit_row_lifts_nothing(sink, caplog):
    r = Phones()
    r.phones.stop(A)
    r.now[0] += 60
    r.audit = sink
    with caplog.at_level(logging.CRITICAL, logger="seshna.channels"), pytest.raises(channels.ChannelFailure):
        r.phones.start_again(A, r.now[0])
    assert r.store.opted_out and A not in caplog.text
    r.audit = lambda e: True
    r.phones.start_again(A, r.now[0])
    assert not r.store.opted_out


def test_a_start_that_cannot_be_stored_or_has_no_time_is_not_taken_for_done():
    r = Phones()
    r.phones.stop(A)
    r.now[0] += 60
    for phone, at in (("START", r.now[0]), (None, r.now[0]), (A, None), (A, float("nan")), (A, float("inf")),
                      (A, str(r.now[0])), (A, True)):
        with pytest.raises(ValueError):
            r.phones.start_again(phone, at)
    r.store.fail = True
    with pytest.raises(OSError):  # the webhook answers with an error, so the provider sends it again
        r.phones.start_again(A, r.now[0])
    r.store.fail = False
    assert r.store.opted_out


def test_a_start_from_the_future_lifts_no_stop_that_is_still_to_come():
    r = Phones()
    r.phones.start_again(A, r.now[0] + 10 * DAY)
    r.phones.stop(A)
    r.phones.start_again(A, r.now[0] + 10 * DAY)  # its time is not later than now, and so not later than the STOP
    assert r.store.opted_out


# --- how a provider writes a number -----------------------------------------------------------------------------------
@pytest.mark.parametrize("reported", [
    "966500000001", "+966500000001", "00966500000001", "+966 50 000 0001", "966-50-000-0001", "+966 (50) 000.0001",
    "\u200e+966500000001\u200e", "\u2068+966500000001\u2069", "\u00a0966500000001 ", "\u202a+966\u00a050\u20110000001\u202c",
    "٩٦٦٥٠٠٠٠٠٠٠١", "+۹۶۶۵۰۰۰۰۰۰۰۱"])
def test_a_stop_ends_the_link_however_the_provider_writes_the_number(reported):
    r = Phones()
    r.link()
    r.phones.stop(reported)
    assert r.send().reason == "consent_revoked" and r.rows() == ["linked", "stopped"]
    r.now[0] += 60
    r.phones.start_again(reported, r.now[0])
    assert not r.store.opted_out


@pytest.mark.parametrize("bad", [None, 966500000001, b"966500000001", "", "+", "STOP", "0500000001", "+0500000001",
                                 "00", "+9665000000011111", "96650000000a", "++966500000001", "+966500000001;1", "9" * 65,
                                 "+" * 30 + "966500000001", "96650\n\n0000001x"])
def test_what_is_no_number_raises_so_that_somebody_looks(bad):
    r = Phones()
    r.link()
    for call, *more in ((r.phones.stop,), (r.phones.start_again, r.now[0])):
        with pytest.raises(ValueError):
            call(bad, *more)
    assert sender_number(bad) is None and r.rows() == ["linked"]


@pytest.mark.parametrize("typed", ["+9660500000001", "+9710501234567", "+2001001234567", "+٩٦٦٠٥٠٠٠٠٠٠٠١"])
def test_a_number_typed_with_the_zero_from_home_is_refused_because_its_stop_would_not_match(typed):
    r = Phones()
    o = r.phones.offer(U1, "en")
    refused("phone_format", r.phones.send_code, fresh(U1), o.opt_in_id, typed, "en")
    assert r.wa.sent == []


def test_a_country_that_keeps_the_zero_is_not_refused():
    r = Phones()
    r.link(U1, "+390612345678")
    assert r.bindings.get(*U1, "whatsapp").address == "+390612345678"


# --- the words --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("locale, stop, start", [("en", "STOP", "START"), ("ar", "إيقاف", "ابدأ")])
def test_the_texts_name_the_way_back_and_the_way_out(locale, stop, start):
    said = json.loads((ROOT / "web" / "app" / "messages" / f"{locale}.json").read_text())["channels"]["person"]
    for key in ("code_not_sent", "phone_taken"):
        assert stop in said[key] and start in said[key], key
