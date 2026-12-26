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
CAPS = ["maxPerSecond", "maxPerDay", "marketingDailyCap", "domainDailyCap", "budget"]
NEWS, TWO = "news.example.test", "two.example.test"
REFS = {NEWS: "dom_news", TWO: "dom_two"}
SHARED = ("maxPerDay", "budget")  # caps of both purposes: part of them is set aside for transactional mail


def purpose_of(name):
    """A purpose that can use the whole of this cap."""
    return "transactional" if name in SHARED else "marketing"


def sender_domain(tenant, name, cap=50, shared=None, state="warming"):
    return {"tenantId": tenant, "domain": name, "state": "verified", "warmupDomain": shared or name.lower(),
            "warmup": {"state": state, "marketingDailyCap": cap}}


class World:
    """One store, one provider, a wall clock and an uptime the test moves; each send has its own idempotency key."""

    def __init__(self):
        self.store, self.provider, self.now, self.sends = make_store(), SandboxProvider(), START, 0
        self.uptime = 0.0
        s = self.store
        s.monotonic = lambda: self.uptime
        s.consents += [dict(c, tenantId=OTHER) for c in s.consents]
        for t in (T, OTHER):
            main = s.capabilities[(t, "con_main")]
            s.capabilities[(t, "con_two")] = dict(
                main, rateLimit=dict(main["rateLimit"]), warmup=dict(main["warmup"]),
                apiKeyRef=main["apiKeyRef"].replace("con_main", "con_two"),
                webhookSecretRef=main["webhookSecretRef"].replace("con_main", "con_two"))
            s.domains[(t, "dom_two")] = sender_domain(t, TWO)

    def cap(self, name, value, tenant=T, connection="con_main", domain=NEWS):
        capability = self.store.capabilities[(tenant, connection)]
        if name == "budget":
            self.store.send_budgets[tenant] = {"maxPerDay": value, "transactionalReservePercent": 20}
        elif name == "domainDailyCap":
            self.store.domains[(tenant, REFS[domain])]["warmup"] = {"state": "warming", "marketingDailyCap": value}
        else:
            capability["warmup" if name == "marketingDailyCap" else "rateLimit"][name] = value

    def make(self, purpose="marketing", tenant=T, mode="single", **fields):
        self.sends += 1
        send = dict(base(purpose, mode, tenant), idempotencyKey="01JF%022d" % self.sends, **fields)
        if send["senderDomainRef"] == "dom_two":
            send["fromDomain"] = TWO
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
        """Time passes: the wall clock and the uptime move together."""
        self.now += timedelta(**delta)
        self.uptime += timedelta(**delta).total_seconds()

    def jump(self, **delta):
        """The wall clock is set to another time while no time passes."""
        self.now += timedelta(**delta)


@pytest.fixture
def w():
    return World()


@pytest.mark.parametrize("name,window", list(zip(CAPS, [timedelta(seconds=1)] + [timedelta(days=1)] * 4)))
def test_send_over_a_cap_is_refused_before_the_provider_until_the_window_has_passed(w, name, window):
    w.cap(name, 2)
    purpose = purpose_of(name)
    assert [w.send(purpose), w.send(purpose)] == [None, None]
    before = (dict(w.store.send_counts), dict(w.store.recipient_claims), dict(w.store.unsubscribe_tokens))
    assert w.send(purpose) == "EML-007"
    w.later(seconds=window.total_seconds(), microseconds=-1)  # a rolling window: a new calendar day alone frees nothing
    assert w.send(purpose) == "EML-007" and len(w.provider.outbox) == 2
    assert before == (w.store.send_counts, w.store.recipient_claims, w.store.unsubscribe_tokens)  # nothing spent
    w.later(microseconds=1)
    assert w.send(purpose) is None


@pytest.mark.parametrize("state", ["warming", "complete"])
def test_warm_up_caps_marketing_only_and_whatever_the_state(w, state):
    w.store.capabilities[(T, "con_main")]["warmup"] = {"state": state, "marketingDailyCap": 1}
    assert w.send("transactional") is None  # neither counted nor capped by warm-up
    assert [w.send(), w.send(), w.send("transactional")] == [None, "EML-007", None]


