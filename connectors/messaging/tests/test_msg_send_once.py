"""One idempotency key is one message to a person (contract section 3, MT-52; review of #1006, 2026-12-26): in
parallel, after a stopped process and after an unclear provider answer. Made-up data and test accounts only."""
import copy
import sqlite3
import threading

import pytest

from msg_world import CAP_WA, CONV, DRAFT, OTHER, T, WA_NUMBER, World
from messaging_connector import Connector, Refused
from messaging_connector.durable import DurableStore, StoreUnavailable
from messaging_connector.sandbox_provider import ProviderRefused

KEY = DRAFT["idempotencyKey"]
SECOND_KEY = "01J8ZK3QW5V6X7Y8Z9A0B1C2F1"


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def attempt(w, send=DRAFT, conn=None, **kw):
    """The result of a send, or the code of its refusal."""
    before, w.conn = w.conn, conn or w.conn
    try:
        return w.send(send, **kw)
    except Refused as r:
        return r.code
    finally:
        w.conn = before


def second_process(w):
    """Another connector on the same store file, with nothing the first one held in memory about its sends."""
    c = Connector(w.conn.durable.path, lambda: w.clock[0])
    c.registry, c.secrets, c.provider = w.conn.registry, w.conn.secrets, w.conn.provider
    c.send_worker, c.ledger = w.conn.send_worker, w.conn.ledger
    return c


def sent(w):
    return len(w.conn.provider.outbox)


def during(monkeypatch, obj, name, act):
    """Run ``act`` once, inside the next call of one step."""
    real, left = getattr(obj, name), [1]

    def call(*a, **kw):
        if left:
            left.pop()
            act()
        return real(*a, **kw)
    monkeypatch.setattr(obj, name, call)


# --- the same key in parallel ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["read_account", "send"])
def test_a_second_send_that_arrives_during_the_first_is_refused(w, monkeypatch, step):
    inner = []
    during(monkeypatch, w.conn.provider, step, lambda: inner.append(attempt(w)))
    first = attempt(w)
    assert inner == ["request_in_progress"] and sent(w) == 1
    assert attempt(w) == first and sent(w) == 1


def test_two_processes_with_the_same_key_send_once(w, monkeypatch):
    """Two threads, each with its own connection to the store; the second runs while the first reads its token."""
    reading, done, out = threading.Event(), threading.Event(), {}
    real = w.conn.provider.read_account

    def read_account(token):
        if threading.current_thread().name == "first":
            reading.set()
            assert done.wait(20)
        return real(token)

    def run():
        name = threading.current_thread().name
        try:
            c = second_process(w)
            env = {"user_id": DRAFT["sentBy"], "agent_id": DRAFT["draftedBy"], "approval_id": DRAFT.get("approvalId"),
                   "tainted": DRAFT["tainted"]}
            out[name] = c.execute_send(DRAFT, (T, "usr_0003"), env)
        except Refused as r:
            out[name] = r.code
        finally:
            if name == "second":
                done.set()
    monkeypatch.setattr(w.conn.provider, "read_account", read_account)
    first, second = threading.Thread(target=run, name="first"), threading.Thread(target=run, name="second")
    first.start()
    assert reading.wait(20)
    second.start()
    second.join(30)
    first.join(30)
    assert out["second"] == "request_in_progress" and out["first"]["messageId"] and sent(w) == 1


def test_another_send_during_the_first_still_counts_for_the_daily_cap(w, monkeypatch):
    other = w.prepare({**DRAFT, "idempotencyKey": SECOND_KEY, "confirmationId": "cnf_0099"})
    during(monkeypatch, w.conn.provider, "read_account", lambda: attempt(w, other))
    attempt(w)
    assert sent(w) == 2 and list(w.conn.sent_today.values()) == [2]


# --- a stopped process -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["before the provider", "after the provider", "after the record"])
def test_a_retry_after_a_stopped_process_never_sends_again(w, monkeypatch, step):
    def stop(*a, **kw):
        raise KeyboardInterrupt      # nothing after it runs, like a killed process
    provider, real = w.conn.provider, w.conn.provider.send
    if step == "before the provider":
        monkeypatch.setattr(provider, "send", stop)
    elif step == "after the provider":
        monkeypatch.setattr(w.conn.durable, "register_send", stop)
    else:
        monkeypatch.setattr(w.conn, "report_dropped", stop)
    with pytest.raises(KeyboardInterrupt):
        w.send(DRAFT)
    monkeypatch.setattr(provider, "send", real)
    before = sent(w)
    again = attempt(w, conn=second_process(w))
    if step == "after the record":   # the key and the message id were recorded in one step, so the answer is known
        assert again["providerMessageId"] == "sbx.000001"
    else:
        assert again == "request_in_progress"
    assert sent(w) == before


