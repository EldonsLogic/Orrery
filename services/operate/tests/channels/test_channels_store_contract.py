"""One set of tests for the stores behind the channel ports: the in-memory doubles that the other tests use, and the
PostgreSQL ones (OPR-015, ADR-0151). What differs here would make the other tests prove nothing."""
import os
from concurrent.futures import ThreadPoolExecutor

import channels_pg
import pytest
from fakes import (MemoryBindingStore, MemoryBudgetStore, MemoryClaimStore, MemoryConsentStore, MemoryInboxStore,
                   MemoryOptInStore, MemorySendGuards, MemoryTenantSettings, XorBox)

from channels import AddressVault, ChannelStores, Person

NOW = 1_798_000_000.0  # 2026-12-23 04:26:40 UTC
A, B = "+966500000001", "+966500000002"
P1, P2, OTHER = Person("t1", "u1", 1), Person("t1", "u2", 1), Person("t2", "u1", 1)
DAY = 86400


class World:
    """The stores, a clock that the test moves, and the settings that an administrator writes."""

    def __init__(self, stores, clock, setting, platform):
        self.s, self.clock, self.setting, self.platform = stores, clock, setting, platform

    def coded(self, person=P1, phone=A, code="123456", oid=None, channel="whatsapp", **kw):
        oid = oid or f"o-{person.tenant_id}-{person.user_id}-{self.clock[0]}"
        self.s.opt_ins.start(person, oid, channel, "consent-v1", "ar")
        args = {"valid": 600, "offer_age": 3600, "per_person": 5, "per_number": 3, **kw}
        return oid, self.s.opt_ins.set_code(person, oid, channel, phone, code, **args)

    def confirm(self, oid, person=P1, code="123456", consent_id=None, tries=5, link_age=90 * DAY):
        return self.s.opt_ins.confirm(person, oid, code, consent_id or f"c-{oid}", "notifications", tries=tries,
                                      link_age=link_age)

    def link(self, person=P1, phone=A):
        oid, answer = self.coded(person, phone)
        assert answer == "ok" and self.confirm(oid, person) == "ok"

    def consent(self, person=P1, channel="whatsapp"):
        return self.s.consent.latest(person.tenant_id, person.user_id, channel, "notifications")

    def binding(self, person=P1, channel="whatsapp"):
        return self.s.bindings.get(person.tenant_id, person.user_id, channel)


@pytest.fixture(scope="module")
def pg():
    why = channels_pg.missing()
    if why:
        if os.environ.get("REQUIRE_PG_TESTS") == "1":
            pytest.fail(why)
        pytest.skip(why)
    db = channels_pg.PgDatabase()
    yield db
    db.drop()


@pytest.fixture(params=["memory", "postgres"])
def w(request):
    clock = [NOW]
    now = lambda: clock[0]  # noqa: E731
    if request.param == "postgres":
        db = request.getfixturevalue("pg")
        db.empty()
        stores = db.stores(now)

        def setting(tenant, cleared=False, push=False, units=0):
            db.admin("INSERT INTO channels.tenant_setting VALUES ($1, $2, $3, $4)", tenant, cleared, push, units)

        def platform(hosts, seconds):
            db.admin("INSERT INTO channels.push_host SELECT unnest($1::text[])", hosts)
            db.admin("INSERT INTO channels.send_limit VALUES ('push', $1)", seconds)

        yield World(stores, clock, setting, platform)
        stores.guards._db.close()
        return
    consent, bindings, inbox = MemoryConsentStore(), MemoryBindingStore(), MemoryInboxStore(now)
    settings, budget, guards = MemoryTenantSettings(), MemoryBudgetStore(clock=now), MemorySendGuards([])
    opt_ins = MemoryOptInStore(consent, bindings, inbox, AddressVault(XorBox(), channels_pg.KEY), now)

    def setting(tenant, cleared=False, push=False, units=0):
        settings._cleared |= {tenant} if cleared else set()
        settings._push |= {tenant} if push else set()
        budget.limits[tenant] = units

    def platform(hosts, seconds):
        guards.hosts, guards.seconds = hosts, seconds

    yield World(ChannelStores(consent, bindings, settings, MemoryClaimStore(), budget, guards, opt_ins, inbox),
                clock, setting, platform)


