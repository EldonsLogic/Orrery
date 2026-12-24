"""Opt-in and proof of a phone (OPR-015, design sections 5 and 9): whose it is, what they agreed to, and how it ends."""
import hashlib
import logging
import re
import sys
from pathlib import Path

import pytest
from channel_helpers import Rig, by_channel, note
from channels_pg import KEY
from fakes import MemoryInboxStore, MemoryOptInStore, XorBox

import channels
from channels import (CONSENT_VERSIONS, AddressVault, IdentityPeople, PersonRefused, PhoneOptIn, consent_text,
                      load_catalog)
from channels import phone as phone_mod

ROOT = Path(__file__).resolve().parents[4]
A, B = "+966500000001", "+966500000002"
U1, U2, T2 = ("t1", "u1"), ("t1", "u2"), ("t2", "u1")


def fresh(who):
    return ("fresh", *who)


class Phones(Rig):
    def __init__(self, whatsapp=True, **kw):
        super().__init__(whatsapp=whatsapp, **{"tenants": ("t1", "t2"), **kw})
        self.audit = lambda e: self.audit_log.append(e)
        clock = lambda: self.now[0]  # noqa: E731
        self.inbox_store = MemoryInboxStore(clock)
        self.store = MemoryOptInStore(self.consent, self.bindings, self.inbox_store, AddressVault(XorBox(), KEY), clock)
        self.phones = PhoneOptIn(self.people, self.store, self.svc, lambda e: self.audit(e), clock, link_age=90 * 86400)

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
                        (r.phones.confirm, o.opt_in_id, r.code()), (r.phones.withdraw, "whatsapp")):
        for nobody in (None, ("t1", "stranger"), ("t9", "u1"), "u1"):
            refused("signed_out", call, nobody, *args)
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


@pytest.mark.parametrize("code", ["12345", "1234567", "12345a", "١٢٣٤٥٦", 123456, None, "123456\n"])
def test_something_that_is_no_code_is_no_try(code):
    r = Phones()
    o = r.ask()
    refused("code_wrong", r.phones.confirm, U1, o.opt_in_id, code)
    assert next(iter(r.store.rows.values()))["tries"] == 0


@pytest.mark.parametrize("phone", ["0500000001", "966500000001", "+0500000001", "+96650 000 0001", "+966500000001\n",
                                   "+٩٦٦٥٠٠٠٠٠٠٠١", "", None, 966500000001, "+1234567890123456"])
def test_a_number_that_is_not_complete_is_named_and_costs_nothing(phone):
    r = Phones()
    o = r.phones.offer(U1, "en")
    refused("phone_format", r.phones.send_code, fresh(U1), o.opt_in_id, phone, "en")
    r.phones.send_code(fresh(U1), o.opt_in_id, A, "en")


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
    refused("too_many_codes", r.phones.send_code, fresh(U1), o.opt_in_id, B, "en")


# --- a channel that is off, full or broken ----------------------------------------------------------------------------
@pytest.mark.parametrize("off", [{"whatsapp": False}, {"cleared": False}])
def test_a_company_without_the_channel_is_offered_nothing(off):
    r = Phones(**off)
    refused("not_offered", r.phones.offer, U1, "en")
    assert r.store.rows == {}
    r.store.start(channels.Person("t1", "u1", 1), "o-1", "whatsapp", "consent-v1", "en")
    refused("code_not_sent", r.phones.send_code, fresh(U1), "o-1", A, "en")
    assert r.wa.sent == []


def test_a_code_obeys_the_budget_and_one_opt_in_sends_one():
    r = Phones(budget=1)
    r.ask()
    o = r.phones.offer(U2, "en")
    refused("code_not_sent", r.phones.send_code, fresh(U2), o.opt_in_id, B, "en")
    assert len(r.wa.sent) == 1
    d = r.svc.send_code("t1", "u1", next(iter(r.store.rows)), A, "111111", "en", 10)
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
    assert r.svc.send_code(**args).status == "refused" and r.wa.sent == []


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
    refused("code_closed", r.phones.confirm, T2, o.opt_in_id, r.code())
    with pytest.raises(ValueError):
        r.phones.stop("STOP")
    r.link()  # a new agreement by the person themselves
    assert r.send(event_id="evt-9").status == "sent"


def test_the_messaging_connector_knows_the_words_of_the_consent_text():
    sys.path.insert(0, str(ROOT / "connectors" / "messaging"))
    try:
        from messaging_connector.sanitise import sanitise
    finally:
        sys.path.pop(0)
    for word in ("STOP", "stop.", "ايقاف", "إيقاف"):
        assert "opt_out_keyword" in sanitise(word, 4096)[1], word