@pytest.mark.parametrize("state", ["warming", "complete"])
def test_a_second_connection_with_a_larger_cap_does_not_raise_the_domain_cap(w, state):
    w.cap("marketingDailyCap", 2)
    w.cap("domainDailyCap", 2)
    w.store.capabilities[(T, "con_two")]["warmup"] = {"state": state, "marketingDailyCap": 10}
    assert [w.send() for _ in range(3)] == [None, None, "EML-007"]
    assert [w.send(connectionRef="con_two") for _ in range(8)] == ["EML-007"] * 8
    assert len(w.provider.outbox) == 2
    assert w.send("transactional", connectionRef="con_two") is None  # warm-up caps marketing only


def test_a_new_domain_on_a_warm_connection_keeps_its_own_cap(w):
    w.store.capabilities[(T, "con_main")]["warmup"] = {"state": "complete", "marketingDailyCap": 5000}
    w.cap("domainDailyCap", 5)
    assert [w.send() for _ in range(60)] == [None] * 5 + ["EML-007"] * 55 and len(w.provider.outbox) == 5


def test_a_domain_spelled_in_another_case_shares_its_cap(w):
    w.cap("domainDailyCap", 1)
    w.store.domains[(T, "dom_caps")] = sender_domain(T, "News.Example.TEST")
    assert w.send() is None
    assert w.send(senderDomainRef="dom_caps", fromDomain="News.Example.TEST") == "EML-007"
    assert len(w.provider.outbox) == 1


@pytest.mark.parametrize("value", ["absent", None, {}, [], {"marketingDailyCap": 5}, {"state": "warming"},
                                   {"state": "paused", "marketingDailyCap": 5},
                                   {"state": "warming", "marketingDailyCap": 0}])
def test_missing_or_malformed_domain_warm_up_stops_marketing_and_never_invoices(w, value):
    if value == "absent":  # another tenant's record of the same domain does not stand in for it
        del w.store.domains[(T, "dom_news")]["warmup"]
    else:
        w.store.domains[(T, "dom_news")]["warmup"] = value
    assert w.send() == "unavailable" and w.provider.outbox == [] and w.store.recipient_claims == {}
    assert w.send("transactional") is None
    assert w.send(senderDomainRef="dom_two") is None and w.send(tenant=OTHER) is None


@pytest.mark.parametrize("value", ["absent", None, 5, "", "example.org", "ews.example.test", ".example.test", "NEWS.example.test",
                                   "x.news.example.test"])
def test_a_domain_without_its_parent_or_with_a_foreign_one_stops_marketing_only(w, value):
    if value == "absent":
        del w.store.domains[(T, "dom_news")]["warmupDomain"]
    else:
        w.store.domains[(T, "dom_news")]["warmupDomain"] = value
    assert [w.send(), w.send("transactional")] == ["unavailable", None]


def test_subdomains_share_one_warm_up_count_and_the_lowest_number(w):
    for t in (T, OTHER):
        for ref, name, cap in (("dom_news", NEWS, 3), ("dom_two", TWO, 9), ("dom_top", "example.test", 9)):
            w.store.domains[(t, ref)] = sender_domain(t, name, cap, shared="example.test")
    top = {"senderDomainRef": "dom_top", "fromDomain": "example.test"}
    assert [w.send(), w.send(senderDomainRef="dom_two"), w.send(**top)] == [None] * 3
    assert [w.send(), w.send(senderDomainRef="dom_two"), w.send(**top)] == ["EML-007"] * 3
    assert [w.send(tenant=OTHER), w.send("transactional")] == [None, None]


def test_the_number_of_a_domain_does_not_grow_with_a_second_record_of_it(w):
    w.cap("domainDailyCap", 1)
    w.store.domains[(T, "dom_again")] = sender_domain(T, NEWS, 5000, state="complete")
    assert [w.send(senderDomainRef="dom_again"), w.send(senderDomainRef="dom_again")] == [None, "EML-007"]