# --- settings ---------------------------------------------------------------------------------------------------------
def test_settings_are_off_until_somebody_switches_them_on_for_that_company(w):
    w.setting("t1", cleared=True)
    w.setting("t2", push=True)
    assert [(w.s.settings.whatsapp_cleared(t), w.s.settings.push_enabled(t)) for t in ("t1", "t2", "t3")] == [
        (True, False), (False, True), (False, False)]


def test_platform_guards_are_read_as_stored(w):
    w.platform(["b.example.test", "a.example.test"], 4.5)
    assert sorted(w.s.guards.push_hosts()) == ["a.example.test", "b.example.test"]
    assert w.s.guards.send_seconds("push") == 4.5


# --- claims -----------------------------------------------------------------------------------------------------------
def test_only_the_first_attempt_gets_a_claim_and_its_own_repeat_gets_it_again(w):
    key = ("t1", "e1", "u1", "push")
    assert not w.s.claims.is_claimed(*key)
    assert w.s.claims.claim(*key, "try-1") is True and w.s.claims.claim(*key, "try-1") is True
    assert w.s.claims.claim(*key, "try-2") is False and w.s.claims.is_claimed(*key) is True
    for other in (("t2", "e1", "u1", "push"), ("t1", "e2", "u1", "push"), ("t1", "e1", "u2", "push"),
                  ("t1", "e1", "u1", "whatsapp")):
        assert not w.s.claims.is_claimed(*other) and w.s.claims.claim(*other, "try-3") is True


def test_a_release_frees_its_own_claim_only_also_when_repeated(w):
    key = ("t1", "e1", "u1", "push")
    w.s.claims.claim(*key, "try-1")
    w.s.claims.release(*key, "try-2")
    assert w.s.claims.is_claimed(*key)
    w.s.claims.release(*key, "try-1")
    assert not w.s.claims.is_claimed(*key) and w.s.claims.claim(*key, "try-2") is True
    w.s.claims.release(*key, "try-1")  # the first release again, late: the claim is another attempt's now
    assert w.s.claims.is_claimed(*key) and w.s.claims.claim(*key, "try-3") is False


def test_a_claim_that_lands_after_its_release_holds_nothing(w):
    key = ("t1", "e1", "u1", "push")
    w.s.claims.release(*key, "try-1")
    assert w.s.claims.claim(*key, "try-1") is False and not w.s.claims.is_claimed(*key)
    assert w.s.claims.claim(*key, "try-2") is True


def test_parallel_claims_of_one_event_give_it_to_one(w):
    with ThreadPoolExecutor(8) as pool:
        for event in range(5):
            got = list(pool.map(lambda i: w.s.claims.claim("t1", f"e{event}", "u1", "push", f"try-{i}"), range(8)))
            assert sorted(got) == [False] * 7 + [True]


# --- budget -----------------------------------------------------------------------------------------------------------
def fits(w, attempt, units=1, tenant="t1"):
    return w.s.spend.reserve(tenant, attempt, units)


def test_a_company_without_a_budget_spends_nothing(w):
    assert fits(w, "a") is False


def test_the_budget_edge_and_a_release(w):
    w.setting("t1", units=2)
    w.setting("t2", units=1)
    assert [fits(w, "a"), fits(w, "a"), fits(w, "b"), fits(w, "c")] == [True, True, True, False]
    assert fits(w, "a", tenant="t2") is True and fits(w, "b", tenant="t2") is False
    w.s.spend.release("t1", "a")
    w.s.spend.release("t1", "a")
    assert [fits(w, "a"), fits(w, "d"), fits(w, "e")] == [False, True, False]  # one place came back, not two


def test_a_reservation_that_lands_after_its_release_reserves_nothing(w):
    w.setting("t1", units=1)
    w.s.spend.release("t1", "a")
    assert fits(w, "a") is False and fits(w, "b") is True


def test_a_charge_is_added_once_without_a_limit_and_needs_its_reservation(w):
    w.setting("t1", units=4)
    assert fits(w, "a")
    w.s.spend.charge("t1", "a", 2)
    w.s.spend.charge("t1", "a", 2)
    assert fits(w, "b") is True and fits(w, "c") is False  # 1 + 2 + 1
    for tenant, attempt, units in (("t1", "zz", 1), ("t2", "a", 2), ("t1", "a", 3)):
        with pytest.raises(Exception):
            w.s.spend.charge(tenant, attempt, units)
    w.s.spend.charge("t1", "b", 50)
    w.s.spend.release("t1", "a")
    assert fits(w, "d") is False


