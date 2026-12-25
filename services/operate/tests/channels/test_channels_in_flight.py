"""OPR-015 send guards: how many sends may be in flight, what one company may take of it, what a redelivery is told after
an unknown send, and what an unknown send costs."""
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from channel_helpers import PASSED, LimitEvent, Rig, by_channel, note, wait_until

import channels.service as service_mod
from channels import Delivery, NotSent, SendResult

SHARE, PLACES = 10, 50  # the placeholders: places of one company, and of the whole process, per channel


def stuck(tenants=("t1",), free=(), seconds=9, push=True, answer=lambda: SendResult("late-1", 3)):
    """WhatsApp hangs until `r.gate` opens, except for the companies in `free`. `r.calls` holds the addresses sent to."""
    r = Rig(whatsapp=True, push=push, budget=1000, tenants=tenants)
    r.gate, r.calls, r.guards.seconds = threading.Event(), [], seconds
    numbers = {t: f"+9665{i:08d}" for i, t in enumerate(tenants)}
    for t in tenants:
        r.opt_in("whatsapp", tenant=t, address=numbers[t])
        r.opt_in("push", tenant=t)

    def send(message):
        r.calls.append(message.address)
        if message.address not in {numbers[t] for t in free}:
            r.gate.wait(120)
        return answer()

    r.wa.send = send
    return r


def send(r, tenant="t1", event="evt-1", channel="whatsapp"):
    return by_channel(r.svc.notify(note(tenant_id=tenant, event_id=event)))[channel]


def sending():
    return [t for t in threading.enumerate() if t.name == "channel-send"]


def settle(r):
    r.gate.set()
    for t in sending():
        t.join(120)


def details(r):
    return {e["detail"] for e in r.audit_log if e.get("channel") == "whatsapp" and "detail" in e}


def flood(r, jobs, held, check):
    """200 parallel sends to a hung provider, none of them overdue. `held` get a place; the rest is refused at once."""
    with ThreadPoolExecutor(200) as pool:
        waiting = [pool.submit(send, r, tenant, event) for tenant, event in jobs]
        try:
            assert wait_until(lambda: sum(w.done() for w in waiting) == len(jobs) - held)
            assert wait_until(lambda: len(r.calls) == held) and wait_until(lambda: len(sending()) == held)
            assert all(t.daemon for t in sending())  # a hung provider does not hold up a shutdown
            assert {w.result() for w in waiting if w.done()} == {Delivery("whatsapp", "refused", "adapter_failed")}
            assert sum(claim[3] == "whatsapp" for claim in r.claims.claimed) == held  # a refused send claimed nothing
            assert sum(r.budget.used.values()) == held  # and spent nothing
            check()
        finally:
            r.gate.set()
        assert sum(w.result().status == "sent" for w in waiting) == held
    settle(r)
    assert send(r, "t1", "evt-after").status == "sent" and wait_until(lambda: not r.svc._in_flight)


def test_two_hundred_parallel_hung_sends_of_one_company_take_its_share_and_another_company_still_sends():
    r = stuck(("t1", "t2"), free=("t2",))

    def check():
        r.calls.clear()
        assert [send(r, "t2", f"evt-{i}").status for i in range(30)] == ["sent"] * 30 and len(r.calls) == 30
        assert send(r, "t1", "evt-push", "push").status == "sent"  # its other channel is not touched either
        assert details(r) == {"tenant_sends_in_flight"}

    flood(r, [("t1", f"evt-{i}") for i in range(200)], SHARE, check)


def test_two_hundred_parallel_hung_sends_of_many_companies_never_pass_the_places_of_the_process():
    tenants = tuple(f"t{i}" for i in range(1, 21))
    r = stuck(tenants)

    def check():
        assert details(r) == {"sends_in_flight"}
        assert send(r, "t1", "evt-push", "push").status == "sent"  # 50 stuck WhatsApp sends leave push open

    flood(r, [(t, f"evt-{i}") for i in range(10) for t in tenants], PLACES, check)


def test_overdue_sends_of_one_company_stop_that_company_only_and_before_claim_and_spend():
    r = stuck(("t1", "t2"), free=("t2",), seconds=PASSED)
    assert {send(r, "t1", f"evt-{i}").status for i in range(SHARE)} == {"unknown"}
    d = send(r, "t1", "evt-next")
    assert (d.status, d.reason, details(r)) == ("refused", "adapter_failed", {"tenant_sends_in_flight"})
    assert wait_until(lambda: len(r.calls) == SHARE) and r.budget.used["t1"] == SHARE and ("t1", "evt-next", "u1", "whatsapp") not in r.claims.claimed
    r.guards.seconds = 9
    assert [send(r, "t2", f"evt-{i}").status for i in range(SHARE + 5)] == ["sent"] * (SHARE + 5)
    settle(r)
    assert send(r, "t1", "evt-next").status == "sent"  # the refusal kept no claim, so a redelivery goes out


