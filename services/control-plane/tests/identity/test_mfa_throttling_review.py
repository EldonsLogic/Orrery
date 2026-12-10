"""SEC-026 round-2 review fixes (PR #582): key hygiene (M1), nothing reset by a denied
sign-in (M2), fail-closed, boundary, N3-enrolment and audit tests (M3), Lows L1 and L2."""

from dataclasses import replace

import pytest

from identity import IdentityError, Realm, StaffIdentity, TenantState, TenantStatus
from identity.mfa import InMemoryFactorRepository, MfaService, totp
from mfa_helpers import FAST, MfaWorld


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


class Spy(InMemoryFactorRepository):
    """Records every throttle-store call as (method, key prefix)."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def _log(self, name, key):
        self.calls.append((name, key.split(":")[0]))

    def begin_attempt(self, key, *a):
        self._log("begin_attempt", key)
        return super().begin_attempt(key, *a)

    def begin_backoff(self, key, *a):
        self._log("begin_backoff", key)
        return super().begin_backoff(key, *a)

    def source_proven(self, key, *a):
        self._log("source_proven", key)
        return super().source_proven(key, *a)


class Failing(InMemoryFactorRepository):
    """Raises from one named store method once `fail_on` is set."""

    fail_on = None

    def __getattribute__(self, name):
        if name == object.__getattribute__(self, "fail_on"):
            def boom(*a, **k):
                raise RuntimeError("store down")
            return boom
        return object.__getattribute__(self, name)


@pytest.fixture
def m(w):
    return MfaWorld(w)


def enrolled(m, pid="p-clerk"):
    fid, _ = m.enrol_customer(pid)
    m.w.clock.advance(totp.PERIOD)
    return fid, m.passwords.set("customer", pid)


def sign_in(m, pw, c, source, sid="p-clerk", tenant="t-a"):
    return m.svc.sign_in(Realm.CUSTOMER, sid, pw, c, tenant_id=tenant, source=source)


def spray(m, n=4):
    for i in range(n):
        code(lambda: sign_in(m, "bad", None, f"bot-{i}"))
    assert code(lambda: sign_in(m, "bad", None, "bot-last")) == "IDN-061"


def issued(w):
    return [e for e in w.audit.events() if e.action == "token.issue" and e.decision == "allow"]


# -- M1: blank, padded and control-character ids; unambiguous keys -------------------
BAD_TEXT = (" ", "\t", " gw-1", "gw-1 ", "gw\n1", "gw\x001", "gw\x7f1", "​gw")


@pytest.mark.parametrize("bad", BAD_TEXT)
def test_blank_padded_or_control_ids_are_refused_before_any_counter(w, bad):
    m = MfaWorld(w, Spy())
    _, pw = enrolled(m)
    claims = m.w.claims("p-clerk", mfa=False)
    m.factors.calls.clear()
    assert code(lambda: sign_in(m, pw, None, bad)) == "IDN-060"
    assert code(lambda: sign_in(m, pw, None, "gw-1", sid=bad)) == "IDN-060"
    assert code(lambda: sign_in(m, pw, None, "gw-1", tenant=bad)) == "IDN-060"
    assert code(lambda: m.svc.begin_staff_bootstrap("s-9", "t", source=bad)) == "IDN-060"
    assert code(lambda: m.svc.begin_staff_bootstrap(bad, "t", source="gw-1")) == "IDN-060"
    assert code(lambda: m.svc.begin_totp_enrolment(claims, password=pw, source=bad)) in (
        "IDN-060", "IDN-013")
    assert m.factors.calls == []


def test_a_colon_in_subject_or_source_cannot_share_a_key(m):
    a = (Realm.CUSTOMER, "alice", "gw:1.2.3.4")
    b = (Realm.CUSTOMER, "alice:gw", "1.2.3.4")
    assert MfaService._source_key(*a) != MfaService._source_key(*b)
    assert MfaService._proof_key(*a) != MfaService._proof_key(*b)
    for _ in range(6):
        code(lambda: sign_in(m, "bad", None, "gw:1.2.3.4", sid="alice"))
    assert code(lambda: sign_in(m, "bad", None, "gw:1.2.3.4", sid="alice")) == "IDN-061"
    assert code(lambda: sign_in(m, "bad", None, "1.2.3.4", sid="alice:gw")) == "IDN-060"


def test_ipv6_and_prefixed_sources_are_accepted(m):
    fid, pw = enrolled(m)
    sign_in(m, pw, m.code(fid), "gw:2001:db8::1")


# -- M2: a sign-in that will be denied clears nothing and proves nothing --------------
@pytest.mark.parametrize("deny", ["mfa_for_all", "not_a_member"])
def test_denied_no_factor_sign_in_resets_no_counter(m, deny):
    pw = m.passwords.set("customer", "p-clerk")
    tenant = "t-a"
    if deny == "mfa_for_all":
        m.w.repo.put_tenant(TenantState("t-a", mfa_for_all=True))
    else:
        tenant = "t-b"
    for _ in range(2):
        assert code(lambda: sign_in(m, "bad", None, "s1", tenant=tenant)) == "IDN-060"
    before = {k: r.count for k, r in m.factors._attempts.items()}
    want = "IDN-013" if deny == "mfa_for_all" else "IDN-009"
    assert code(lambda: sign_in(m, pw, None, "s1", tenant=tenant)) == want
    after = {k: r.count for k, r in m.factors._attempts.items()}
    assert all(after.get(k, 0) > n for k, n in before.items() if not k.startswith("pad:"))
    assert after["customer:p-clerk"] == 1  # the verified password counted, not cleared
    assert m.factors._proven == {}
    assert issued(m.w) == []


def test_denied_staff_sign_in_without_a_factor_resets_no_counter(m):
    m.w.repo.put_staff(StaffIdentity("s-2", "Two"))
    pw = m.passwords.set("staff", "s-2")
    for want in ("IDN-013", "IDN-013"):
        assert code(lambda: m.svc.sign_in(Realm.STAFF, "s-2", pw, None, source="s1")) == want
    assert m.factors._attempts["staff:s-2"].count == 2
    assert m.factors._proven == {}


def test_policy_denial_does_not_burn_the_code(m):
    fid, pw = enrolled(m)
    c = m.code(fid)
    m.w.repo.put_tenant(replace(m.w.repo.get_tenant("t-a"), status=TenantStatus.SUSPENDED))
    assert code(lambda: sign_in(m, pw, c, "s1")) == "IDN-011"
    m.w.repo.put_tenant(TenantState("t-a"))
    sign_in(m, pw, c, "s1")  # the same code still works: it was not consumed


# -- M3 (1): every throttle or reset store failure denies with IDN-064, no token ------
@pytest.mark.parametrize("method", ["source_proven", "begin_backoff", "begin_attempt",
                                    "clear_attempts"])
def test_throttle_store_failure_fails_closed(w, method):
    m = MfaWorld(w, Failing())
    fid, pw = enrolled(m)
    before = len(issued(w))
    m.factors.fail_on = method
    assert code(lambda: sign_in(m, pw, m.code(fid), "s1")) == "IDN-064"
    assert len(issued(w)) == before


def test_gateway_throttle_failure_fails_closed(m):
    fid, pw = enrolled(m)
    m.svc.sources = type("Down", (), {"allow": lambda *a: 1 / 0})()
    assert code(lambda: sign_in(m, pw, m.code(fid), "s1")) == "IDN-064"
    m.svc.sources = type("Odd", (), {"allow": lambda *a: "yes"})()
    assert code(lambda: sign_in(m, pw, m.code(fid), "s1")) == "IDN-061"


def test_remember_source_failure_keeps_the_sign_in_and_is_audited_platform_only(w):
    m = MfaWorld(w, Failing())
    fid, pw = enrolled(m)
    m.factors.fail_on = "remember_source"
    assert sign_in(m, pw, m.code(fid), "s1").access_token
    ev = [e for e in w.audit.events() if e.action == "mfa.remember_source"]
    assert [(e.decision, e.code, e.tenant, e.subject) for e in ev] == [
        ("deny", "IDN-064", None, "p-clerk")]
    assert "s1" not in repr(ev)
    assert m.factors._proven == {}


# -- M3 (2): exact boundaries ---------------------------------------------------------
@pytest.mark.parametrize("gap,want", [(FAST.attempt_window - 1, "IDN-061"),
                                      (FAST.attempt_window, "IDN-060")])
def test_attempt_window_boundary(m, gap, want):
    for _ in range(FAST.max_attempts):
        assert code(lambda: sign_in(m, "bad", None, "nat")) == "IDN-060"
    m.w.clock.advance(gap)
    assert code(lambda: sign_in(m, "bad", None, "nat")) == want


def test_lockout_boundary(m):
    fid, pw = enrolled(m)
    for _ in range(FAST.max_attempts + 1):
        code(lambda: sign_in(m, "bad", None, "nat"))  # the last one locks the pair
    m.w.clock.advance(FAST.lockout - 1)
    assert code(lambda: sign_in(m, pw, m.code(fid), "nat")) == "IDN-061"
    m.w.clock.advance(1)
    sign_in(m, pw, m.code(fid), "nat")


def test_back_off_never_exceeds_the_cap(m):
    m.svc.cfg = replace(FAST, backoff_free=1, backoff_base=1, backoff_cap=4)
    for i in range(4):  # delays 0, 1, 2, 4
        code(lambda: sign_in(m, "bad", None, f"warm-{i}"))
        m.w.clock.advance(2 ** i)
    for i in range(6):  # each further delay is capped at exactly 4 s
        assert code(lambda: sign_in(m, "bad", None, f"b-{i}")) == "IDN-060"
        m.w.clock.advance(3)
        assert code(lambda: sign_in(m, "bad", None, f"c-{i}")) == "IDN-061"
        m.w.clock.advance(1)


def test_proven_source_ttl_boundary(m):
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600,
                        proven_source_ttl=1000)
    fid, pw = enrolled(m)
    t0 = m.w.clock()
    sign_in(m, pw, m.code(fid), "laptop")
    spray(m)
    m.w.clock.t = t0 + 999
    assert code(lambda: sign_in(m, pw, None, "laptop")) == "IDN-060"  # proven: past the gate
    m.w.clock.t = t0 + 1000
    assert code(lambda: sign_in(m, pw, None, "laptop")) == "IDN-061"  # expired: backing off


# -- M3 (3): N3 for enrolment password re-entry against a locked account ---------------
def test_enrolment_re_entry_on_a_locked_account_answers_alike(w):
    m = MfaWorld(w, Spy())
    pw = m.passwords.set("customer", "p-clerk")
    for i in range(FAST.max_attempts + 1):  # verified password, no factor: counts the account
        assert code(lambda: sign_in(m, pw, "000000", f"lk-{i}")) == "IDN-060"
    assert m.factors._attempts["customer:p-clerk"].locked > m.w.clock()
    claims = m.w.claims("p-clerk", mfa=False)
    m.w.clock.advance(400)
    traces = []
    for n, p in enumerate((pw, "nope")):
        m.factors.calls.clear()
        assert code(lambda: m.svc.begin_totp_enrolment(claims, password=p,
                                                       source=f"e-{n}")) == "IDN-060"
        traces.append([k for _, k in m.factors.calls])
    assert traces == [["ok", "pwall", "pw", "customer"], ["ok", "pwall", "pw", "pad"]]
    m.w.clock.advance(FAST.lockout)
    claims = m.w.claims("p-clerk", mfa=False)
    m.w.clock.advance(400)
    assert m.svc.begin_totp_enrolment(claims, password=pw, source="e-2").factor_id


# -- M3 (4): throttle denials are audited without secrets ------------------------------
def test_throttle_denials_are_audited_without_secrets(m):
    m.svc.cfg = replace(FAST, backoff_free=6, backoff_cap=3600, backoff_base=3600)
    fid, pw = enrolled(m)
    good = m.code(fid)
    src = "src-7f3a9"
    for _ in range(6):
        code(lambda: sign_in(m, "wrong-pw-guess", "123456", src))
    code(lambda: sign_in(m, pw, good, src))                  # source locked
    spray(m)                                                 # back-off
    code(lambda: sign_in(m, pw, "654321", "lane-src-77"))    # code lane
    events = [e for e in m.w.audit.events() if e.action == "mfa.signin"]
    assert {"IDN-060", "IDN-061"} <= {e.code for e in events if e.decision == "deny"}
    text = repr(m.w.audit.events())
    for secret in (pw, good, "wrong-pw-guess", "123456", "654321", src, "lane-src-77"):
        assert secret not in text


# -- Lows ---------------------------------------------------------------------------
def test_retention_must_outlive_the_back_off_cap(m):
    with pytest.raises(IdentityError):
        MfaService(idn=m.w.idn, factors=m.factors, box=m.box, passwords=m.passwords,
                   notices=m.notices, sources=m.sources, config=replace(FAST, max_lockout=900, backoff_cap=1000,
                                                     attempt_retention=1800))


def test_a_truthy_non_bool_proof_does_not_skip_the_back_off(w):
    class Odd(InMemoryFactorRepository):
        def source_proven(self, key, now, ttl):
            return 1
    m = MfaWorld(w, Odd())
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    spray(m)
    assert code(lambda: sign_in(m, "bad", None, "anywhere")) == "IDN-061"


def test_padding_key_gets_the_same_store_call_as_the_account_and_lane_keys(w):
    """Different-model review: the padding key did not escalate, so its store write
    differed in shape from the account or lane key that a right password writes."""
    seen = {}

    class Args(InMemoryFactorRepository):
        def begin_attempt(self, key, *a):
            seen[key.split(":")[0]] = a[1:]  # every argument but the time
            return super().begin_attempt(key, *a)
    m = MfaWorld(w, Args())
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    _, pw = enrolled(m)
    code(lambda: sign_in(m, pw, "000000", "a"))
    code(lambda: sign_in(m, "nope", "000000", "b"))
    spray(m)
    code(lambda: sign_in(m, pw, "000000", "c"))
    assert seen["customer"] == seen["pad"] == seen["lane"]