def test_a_new_month_starts_at_zero_and_a_unit_goes_back_to_its_own_month(w):
    w.setting("t1", units=1)
    assert fits(w, "dec") and not fits(w, "dec-2")
    w.clock[0] = NOW + 10 * DAY  # January
    assert fits(w, "jan") is True
    w.s.spend.release("t1", "dec")
    assert fits(w, "jan-2") is False  # January is still full
    w.clock[0] = NOW
    assert fits(w, "dec-3") is True


def test_parallel_sends_at_the_edge_pass_only_what_is_left(w):
    w.setting("t1", units=3)
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(lambda i: fits(w, f"a{i}"), range(8))) == 3


# --- opt-in, consent and link -----------------------------------------------------------------------------------------
def test_the_right_code_writes_consent_and_link_together_and_once(w):
    oid, answer = w.coded()
    assert answer == "ok" and w.consent() is None and w.binding() is None
    w.clock[0] += 60
    assert w.confirm(oid) == "ok"
    c, b = w.consent(), w.binding()
    assert (c.consent_id, c.tenant_id, c.user_id, c.channel, c.purpose, c.granted_at, c.granted_by, c.text_version,
            c.language, c.revoked_at) == (f"c-{oid}", "t1", "u1", "whatsapp", "notifications", NOW + 60, "u1",
                                          "consent-v1", "ar", None)
    assert (b.address, b.verified_at, b.active, b.member_version) == (A, NOW + 60, True, 1)
    assert w.confirm(oid) == "ok"  # the same call again, after a lost answer
    assert w.confirm(oid, consent_id="another-call") == "gone"  # the code is spent


@pytest.mark.parametrize("person", [P2, OTHER])
def test_nobody_else_can_use_an_opt_in(w, person):
    oid, _ = w.coded()
    assert w.confirm(oid, person) == "gone"
    assert w.s.opt_ins.set_code(person, oid, "whatsapp", B, "1", valid=1, offer_age=9, per_person=5, per_number=3) == "gone"
    assert w.s.opt_ins.holder(person, oid) is None
    assert w.binding(person) is None and w.consent(person) is None and w.confirm(oid) == "ok"


def test_wrong_codes_run_out(w):
    oid, _ = w.coded()
    assert [w.confirm(oid, code="000000", tries=3) for _ in range(4)] == ["wrong"] * 3 + ["gone"]
    assert w.confirm(oid, tries=3) == "gone" and w.binding() is None and w.consent() is None


def test_a_code_and_an_offer_end_with_their_time(w):
    oid, _ = w.coded()
    w.clock[0] += 600
    assert w.confirm(oid) == "gone" and w.binding() is None
    w.s.opt_ins.start(P1, "old", "whatsapp", "consent-v1", "en")
    w.clock[0] += 3601
    assert w.s.opt_ins.set_code(P1, "old", "whatsapp", A, "1", valid=600, offer_age=3600, per_person=5,
                                per_number=3) == "gone"


def test_one_opt_in_has_one_code(w):
    oid, _ = w.coded()
    assert w.coded(oid=oid)[1] == "ok"  # the same call again
    assert w.coded(oid=oid, code="654321")[1] == "gone" and w.confirm(oid, code="654321") == "wrong"


def test_codes_of_a_day_are_limited_per_person_and_per_number_across_companies(w):
    assert [w.coded(p, A, oid=f"n{i}")[1] for i, p in enumerate((P1, P2, OTHER, OTHER))] == ["ok"] * 3 + ["limited"]
    assert w.coded(OTHER, B, oid="n9")[1] == "ok"
    assert [w.coded(P1, f"+96650000001{i}", oid=f"p{i}", per_person=3)[1] for i in range(3)] == ["ok", "ok", "limited"]
    w.clock[0] += DAY + 1
    assert w.coded(P1, A, oid="next-day", per_person=3)[1] == "ok"


def test_a_number_belongs_to_one_person_in_the_whole_region(w):
    w.link(P1, A)
    for person in (P2, OTHER):
        oid, _ = w.coded(person, A)
        assert w.confirm(oid, person) == "taken" and w.binding(person) is None and w.consent(person) is None
        assert w.s.opt_ins.holder(person, oid) == P1
    assert w.binding().address == A
    w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn")
    assert w.confirm(oid, OTHER) == "ok" and w.binding(OTHER).address == A


def test_an_expired_link_no_longer_keeps_its_number(w):
    w.link(P1, A)
    w.clock[0] += 91 * DAY
    oid, _ = w.coded(OTHER, A)
    assert w.confirm(oid, OTHER) == "ok" and w.binding() is None