def test_the_place_is_free_again_before_the_caller_learns_the_outcome(monkeypatch):
    class Watched(LimitEvent):
        def set(self):
            taken.append(dict(r.svc._in_flight))
            super().set()

    r, taken = stuck(free=("t1",), push=False), []
    monkeypatch.setattr(service_mod, "Event", Watched)
    assert send(r).status == "sent" and taken == [{}]  # else a caller at its last place would refuse its next send


@pytest.mark.parametrize("cause", ["duplicate", "budget_exhausted", "audit_unavailable", "store_unavailable"])
def test_a_refusal_after_the_place_was_taken_gives_it_back(cause):
    r = stuck(free=("t1",))
    if cause == "duplicate":
        send(r, event="evt-x")
    broken = {"budget_exhausted": ("_spend", None), "audit_unavailable": ("_audit", None),
              "store_unavailable": ("_claims", None)}.get(cause)
    kept = getattr(r.svc, broken[0]) if broken else None
    if broken:
        setattr(r.svc, *broken)
    assert {send(r, event="evt-x").reason for _ in range(SHARE + 1)} == {cause}
    if broken:
        setattr(r.svc, broken[0], kept)
    assert send(r, event="evt-y").status == "sent"


def test_an_interrupt_before_the_send_gives_the_place_back():
    r = stuck(free=("t1",), push=False)

    def interrupted(*a):
        raise KeyboardInterrupt

    claim, r.claims.claim = r.claims.claim, interrupted
    for i in range(SHARE + 1):
        with pytest.raises(KeyboardInterrupt):
            r.svc.notify(note(event_id=f"evt-{i}"))
    r.claims.claim = claim
    assert send(r, event="evt-y").status == "sent"


@pytest.mark.parametrize("error", [RuntimeError, MemoryError, KeyboardInterrupt])
def test_a_send_that_could_not_start_is_a_failure_and_gives_its_place_back(monkeypatch, error):
    class NoThread(threading.Thread):
        def start(self):
            made.append(self)
            raise error("can't start new thread")

    r, made = stuck(free=("t1",), push=False), []
    with monkeypatch.context() as m:
        m.setattr(service_mod, "Thread", NoThread)
        for i in range(SHARE + 1):
            if error is KeyboardInterrupt:
                with pytest.raises(error):
                    r.svc.notify(note(event_id=f"evt-{i}"))
            else:
                assert send(r, event=f"evt-{i}").reason == "adapter_failed"
    for thread in made:
        thread.run()  # even if it runs after all, it must not send what was reported as not sent
    assert r.calls == [] and set(r.outcomes("whatsapp")) == {"attempt", "adapter_failed"}
    assert send(r, event="evt-y").status == "sent"


def test_an_error_after_the_send_began_is_unknown_not_a_failure(monkeypatch):
    class Begun(threading.Thread):
        def start(self):
            super().start()
            wait_until(lambda: r.calls)
            raise MemoryError

    r = stuck(push=False)
    monkeypatch.setattr(service_mod, "Thread", Begun)
    assert send(r).status == "unknown"
    settle(r)
    assert r.outcomes("whatsapp") == ["attempt", "outcome_unknown", "sent_late"] and not r.svc._in_flight


# What a redelivery is told: after an unknown send the message may be out, so no refusal may say that it is not.
STOPS = {
    "no adapter": lambda r: r.svc._adapters.pop("whatsapp"),
    "redirects": lambda r: setattr(r.wa, "follows_redirects", None),
    "no place left": lambda r: [send(r, event=f"evt-fill-{i}") for i in range(SHARE)],
    "no guard store": lambda r: setattr(r.svc, "_guards", None),
    "no template": lambda r: object.__setattr__(r.svc._cfg, "catalog_dir", "/nowhere"),
    "lint": lambda r: object.__setattr__(r.svc._cfg, "platform_domain", "frappe.example.test"),
}


@pytest.mark.parametrize("stop", STOPS)
def test_a_redelivery_after_an_unknown_send_never_says_that_nothing_went_out(stop):
    r = stuck(seconds=PASSED)
    assert send(r, event="evt-lost").status == "unknown"
    STOPS[stop](r)
    fresh, again = send(r, event="evt-fresh"), send(r, event="evt-lost")
    assert fresh.reason in ("adapter_failed", "store_unavailable", "template_unavailable", "lint_failed")
    assert (again.status, again.reason) == ("refused", "duplicate")
    assert ("t1", "evt-fresh", "u1", "whatsapp") not in r.claims.claimed  # asking does not claim
    r.claims.fail = True  # nobody can tell now, so it does not say that the message could not be delivered
    assert send(r, event="evt-lost").reason == "store_unavailable"
    settle(r)