def test_a_repeat_after_a_restart_gives_the_first_answer(w):
    first = attempt(w)
    assert attempt(w, conn=second_process(w)) == first and sent(w) == 1
    other = w.prepare({**DRAFT, "text": "Another text."})
    assert attempt(w, other, conn=second_process(w)) == "idempotency_conflict" and sent(w) == 1


# --- an unclear answer -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("accepted", [True, False])
def test_a_retry_after_an_unclear_provider_answer_never_sends_again(w, monkeypatch, accepted):
    real, calls = w.conn.provider.send, []

    def unclear(token, message):
        calls.append(1)
        if accepted:
            real(token, message)
        raise TimeoutError("no answer")
    monkeypatch.setattr(w.conn.provider, "send", unclear)
    assert attempt(w) == "internal_error"
    assert w.conn.alerts[-1]["code"] == "send_outcome_unknown"
    assert [attempt(w), attempt(w, conn=second_process(w))] == ["outcome_unknown"] * 2 and calls == [1]
    w.tick(minutes=30)
    w.conn.purge()                   # the key is no repeat mark of a webhook: it does not expire
    assert attempt(w) == "outcome_unknown" and calls == [1]


@pytest.mark.parametrize("broken", [["register_send"], ["register_send", "mark_unknown"]])
def test_a_store_that_fails_after_the_send_is_alerted_and_keeps_the_key(w, monkeypatch, broken):
    def down(*a):
        raise sqlite3.OperationalError("disk I/O error")
    with monkeypatch.context() as m:
        for name in broken:
            m.setattr(w.conn.durable, name, down)
        assert attempt(w) == "internal_error" and sent(w) == 1
    assert w.conn.alerts[-1]["code"] == "send_outcome_unknown" and w.conn.alerts[-1]["messageId"]
    assert any(a["event"] == "message.send_outcome_unknown" for a in w.conn.audit_log)
    expected = "request_in_progress" if "mark_unknown" in broken else "outcome_unknown"
    assert attempt(w, conn=second_process(w)) == expected and sent(w) == 1


def test_a_store_that_cannot_claim_the_key_sends_nothing(w, monkeypatch):
    def down(*a):
        raise StoreUnavailable("lost")
    monkeypatch.setattr(w.conn.durable, "claim_send", down)
    assert attempt(w) == "store_unavailable" and sent(w) == 0


# --- known not to be sent: the key is free again ---------------------------------------------------------------------
def test_a_known_refusal_frees_the_key(w, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(w.conn.provider, "read_account", lambda token: None)
        assert attempt(w) == "MSG-016" and sent(w) == 0
    with monkeypatch.context() as m:
        def no(*a):
            raise ProviderRefused("no")
        m.setattr(w.conn.provider, "send", no)
        assert attempt(w) == "MSG-008" and sent(w) == 0
    w.conn.registry.daily_cap[T] = 0
    assert attempt(w) == "MSG-007"
    del w.conn.registry.daily_cap[T]
    assert attempt(w)["messageId"] and sent(w) == 1


def test_only_a_running_claim_can_be_freed(w):
    first = attempt(w)
    w.conn.durable.release_send(T, KEY)
    w.conn.durable.mark_unknown(T, KEY)
    assert attempt(w) == first and sent(w) == 1


# --- each company has its own keys -----------------------------------------------------------------------------------
def test_the_same_key_in_another_company_is_another_key(w):
    reg = w.conn.registry
    cap = copy.deepcopy(CAP_WA)
    cap["channelAccountRef"], cap["credentialCheck"]["providerAccountId"] = "ca_wa_other_1", "900800700600"
    w.add_capability(cap, tenant=OTHER)
    reg.add_contact(OTHER, "ct_0042", "whatsapp", WA_NUMBER, "SA")
    reg.conversations[(OTHER, CONV["conversationId"])] = {**copy.deepcopy(CONV), "tenantId": OTHER,
                                                          "channelAccountRef": "ca_wa_other_1"}
    theirs = w.prepare({**DRAFT, "tenantId": OTHER, "channelAccountRef": "ca_wa_other_1", "text": "Another text."})
    mine = attempt(w)
    other = attempt(w, theirs, caller=(OTHER, "usr_0003"))
    assert mine["messageId"] != other["messageId"] and sent(w) == 2      # no conflict, and no answer of the first
    assert attempt(w) == mine and attempt(w, theirs, caller=(OTHER, "usr_0003")) == other and sent(w) == 2


def test_a_store_file_without_the_send_keys_is_refused_and_an_old_one_gets_them(tmp_path):
    path = tmp_path / "s.db"
    s = DurableStore.create(path)
    s._db.execute("DROP TABLE send_keys")
    s._db.close()
    with pytest.raises(StoreUnavailable):
        DurableStore(path)
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE withdrawn; PRAGMA user_version = 0;")   # a file made by 0.2.0
    db.close()
    s = DurableStore(path)
    assert s.claim_send(T, KEY, "h", "2026-01-01T12:00:00Z") is None
    assert s.claim_send(T, KEY, "h", "2026-01-01T12:00:00Z")["state"] == "in_progress"