def test_linking_again_replaces_the_number_and_adds_a_consent(w):
    w.link(P1, A)
    first = w.consent().consent_id
    w.clock[0] += 5
    w.link(P1, B)
    assert w.binding().address == B and w.consent().consent_id != first
    w.link(P2, A)  # the old number is free


def test_a_withdrawal_ends_consent_link_and_open_codes_of_that_channel(w):
    w.link(P1, A)
    w.link(OTHER, B)
    w.clock[0] += 5
    oid, _ = w.coded(P1, B)
    w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn")
    assert w.consent().revoked_at == NOW + 5 and w.binding() is None and w.confirm(oid) == "gone"
    assert w.binding(OTHER).address == B and w.consent(OTHER).revoked_at is None
    w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn")  # a repeat changes nothing


def test_a_stop_ends_whatever_the_number_has_and_says_whose_it_was(w):
    w.link(P1, A)
    w.link(P2, B)
    oid, _ = w.coded(OTHER, A)
    assert w.s.opt_ins.stop("whatsapp", A) == [("t1", "u1")]
    assert w.consent().revoked_at == NOW and w.binding() is None and w.confirm(oid, OTHER) == "gone"
    assert w.binding(P2).address == B and w.consent(P2).revoked_at is None
    assert w.s.opt_ins.stop("whatsapp", A) == [] == w.s.opt_ins.stop("whatsapp", "+966599999999")


def test_the_end_of_a_membership_ends_everything_of_that_person_there(w):
    w.link(P1, A)
    w.s.inbox.put("t1", "u1", "e1", "report_ready", 1, "h1", 60)
    w.s.inbox.put("t2", "u1", "e1", "report_ready", 1, "h2", 60)
    w.s.opt_ins.close("t1", "u1", None, "membership_ended")
    assert w.binding() is None and w.consent().revoked_at == NOW and w.s.inbox.items(P1, 9) == []
    assert w.s.inbox.open(P1, "h1") == ("unknown", None) and len(w.s.inbox.items(OTHER, 9)) == 1


def test_the_sweep_ends_what_is_past_its_age_and_nothing_else(w):
    w.link(P1, A)
    w.clock[0] += 80 * DAY
    w.link(P2, B)
    w.s.inbox.put("t1", "u1", "e1", "report_ready", 1, "h1", 60)
    w.clock[0] += 11 * DAY
    late, _ = w.coded(OTHER, A)
    w.s.opt_ins.sweep(opt_in_age=2 * DAY, link_kept=7 * DAY, link_age=90 * DAY)
    assert w.binding() is None and w.binding(P2).address == B and w.confirm(late, OTHER) == "ok"
    assert w.s.inbox.open(P1, "h1") == ("unknown", None) and len(w.s.inbox.items(P1, 9)) == 1


# --- inbox ------------------------------------------------------------------------------------------------------------
def test_a_link_opens_once_for_its_own_person(w):
    w.s.inbox.put("t1", "u1", "e1", "approval_waiting", 3, "h1", 60)
    for person in (P2, OTHER):
        assert w.s.inbox.open(person, "h1") == ("unknown", None) and w.s.inbox.items(person, 9) == []
    w.clock[0] += 5
    status, item = w.s.inbox.open(P1, "h1")
    assert (status, item.event_id, item.kind, item.count, item.created_at, item.opened_at) == (
        "ok", "e1", "approval_waiting", 3, NOW, NOW + 5)
    assert w.s.inbox.open(P1, "h1") == ("used", None) and w.s.inbox.items(P1, 9) == [item]


def test_a_link_ends_with_its_time_and_a_repeated_event_keeps_one_item(w):
    w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, "h1", 60)
    w.clock[0] += 60
    assert w.s.inbox.open(P1, "h1") == ("expired", None)
    w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, "h2", 60)
    w.s.inbox.put("t1", "u1", "e2", "run_failed", 1, "h3", 60)
    assert [i.event_id for i in w.s.inbox.items(P1, 9)] == ["e2", "e1"] and len(w.s.inbox.items(P1, 1)) == 1
    assert w.s.inbox.open(P1, "h2")[1].event_id == "e1"


def test_parallel_openings_of_one_link_open_it_once(w):
    w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, "h1", 60)
    with ThreadPoolExecutor(6) as pool:
        assert sorted(s for s, _ in pool.map(lambda _: w.s.inbox.open(P1, "h1"), range(6))) == ["ok"] + ["used"] * 5