def test_a_domain_without_a_number_does_not_borrow_its_siblings_and_another_tenant_does_not_lower_it(w):
    w.store.domains[(OTHER, "dom_low")] = sender_domain(OTHER, "low." + NEWS, 1, shared=NEWS)
    assert [w.send(), w.send()] == [None, None]
    w.store.domains[(T, "dom_top")] = sender_domain(T, "top." + NEWS, 50, shared=NEWS)
    del w.store.domains[(T, "dom_news")]["warmup"]
    assert w.send() == "unavailable" and w.send(senderDomainRef="dom_top", fromDomain="top." + NEWS) is None


def test_a_sibling_without_a_number_changes_nothing_and_an_unreadable_one_stops_marketing(w):
    w.store.domains[(T, "dom_new")] = {"tenantId": T, "domain": "new." + NEWS, "state": "pending", "warmupDomain": NEWS}
    assert w.send() is None
    w.store.domains[(T, "dom_new")]["warmup"] = {"state": "warming", "marketingDailyCap": "many"}
    assert [w.send(), w.send("transactional")] == ["unavailable", None]


@pytest.mark.parametrize("name", SHARED)
def test_campaigns_leave_a_part_of_the_shared_caps_to_invoices_and_notices(w, name):
    w.cap(name, 10)  # 20 percent set aside
    assert [w.send() for _ in range(9)] == [None] * 8 + ["EML-007"]
    assert [w.send("transactional") for _ in range(3)] == [None, None, "EML-007"]


@pytest.mark.parametrize("name", SHARED)
def test_invoices_may_use_the_whole_cap_and_then_no_campaign_goes(w, name):
    w.cap(name, 5)
    assert [w.send("transactional") for _ in range(5)] == [None] * 5
    assert [w.send(), w.send("transactional")] == ["EML-007", "EML-007"]


@pytest.mark.parametrize("name", SHARED)
def test_beyond_the_closed_part_invoices_and_campaigns_compete(w, name):
    """What the contract says in section 10, with its numbers; Q-999 asks whether campaigns should stop earlier."""
    w.cap(name, 10)
    assert [w.send("transactional") for _ in range(6)] + [w.send() for _ in range(4)] == [None] * 10
    assert w.send("transactional") == "EML-007"


@pytest.mark.parametrize("percent,campaign", [(1, 9), (20, 8), (25, 7), (99, 0)])  # rounded in favour of invoices
def test_the_part_set_aside_is_rounded_up(w, percent, campaign):
    w.store.send_budgets[T] = {"maxPerDay": 10, "transactionalReservePercent": percent}
    assert [w.send() for _ in range(10)].count(None) == campaign


@pytest.mark.parametrize("value", ["absent", None, 0, 100, -1, 20.0, "20", True, [20]])
def test_no_campaign_goes_until_the_part_for_invoices_is_set(w, value):
    if value == "absent":
        del w.store.send_budgets[T]["transactionalReservePercent"]
    else:
        w.store.send_budgets[T]["transactionalReservePercent"] = value
    assert w.send() == "unavailable" and w.store.recipient_claims == {}
    assert w.send("transactional") is None


def test_the_claim_names_every_day_count_it_is_in_so_they_can_be_rebuilt(w):
    w.store.domains[(T, "dom_news")]["warmupDomain"] = "example.test"
    assert [w.send(), w.send("transactional")] == [None, None]
    counts = {scope: 0 for scope in w.store.send_counts if scope[0] != "rate"}
    for claim in w.store.recipient_claims.values():
        for scope in claim["countedIn"]:
            counts[tuple(scope)] += 1
    assert counts == {s: len(hits) for s, (_, hits) in w.store.send_counts.items() if s[0] != "rate"}
    assert counts[("warmup_domain", T, "example.test")] == 1 and counts[("budget", T)] == 2