@pytest.mark.parametrize("answer", [None, "yes", 1])
def test_a_claim_store_that_answers_no_clear_yes_or_no_counts_as_down(answer):
    r = stuck()
    r.svc._adapters.pop("whatsapp")
    r.claims.is_claimed = lambda *a: answer
    assert send(r).reason == "store_unavailable"


def test_a_claim_that_was_stored_but_answered_with_an_error_is_no_duplicate():
    r = stuck()
    claim = r.claims.claim

    def stored_then_failed(*key):
        claim(*key)
        raise OSError("connection reset")

    r.claims.claim = stored_then_failed
    assert send(r).reason == "store_unavailable" and r.calls == []


# What an unknown send costs: the reserved unit stays spent, a late acceptance adds only what is above it.
def late(cost, fail_charge=False, answer=None):
    r = stuck(seconds=PASSED, answer=answer or (lambda: SendResult("late-1", cost)))
    r.budget.fail_charge = fail_charge
    assert send(r).status == "unknown" and send(r).reason == "duplicate"
    assert r.budget.used == {"t1": 1}
    settle(r)
    assert send(r).reason == "duplicate"
    return r, {e["outcome"]: e for e in r.audit_log if e["channel"] == "whatsapp" and e["outcome"] != "duplicate"}


@pytest.mark.parametrize("cost", [1, 3])
def test_a_late_acceptance_is_charged_once_in_full(cost):
    r, rows = late(cost)
    assert r.budget.used == {"t1": cost} == {"t1": sum(e.get("cost_units", 0) for e in rows.values())}
    assert rows["outcome_unknown"]["units_reserved"] == 1 and "units_reserved" not in rows["sent_late"]


def test_a_late_charge_that_fails_leaves_the_missing_units_in_the_audit():
    r, rows = late(3, fail_charge=True)
    assert r.budget.used == {"t1": 1} and rows["spend_record_failed"]["cost_units"] == 2


def test_an_unknown_send_that_never_answers_well_keeps_its_unit_and_shows_it_as_open():
    def error():
        raise OSError("connection reset")

    r, rows = late(0, answer=error)
    assert r.budget.used == {"t1": 1} and set(rows) == {"attempt", "outcome_unknown"}
    assert rows["outcome_unknown"]["units_reserved"] == 1 and "cost_units" not in rows["outcome_unknown"]


def refuses(message):
    raise NotSent


@pytest.mark.parametrize("budget_down", [False, True])
def test_a_send_that_failed_for_certain_costs_nothing_and_shows_a_unit_it_could_not_give_back(budget_down):
    r = stuck()
    r.wa.send, r.budget.fail_release = refuses, budget_down
    assert send(r).reason == "adapter_failed" and r.budget.used == {"t1": int(budget_down)}
    (row,) = [e for e in r.audit_log if e["outcome"] == "adapter_failed"]
    assert row.get("units_reserved", 0) == int(budget_down) and "cost_units" not in row
    assert send(r).reason == "duplicate"  # the event had its one try


def test_a_push_reserves_nothing_and_its_unknown_row_says_so():
    r = stuck(free=("t1",))
    r.push.fail_with = TimeoutError()
    assert send(r, channel="push").status == "unknown"
    (row,) = [e for e in r.audit_log if e["outcome"] == "outcome_unknown"]
    assert "units_reserved" not in row
    settle(r)


def test_the_guard_port_is_part_of_the_package():
    from channels import SendGuards
    assert {"push_hosts", "send_seconds"} <= set(dir(SendGuards))


def test_a_late_answer_gives_back_only_its_own_place():
    r = stuck(seconds=PASSED, push=False)
    gates = {}
    r.wa.send = lambda m: gates.setdefault(m.idempotency_key, threading.Event()).wait(120) and SendResult("late-1", 1)
    assert [send(r, event=f"evt-{i}").status for i in range(2)] == ["unknown"] * 2
    assert wait_until(lambda: len(gates) == 2) and r.svc._in_flight == {("whatsapp", "t1"): 2}
    first, second = gates.values()
    first.set()
    assert wait_until(lambda: len(sending()) == 1) and r.svc._in_flight == {("whatsapp", "t1"): 1}
    second.set()
    assert wait_until(lambda: not sending()) and not r.svc._in_flight