@pytest.mark.parametrize("step", ["claim", "reserve", "attempt"])
@pytest.mark.parametrize("end", ["withdraw", "stop", "leave", "member"])
def test_an_end_that_comes_while_a_reminder_is_on_its_way_out_wins(step, end):
    """The reminder has passed every check when the person ends it, a moment before the send."""
    r = Phones()
    r.link()
    sent, spent = len(r.wa.sent), dict(r.budget.used)

    def end_now():
        {"withdraw": lambda: r.phones.withdraw(U1, "whatsapp"), "stop": lambda: r.phones.stop(A),
         "leave": lambda: r.phones.leave("t1", "u1"), "member": lambda: r.people.versions.pop(U1)}[end]()

    if step == "attempt":
        r.svc._audit = lambda e: (r.audit_log.append(e), e["outcome"] == "attempt" and end_now())[0]
    else:
        port, name = (r.claims, "claim") if step == "claim" else (r.budget, "reserve")
        real = getattr(port, name)
        setattr(port, name, lambda *a: (end_now(), real(*a))[1])
    d = r.send(event_id="evt-7")
    assert d.reason == ("no_binding" if end == "member" else "consent_revoked") and len(r.wa.sent) == sent
    assert r.budget.used == spent and not r.claims.is_claimed("t1", "evt-7", "u1", "whatsapp")
    assert [e["outcome"] for e in r.audit_log if e.get("event_id") == "evt-7" and e["channel"] == "whatsapp"] == [
        "attempt", d.reason]


def test_a_reminder_never_goes_to_a_number_that_was_replaced_a_moment_ago():
    r = Phones()
    r.link()
    real = r.claims.claim
    r.claims.claim = lambda *a: (r.bindings.bind("t1", "u1", "whatsapp", B, r.now[0]), real(*a))[1]
    assert r.send().reason == "no_binding" and all(m.template_id == "phone_code" for m in r.wa.sent)


# --- a leaver, with the real identity service --------------------------------------------------------------------------
@pytest.fixture
def world():
    here = ROOT / "services" / "control-plane"
    sys.path.insert(0, str(here))
    try:
        from identity import (AuditLog, IdentityService, InMemoryRepository, Membership, MembershipStatus, Person, Realm,
                              RealmConfig, RoleInfo, TenantState, TestOnlyHmacSha256Signer)
    finally:
        sys.path.remove(str(here))

    class Roles:
        def roles_for(self, tenant_id, person_id):
            return (RoleInfo("sales", functions=frozenset({"sales"})),)

        def permissions_for(self, tenant_id, person_id):
            return frozenset()

    r, repo = Phones(), InMemoryRepository()
    r.now[0] = 1_900_000_000
    cfg = [RealmConfig(realm, f"https://{realm.value}.example.test", realm.value, TestOnlyHmacSha256Signer(k * 32, "k"))
           for realm, k in ((Realm.CUSTOMER, b"c"), (Realm.STAFF, b"s"))]
    idn = IdentityService(repo=repo, customer=cfg[0], staff=cfg[1], roles=Roles(), audit=AuditLog(),
                          clock=lambda: int(r.now[0]))
    for t in ("t1", "t2"):
        repo.put_tenant(TenantState(t))
    repo.put_person(Person("u1", "One", mfa_enrolled=True))
    repo.put_membership(Membership("u1", "t1"))
    people = IdentityPeople(idn)
    r.people = r.svc._people = r.phones._people = people

    def sign_in(tenant="t1", mfa=True, ago=0):
        token = idn.issue_customer_token("u1", tenant, mfa_satisfied=mfa, auth_time=int(r.now[0]) - ago).access_token
        return idn.verify_customer_token(token, tenant)

    def join():
        repo.put_membership(Membership("u1", "t1", session_version=idn.next_session_version("u1", "t1")))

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
    r.idn.remove_membership("u1", "t1")
    assert r.send(event_id="e-2").reason == "no_binding"
    refused("signed_out", r.phones.offer, claims, "en")
    r.join()
    assert r.send(event_id="e-3").reason == "no_binding"
    refused("signed_out", r.phones.offer, claims, "en")  # the old session stays dead
    link(r, r.sign_in())
    assert r.send(event_id="e-4").status == "sent"


@pytest.mark.parametrize("end", ["suspend_membership", "suspend_tenant", "end_person_sessions", "disable"])
def test_whatever_ends_every_session_of_a_person_ends_their_link(world, end):
    r = world
    link(r, r.sign_in())
    if end == "disable":
        r.repo.put_person(__import__("dataclasses").replace(r.repo.get_person("u1"), active=False))
    else:
        getattr(r.idn, end)(*{"suspend_membership": ("u1", "t1"), "suspend_tenant": ("t1",)}.get(end, ("u1",)))
    assert r.send().reason == "no_binding"


def test_the_number_of_a_leaver_goes_to_the_person_who_has_the_phone_now(world):
    r = world
    r.repo.put_membership(r.Membership("u1", "t2"))
    link(r, r.sign_in())
    o, there = r.phones.offer(r.sign_in("t2"), "en"), r.sign_in("t2")
    r.phones.send_code(there, o.opt_in_id, A, "en")
    refused("phone_taken", r.phones.confirm, there, o.opt_in_id, r.code())  # still a member of the first company
    assert r.bindings.get("t1", "u1", "whatsapp").address == A
    r.idn.remove_membership("u1", "t1")
    r.phones.confirm(there, o.opt_in_id, r.code())
    assert r.bindings.get("t2", "u1", "whatsapp").address == A and r.bindings.get("t1", "u1", "whatsapp") is None
    assert r.rows() == ["linked", "confirm_taken", "membership_ended", "linked"]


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
        r.people.member_version("t1", "u1")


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