def test_warm_up_holds_for_the_connection_and_for_the_domain_over_connections(w):
    for connection, domain in (("con_main", NEWS), ("con_two", TWO)):
        w.cap("marketingDailyCap", 1, connection=connection)
        w.cap("domainDailyCap", 1, domain=domain)
    assert w.send() is None
    assert w.send(connectionRef="con_two") == "EML-007"  # the same domain through a second connection
    assert w.send(senderDomainRef="dom_two") == "EML-007"  # a second domain on the same warming connection
    assert w.send(connectionRef="con_two", senderDomainRef="dom_two") is None


def test_budget_counts_every_connection_domain_and_purpose_of_the_tenant(w):
    w.cap("budget", 2)  # one of the two may be a campaign mail
    assert [w.send(), w.send("transactional", connectionRef="con_two", senderDomainRef="dom_two")] == [None, None]
    assert [w.send("transactional"), w.send(connectionRef="con_two")] == ["EML-007", "EML-007"]


@pytest.mark.parametrize("name", CAPS)
def test_caps_of_one_tenant_or_connection_do_not_touch_another(w, name):
    others = [{"tenant": OTHER}]  # same refs, same domain name
    if name != "budget":  # the budget is the tenant's own, over its connections
        others.append({"connectionRef": "con_two", "senderDomainRef": "dom_two"})
    for tenant, connection, domain in ((T, "con_main", NEWS), (T, "con_two", TWO), (OTHER, "con_main", NEWS)):
        w.cap(name, 1, tenant, connection, domain)
    for fields in [{}] + others:
        assert [w.send(purpose_of(name), **fields), w.send(purpose_of(name), **fields)] == [None, "EML-007"]


@pytest.mark.parametrize("name", CAPS)
def test_parallel_sends_cannot_pass_a_cap_together(w, name):
    class SlowCounts(dict):
        def get(self, *args):  # a pause between reading a count and writing it: without the lock all 16 pass
            found = super().get(*args)
            time.sleep(0.001)
            return found

    w.store.send_counts = SlowCounts()
    w.cap(name, 5)
    sends, codes, gate = [w.make(purpose_of(name)) for _ in range(16)], [], threading.Barrier(16)
    for n, send in enumerate(sends):  # one confirmation and approval each: confirm() reuses the same ids
        send.update({"confirmationId": "cf_p%d" % n}, **({"approvalId": "apr_p%d" % n} if "approvalId" in send else {}))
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
    w.cap("maxPerDay", 3)  # two campaign mails: a part is set aside
    send = w.make()
    assert [w.run(send), w.run(send), w.run(send), w.send(), w.send()] == [None, None, None, None, "EML-007"]


def test_provider_refusal_gives_the_day_back_and_a_retry_counts_once(w):
    for name in CAPS[1:]:
        w.cap(name, 3 if name in SHARED else 2)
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

    w.cap("budget", 2)  # one campaign mail
    w.provider, send = CrashAfterSend(), w.make()
    assert [w.run(send), w.run(send), w.send()] == ["EML-008", "outcome_unknown", "EML-007"]
    assert len(w.provider.outbox) == 1


def test_store_loss_on_release_keeps_claim_and_count_together(w):
    class RefuseAndLoseStore(SandboxProvider):
        def send(self, message):
            w.store.fail_tables = {"send_counts"}
            raise ProviderRefused("synthetic refusal")

    w.cap("budget", 2)  # one campaign mail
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
    assert [w.run(send), w.run(send)] == ["unavailable", "outcome_unknown"]  # never sent on an unsure count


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
            w.cap("budget", 2)  # one campaign mail
            return super().send(message)

    w.provider = LowerAfterFirst()
    assert w.run(w.make(mode="campaign_batch")) == "EML-007" and len(w.provider.outbox) == 1


def test_numbers_in_the_request_are_ignored(w):
    w.cap("maxPerDay", 2)  # one campaign mail
    own = {"rateLimit": {"maxPerSecond": 500, "maxPerDay": 5000}, "budget": {"maxPerDay": 5000},
           "warmup": {"state": "complete", "marketingDailyCap": 5000}}
    assert [w.send(**own), w.send(**own)] == [None, "EML-007"]


