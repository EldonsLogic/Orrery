"""DSC-026 send limits (contract section 10, EML-007): rate, warm-up and tenant budget. Synthetic data only."""

import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_connector.gate import SendRefused, execute_send  # noqa: E402
from email_connector.sandbox_provider import ProviderRefused, SandboxProvider  # noqa: E402
from test_send_gate import CONFIG, OTHER, T, base, confirm, make_store  # noqa: E402

START = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
CAPS = ["maxPerSecond", "maxPerDay", "marketingDailyCap", "budget"]


class World:
    """One store, one provider and a clock the test moves; every send gets its own idempotency key."""

    def __init__(self):
        self.store, self.provider, self.now, self.sends = make_store(), SandboxProvider(), START, 0
        s = self.store
        s.consents += [dict(c, tenantId=OTHER) for c in s.consents]
        for t in (T, OTHER):
            main = s.capabilities[(t, "con_main")]
            s.capabilities[(t, "con_two")] = dict(
                main, rateLimit=dict(main["rateLimit"]), warmup=dict(main["warmup"]),
                apiKeyRef=main["apiKeyRef"].replace("con_main", "con_two"),
                webhookSecretRef=main["webhookSecretRef"].replace("con_main", "con_two"))
            s.domains[(t, "dom_two")] = {"tenantId": t, "domain": "two.example.test", "state": "verified"}

    def cap(self, name, value, tenant=T, connection="con_main"):
        capability = self.store.capabilities[(tenant, connection)]
        if name == "budget":
            self.store.send_budgets[tenant] = {"maxPerDay": value}
        else:
            capability["warmup" if name == "marketingDailyCap" else "rateLimit"][name] = value

    def make(self, purpose="marketing", tenant=T, mode="single", **fields):
        self.sends += 1
        send = dict(base(purpose, mode, tenant), idempotencyKey="01JF%022d" % self.sends, **fields)
        if send["senderDomainRef"] == "dom_two":
            send["fromDomain"] = "two.example.test"
        return confirm(self.store, send)

    def run(self, send):
        """The refusal code, or None when the send went out."""
        try:
            execute_send(self.store, self.provider, send, send["tenantId"], "usr_sender",
                         dict(CONFIG, clock=lambda: self.now))
        except SendRefused as exc:
            return exc.code
        return None

    def send(self, *args, **fields):
        return self.run(self.make(*args, **fields))

    def later(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def w():
    return World()


@pytest.mark.parametrize("name,window", list(zip(CAPS, [timedelta(seconds=1)] + [timedelta(days=1)] * 3)))
def test_send_over_a_cap_is_refused_before_the_provider_until_the_window_has_passed(w, name, window):
    w.cap(name, 2)
    assert [w.send(), w.send()] == [None, None]
    before = (dict(w.store.send_counts), dict(w.store.recipient_claims), list(w.store.unsubscribe_tokens))
    assert w.send() == "EML-007"
    w.now = START + window - timedelta(microseconds=1)  # a rolling window: a new calendar day alone frees nothing
    assert w.send() == "EML-007" and len(w.provider.outbox) == 2
    assert before == (w.store.send_counts, w.store.recipient_claims, w.store.unsubscribe_tokens)  # nothing spent
    w.now = START + window
    assert w.send() is None


@pytest.mark.parametrize("state", ["warming", "complete"])
def test_warm_up_caps_marketing_only_and_whatever_the_state(w, state):
    w.store.capabilities[(T, "con_main")]["warmup"] = {"state": state, "marketingDailyCap": 1}
    assert w.send("transactional") is None  # neither counted nor capped by warm-up
    assert [w.send(), w.send(), w.send("transactional")] == [None, "EML-007", None]


def test_warm_up_holds_for_the_connection_and_for_the_domain_over_connections(w):
    w.cap("marketingDailyCap", 1)
    w.cap("marketingDailyCap", 1, connection="con_two")
    assert w.send() is None
    assert w.send(connectionRef="con_two") == "EML-007"  # the same domain through a second connection
    assert w.send(senderDomainRef="dom_two") == "EML-007"  # a second domain on the same warming connection
    assert w.send(connectionRef="con_two", senderDomainRef="dom_two") is None


def test_budget_counts_every_connection_domain_and_purpose_of_the_tenant(w):
    w.cap("budget", 2)
    assert [w.send(), w.send("transactional", connectionRef="con_two", senderDomainRef="dom_two")] == [None, None]
    assert [w.send("transactional"), w.send(connectionRef="con_two")] == ["EML-007", "EML-007"]


@pytest.mark.parametrize("name", CAPS)
def test_caps_of_one_tenant_or_connection_do_not_touch_another(w, name):
    others = [{"tenant": OTHER}]  # same refs, same domain name
    if name != "budget":  # the budget is the tenant's own, over its connections
        others.append({"connectionRef": "con_two", "senderDomainRef": "dom_two"})
    for tenant, connection in ((T, "con_main"), (T, "con_two"), (OTHER, "con_main")):
        w.cap(name, 1, tenant, connection)
    for fields in [{}] + others:
        assert [w.send(**fields), w.send(**fields)] == [None, "EML-007"]


@pytest.mark.parametrize("name", CAPS)
def test_parallel_sends_cannot_pass_a_cap_together(w, name):
    class SlowCounts(dict):
        def get(self, *args):  # a pause between reading a count and writing it: without the lock all 16 pass
            found = super().get(*args)
            time.sleep(0.001)
            return found

    w.store.send_counts = SlowCounts()
    w.cap(name, 5)
    sends, codes, gate = [w.make() for _ in range(16)], [], threading.Barrier(16)
    for n, send in enumerate(sends):  # one confirmation and approval each: confirm() reuses the same ids
        send.update(confirmationId="cf_p%d" % n, approvalId="apr_p%d" % n)
        confirm(w.store, send)

    def go(send):
        gate.wait()
        codes.append(w.run(send))

    threads = [threading.Thread(target=go, args=(send,)) for send in sends]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes.count(None) == 5 and codes.count("EML-007") == 11 and len(w.provider.outbox) == 5


def test_repeat_of_a_done_send_is_not_counted_again(w):
    w.cap("maxPerDay", 2)
    send = w.make()
    assert [w.run(send), w.run(send), w.run(send), w.send(), w.send()] == [None, None, None, None, "EML-007"]


def test_provider_refusal_gives_the_day_back_and_a_retry_counts_once(w):
    for name in ("maxPerDay", "marketingDailyCap", "budget"):
        w.cap(name, 2)
    send, w.provider.fail = w.make(), True
    assert [w.run(send) for _ in range(3)] == ["EML-008"] * 3  # certainly not sent: nothing spent
    w.provider.fail = False
    assert [w.run(send), w.send(), w.send()] == [None, None, "EML-007"]


def test_refused_provider_calls_still_fill_the_second(w):
    w.cap("maxPerSecond", 2)
    send, w.provider.fail = w.make(), True
    assert [w.run(send) for _ in range(3)] == ["EML-008", "EML-008", "EML-007"]  # a retry loop is paced too


def test_unknown_outcome_stays_counted(w):
    class CrashAfterSend(SandboxProvider):
        def send(self, message):
            super().send(message)
            raise RuntimeError("timeout after the provider accepted")

    w.cap("budget", 1)
    w.provider, send = CrashAfterSend(), w.make()
    assert [w.run(send), w.run(send), w.send()] == ["EML-008", "outcome_unknown", "EML-007"]
    assert len(w.provider.outbox) == 1


def test_store_loss_on_release_keeps_claim_and_count_together(w):
    class RefuseAndLoseStore(SandboxProvider):
        def send(self, message):
            w.store.fail_tables = {"send_counts"}
            raise ProviderRefused("synthetic refusal")

    w.cap("budget", 1)
    w.provider, send = RefuseAndLoseStore(), w.make()
    assert w.run(send) == "unavailable"
    w.store.fail_tables = set()
    assert len(w.store.recipient_claims) == 1 and w.send() == "EML-007"


def test_lost_counter_on_release_keeps_the_claim(w):
    class RefuseAndLoseCounts(SandboxProvider):
        def send(self, message):
            w.store.send_counts = {}
            raise ProviderRefused("synthetic refusal")

    w.provider, send = RefuseAndLoseCounts(), w.make()
    assert w.run(send) is not None and w.run(send) == "outcome_unknown"  # never sent on an unsure count


def test_batch_stops_at_the_cap_and_a_retry_mails_only_the_rest(w):
    w.store.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    w.cap("marketingDailyCap", 3)
    send = w.make(mode="campaign_batch")
    assert w.run(send) == "EML-007" and len(w.provider.outbox) == 3
    assert w.run(send) == "EML-007" and len(w.provider.outbox) == 3
    w.later(days=1)
    assert w.run(send) is None
    assert [m["to"][:4] for m in w.provider.outbox] == ["ct_a", "ct_b", "ct_c", "ct_x"]
    assert [w.send(), w.send(), w.send()] == [None, None, "EML-007"]  # only the fourth counts today


def test_cap_lowered_during_a_batch_applies_to_the_next_recipient(w):
    class LowerAfterFirst(SandboxProvider):
        def send(self, message):
            w.cap("budget", 1)
            return super().send(message)

    w.provider = LowerAfterFirst()
    assert w.run(w.make(mode="campaign_batch")) == "EML-007" and len(w.provider.outbox) == 1


def test_numbers_in_the_request_are_ignored(w):
    w.cap("maxPerDay", 1)
    own = {"rateLimit": {"maxPerSecond": 500, "maxPerDay": 5000}, "budget": {"maxPerDay": 5000},
           "warmup": {"state": "complete", "marketingDailyCap": 5000}}
    assert [w.send(**own), w.send(**own)] == [None, "EML-007"]


@pytest.mark.parametrize("value", [None, "50", 50.0, float("nan"), True, -1, [50]])
@pytest.mark.parametrize("name", CAPS)
def test_unreadable_limit_refuses(w, name, value):
    w.cap(name, value)
    for purpose in ("marketing", "transactional"):
        assert w.send(purpose) == "unavailable"
    assert w.provider.outbox == [] and w.store.send_counts == {} and w.store.recipient_claims == {}


@pytest.mark.parametrize("name,value", [("maxPerSecond", 0), ("maxPerSecond", 501), ("maxPerDay", 0),
                                        ("maxPerDay", 5000001), ("marketingDailyCap", 0)])
def test_limit_outside_the_schema_range_refuses(w, name, value):
    w.cap(name, value)
    assert w.send() == "unavailable" and w.provider.outbox == []


def test_budget_of_zero_allows_nothing(w):
    w.cap("budget", 0)
    assert w.send() == "EML-007"


@pytest.mark.parametrize("field", ["rateLimit", "warmup"])
@pytest.mark.parametrize("value", ["absent", None, {}, {"state": "paused", "marketingDailyCap": 5}])
def test_missing_or_malformed_limit_group_refuses(w, field, value):
    capability = w.store.capabilities[(T, "con_main")]
    if value == "absent":
        del capability[field]
    else:
        capability[field] = value
    assert w.send("transactional") == "unavailable" and w.provider.outbox == []


@pytest.mark.parametrize("value", ["absent", None, {}, []])
def test_missing_budget_refuses(w, value):
    if value == "absent":
        del w.store.send_budgets[T]
    else:
        w.store.send_budgets[T] = value
    assert w.send() == "unavailable" and w.provider.outbox == []


@pytest.mark.parametrize("table", ["send_budgets", "send_counts"])
def test_store_failure_on_limits_refuses(w, table):
    w.store.fail_tables = {table}
    assert w.send() == "unavailable" and w.provider.outbox == [] and w.store.recipient_claims == {}


def test_clock_that_goes_backwards_refuses_until_it_catches_up(w):
    assert w.send() is None
    w.later(seconds=-1)
    assert w.send() == "unavailable" and len(w.provider.outbox) == 1
    assert w.send("transactional", tenant=OTHER) is None  # its own, untouched
    w.later(seconds=1)
    assert w.send() is None


def test_clock_that_fails_refuses(w):
    send = w.make()
    w.now = None
    assert w.run(send) is not None and w.provider.outbox == [] and w.store.recipient_claims == {}