@pytest.mark.parametrize("value", [None, "50", 50.0, float("nan"), True, -1, [50]])
@pytest.mark.parametrize("name", CAPS)
def test_unreadable_limit_refuses(w, name, value):
    w.cap(name, value)
    assert w.send() == "unavailable"
    assert w.provider.outbox == [] and w.store.send_counts == {} and w.store.recipient_claims == {}
    assert w.send("transactional") == (None if name in ("marketingDailyCap", "domainDailyCap") else "unavailable")


@pytest.mark.parametrize("name,value", [("maxPerSecond", 0), ("maxPerSecond", 501), ("maxPerDay", 0),
                                        ("maxPerDay", 5000001), ("marketingDailyCap", 0),
                                        ("domainDailyCap", 0)])
def test_limit_outside_the_schema_range_refuses(w, name, value):
    w.cap(name, value)
    assert w.send() == "unavailable" and w.provider.outbox == []


def test_budget_of_zero_allows_nothing(w):
    w.cap("budget", 0)
    assert [w.send(), w.send("transactional")] == ["EML-007"] * 2


@pytest.mark.parametrize("field", ["rateLimit", "warmup"])
@pytest.mark.parametrize("value", ["absent", None, {}, {"state": "paused", "marketingDailyCap": 5}])
def test_missing_or_malformed_limit_group_refuses(w, field, value):
    capability = w.store.capabilities[(T, "con_main")]
    if value == "absent":
        del capability[field]
    else:
        capability[field] = value
    assert w.send() == "unavailable" and w.provider.outbox == []
    assert w.send("transactional") == (None if field == "warmup" else "unavailable")


@pytest.mark.parametrize("value", ["absent", None, {}, []])
def test_missing_budget_refuses(w, value):
    if value == "absent":
        del w.store.send_budgets[T]
    else:
        w.store.send_budgets[T] = value
    assert [w.send(), w.send("transactional")] == ["unavailable"] * 2 and w.provider.outbox == []


@pytest.mark.parametrize("table", ["send_budgets", "domains", "send_counts", "recipient_claims"])
def test_store_failure_on_limits_refuses(w, table):
    w.store.fail_tables = {table}
    assert w.send() == "unavailable" and w.provider.outbox == [] and w.store.recipient_claims == {}


def test_clock_that_goes_backwards_refuses_until_it_catches_up(w):
    assert w.send() is None
    w.jump(seconds=-1)
    assert w.send() == "unavailable" and len(w.provider.outbox) == 1
    assert w.send("transactional", tenant=OTHER) is None  # its own, untouched
    w.later(seconds=1)
    assert w.send() is None


def test_clock_moved_back_during_a_batch_stops_it_and_a_retry_mails_the_rest(w):
    class ClockBackAfterFirst(SandboxProvider):
        def send(self, message):
            sent = super().send(message)
            w.jump(seconds=-5 if len(self.outbox) == 1 else 0)
            return sent

    w.store.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    w.provider, send = ClockBackAfterFirst(), w.make(mode="campaign_batch")
    assert w.run(send) == "unavailable" and len(w.provider.outbox) == 1  # refused, not done with three skipped
    w.jump(seconds=5)
    assert w.run(send) is None
    assert [m["to"][:4] for m in w.provider.outbox] == ["ct_a", "ct_b", "ct_c", "ct_x"]


@pytest.mark.parametrize("ahead", [{"seconds": 61}, {"days": 2}, {"days": 3650}])
def test_clock_that_jumps_ahead_frees_no_window_and_locks_nothing(w, ahead):
    w.cap("budget", 3)  # two campaign mails
    assert w.send() is None
    before = (dict(w.store.send_counts), dict(w.store.recipient_claims))
    w.jump(**ahead)
    assert [w.send(), w.send("transactional", tenant=OTHER)] == ["unavailable"] * 2  # the clock is the host's
    assert before == (w.store.send_counts, w.store.recipient_claims) and len(w.provider.outbox) == 1
    w.jump(**{unit: -n for unit, n in ahead.items()})  # corrected: sends go on, the old count still stands
    assert [w.send(), w.send()] == [None, "EML-007"]


def test_clock_that_gains_in_small_steps_is_noticed_and_a_small_correction_is_not(w):
    assert w.send() is None
    w.jump(seconds=60)
    assert w.send() is None
    w.jump(seconds=1)
    assert w.send() == "unavailable"
    w.jump(seconds=-1)
    w.later(days=400)  # a long run on an honest clock
    assert w.send() is None


@pytest.mark.parametrize("bad", [None, 1766000000, "2026-12-16T10:00:00Z", datetime(2026, 12, 16, 10, 0)])
def test_clock_without_a_time_zone_or_a_time_refuses(w, bad):
    send = w.make()
    w.now = bad
    assert w.run(send) == "unavailable" and w.provider.outbox == [] and w.store.recipient_claims == {}


def test_clock_set_back_and_corrected_does_not_empty_the_window_of_another_scope(w):
    w.cap("budget", 2, OTHER)
    assert w.send() is None
    w.jump(hours=-23)
    assert w.send("transactional", tenant=OTHER) == "unavailable"  # it has no count of its own to compare with
    w.jump(hours=23)
    assert [w.send("transactional", tenant=OTHER) for _ in range(3)] == [None, None, "EML-007"]


def test_the_clock_tolerance_holds_in_both_directions_and_a_refusal_writes_nothing(w):
    assert w.send() is None
    before = (dict(w.store.send_counts), dict(w.store.recipient_claims))
    w.jump(seconds=-61)
    assert w.send("transactional", tenant=OTHER) == "unavailable" and len(w.provider.outbox) == 1
    assert before == (w.store.send_counts, w.store.recipient_claims)
    w.jump(seconds=2)  # 59 s behind; OTHER has no earlier count, so only the tolerance applies
    assert w.send("transactional", tenant=OTHER) is None
    w.jump(seconds=118)  # 59 s ahead
    assert w.send("transactional", tenant=OTHER) is None


def test_known_gap_a_campaign_under_a_new_key_mails_the_first_people_again(w):
    """Not wanted behaviour: to be closed before a real provider is connected (README, send limits)."""
    w.store.allowlists[(T, "tal_test")] = {"ct_a", "ct_b", "ct_c", "ct_x"}
    w.cap("marketingDailyCap", 2)
    assert w.run(w.make(mode="campaign_batch")) == "EML-007"
    w.later(days=1)
    assert w.run(w.make(mode="campaign_batch")) == "EML-007"  # same list and batchId, new idempotency key
    assert [m["to"][:4] for m in w.provider.outbox] == ["ct_a", "ct_b", "ct_a", "ct_b"]


def test_a_refusal_of_the_second_render_gives_the_claim_and_its_day_counts_back(w, monkeypatch):
    from email_connector import gate
    real, seen = gate.outbound_filter, []

    def second_refuses(*args):  # the first filter runs before any claim, the second just before the provider call
        seen.append(None)
        if len(seen) == 2:
            raise gate.ContentRefused("EML-009")
        return real(*args)

    monkeypatch.setattr(gate, "outbound_filter", second_refuses)
    send = w.make()
    assert w.run(send) == "EML-009" and len(seen) == 2
    assert w.provider.outbox == [] and w.store.recipient_claims == {}
    for scope, (_, hits) in w.store.send_counts.items():
        assert len(hits) == (1 if scope[0] == "rate" else 0)  # only the one-second window keeps the call
    w.later(seconds=1)
    assert w.run(send) is None and len(w.provider.outbox) == 1


def test_claimed_at_is_the_clock_reading_the_counts_use(w):
    ticks = iter(START + timedelta(seconds=n) for n in range(10))  # every reading of the clock differs
    execute_send(w.store, w.provider, w.make(), T, "usr_sender", dict(CONFIG, clock=lambda: next(ticks)))
    [claim], [message] = w.store.recipient_claims.values(), w.store.provider_messages.values()
    [(counted, _)] = w.store.send_counts[("day", T, "con_main")][1]
    stamp = datetime.fromtimestamp(counted, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert claim["claimedAt"] == message["claimedAt"] == stamp
