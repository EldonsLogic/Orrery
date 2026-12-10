"""SEC-026 slice 1: throttling before any sign-in route (ADR-0047 N1, N3, N4, F5, Q-251(d))."""

from dataclasses import replace

import pytest

from identity import IdentityError, Realm
from identity.mfa import InMemoryFactorRepository, MfaService, totp
from mfa_helpers import FAST, MfaWorld


def code(fn):
    with pytest.raises(IdentityError) as exc:
        fn()
    return exc.value.code


@pytest.fixture
def m(w):
    return MfaWorld(w)


def enrolled(m, pid="p-clerk"):
    fid, _ = m.enrol_customer(pid)
    m.w.clock.advance(totp.PERIOD)
    return fid, m.passwords.set("customer", pid)


def sign_in(m, pw, c, source):
    return m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, c, tenant_id="t-a", source=source)


class Spy(InMemoryFactorRepository):
    def __init__(self):
        super().__init__()
        self.calls = []

    def begin_attempt(self, key, *a):
        self.calls.append(("begin_attempt", key.split(":")[0]))
        return super().begin_attempt(key, *a)


# -- N1: source is required ------------------------------------------------------
def test_missing_source_is_refused_and_writes_no_counter(w):
    m = MfaWorld(w, Spy())
    _, pw = enrolled(m)
    m.factors.calls.clear()
    for s in (None, "", "x" * 300):
        assert code(lambda: sign_in(m, pw, None, s)) == "IDN-060"
        assert code(lambda: m.svc.begin_staff_bootstrap("s-9", "t", source=s)) == "IDN-060"
    assert m.factors.calls == []


def test_source_throttle_is_required(m):
    with pytest.raises(IdentityError) as exc:
        MfaService(idn=m.w.idn, factors=m.factors, box=m.box, passwords=m.passwords,
                   notices=m.notices, sources=None, config=FAST)
    assert exc.value.code == "IDN-051"


@pytest.mark.parametrize("bad", [dict(max_lockout=100), dict(attempt_retention=1000),
                                 dict(backoff_cap=0), dict(backoff_free=0)])
def test_config_must_keep_live_locks_and_back_off_sane(m, bad):
    with pytest.raises(IdentityError):
        MfaService(idn=m.w.idn, factors=m.factors, box=m.box, passwords=m.passwords,
                   notices=m.notices, sources=m.sources, config=replace(FAST, **bad))


# -- N1: per-account back-off, never a lockout for a proven source ----------------
def test_spray_from_many_sources_slows_unproven_sources(m):
    m.svc.cfg = replace(FAST, backoff_free=3, backoff_cap=60)
    _, pw = enrolled(m)
    for i in range(3):
        assert code(lambda: sign_in(m, "bad", None, f"bot-{i}")) == "IDN-060"
    assert code(lambda: sign_in(m, "bad", None, "bot-3")) == "IDN-060"  # 4th: sets back-off
    assert code(lambda: sign_in(m, pw, None, "new-device")) == "IDN-061"  # refused before the password
    m.w.clock.advance(1)
    assert code(lambda: sign_in(m, "bad", None, "bot-4")) == "IDN-060"
    assert code(lambda: sign_in(m, "bad", None, "bot-5")) == "IDN-061"  # delay doubled
    m.w.clock.advance(2)
    assert code(lambda: sign_in(m, "bad", None, "bot-6")) == "IDN-060"


def test_owner_on_a_proven_source_gets_in_during_a_spray(m):
    m.svc.cfg = replace(FAST, backoff_free=3)
    fid, pw = enrolled(m)
    sign_in(m, pw, m.code(fid), "owner-laptop")  # proves the source
    m.w.clock.advance(totp.PERIOD)
    for i in range(40):
        code(lambda: sign_in(m, "bad", None, f"bot-{i}"))
    assert code(lambda: sign_in(m, pw, None, "fresh-bot")) == "IDN-061"
    sign_in(m, pw, m.code(fid), "owner-laptop")


def test_back_off_is_the_same_for_an_unknown_subject(m):
    m.svc.cfg = replace(FAST, backoff_free=2)

    def ghost(src):
        return code(lambda: m.svc.sign_in(Realm.CUSTOMER, "ghost", "pw", None, tenant_id="t-a",
                                          source=src))
    assert [ghost(f"b-{i}") for i in range(4)] == ["IDN-060", "IDN-060", "IDN-060", "IDN-061"]


def test_back_off_released_when_the_provider_is_down(m):
    m.svc.cfg = replace(FAST, backoff_free=2)
    fid, pw = enrolled(m)
    good = m.svc.passwords
    m.svc.passwords = type("Bad", (), {"verify": lambda *a: 1 / 0})()
    for i in range(6):
        assert code(lambda: sign_in(m, pw, m.code(fid), f"s-{i}")) == "IDN-064"
    m.svc.passwords = good
    sign_in(m, pw, m.code(fid), "s-new")


def test_outage_past_the_free_guesses_adds_no_delay(m):
    m.svc.cfg = replace(FAST, backoff_free=2)
    fid, pw = enrolled(m)
    for i in range(3):
        code(lambda: sign_in(m, "bad", None, f"bot-{i}"))  # count 3 > free: 1 s delay
    m.w.clock.advance(1)
    good = m.svc.passwords
    m.svc.passwords = type("Bad", (), {"verify": lambda *a: 1 / 0})()
    assert code(lambda: sign_in(m, pw, m.code(fid), "s-out")) == "IDN-064"
    m.svc.passwords = good
    sign_in(m, pw, m.code(fid), "s-new")  # the outage left no back-off behind


# -- N3: a locked account gives the same answer and the same store work ---------
def test_locked_account_same_answer_and_writes_for_right_and_wrong_password(w):
    m = MfaWorld(w, Spy())
    fid, pw = enrolled(m)
    for i in range(6):  # wrong codes with the right password, each from its own source
        code(lambda: sign_in(m, pw, "000000", f"d-{i}"))
    traces, writes = [], []
    for p in (pw, "nope"):
        m.w.clock.advance(1)
        before = {k: (r.count, r.last, r.locked) for k, r in m.factors._attempts.items()}
        m.factors.calls.clear()
        assert code(lambda: sign_in(m, p, m.code(fid), f"other-{p}")) == "IDN-060"
        traces.append(list(m.factors.calls))
        after = {k: (r.count, r.last, r.locked) for k, r in m.factors._attempts.items()}
        writes.append(sum(1 for k in after if before.get(k) != after[k]))
    assert traces[0] == [("begin_attempt", "pw"), ("begin_attempt", "customer")]
    assert traces[1] == [("begin_attempt", "pw"), ("begin_attempt", "pad")]
    assert writes[0] == writes[1] == 3, writes  # back-off, source row, account (refused, still written) or pad


# -- F5: account lockouts escalate; source lockouts do not -------------------------
def lock_account(m, pw, tag):
    for i in range(6):
        code(lambda: sign_in(m, pw, "000000", f"{tag}-{i}"))


def test_account_lockouts_double_and_cap(m):
    m.svc.cfg = replace(FAST, max_lockout=2000, attempt_retention=4000)
    fid, pw = enrolled(m)
    lock_account(m, pw, "a")                       # 900 s
    m.w.clock.advance(901)
    lock_account(m, pw, "b")                       # 1800 s
    m.w.clock.advance(901)
    assert code(lambda: sign_in(m, pw, m.code(fid), "c")) == "IDN-060"
    m.w.clock.advance(900)
    lock_account(m, pw, "d")                       # capped at 2000 s
    m.w.clock.advance(2001)
    sign_in(m, pw, m.code(fid), "e")


def test_source_lockout_does_not_escalate(m):
    fid, pw = enrolled(m)
    for _ in range(3):
        for _ in range(6):
            code(lambda: sign_in(m, "bad", None, "office-nat"))
        m.w.clock.advance(901)
    sign_in(m, pw, m.code(fid), "office-nat")


# -- Q-251(d): attempt rows expire ----------------------------------------------
def test_idle_rows_expire_but_live_locks_stay(m):
    repo = m.factors
    now = m.w.clock()
    repo.begin_attempt("idle", now, 900, 5, 900, 900, 1000)
    for _ in range(6):
        repo.begin_attempt("locked", now, 900, 5, 2000, 5000, 1000)
    repo.remember_source("old", now)
    repo.remember_source("recent", now + 900)
    assert repo.expire_attempts(now + 1000, 1000, 1000) == 2
    assert repo.source_proven("recent", now + 1000, 1000)
    assert repo.begin_attempt("locked", now + 1000, 900, 5, 2000, 5000, 1000).allowed is False


# -- N4: enrolment password re-entry counts per (subject, source) ---------------
def test_stale_session_password_guesses_do_not_lock_the_account(m):
    claims = m.w.claims("p-clerk", mfa=False)
    m.w.clock.advance(400)
    for _ in range(6):
        code(lambda: m.svc.begin_totp_enrolment(claims, password="wrong", source="thief"))
    pw = m.passwords.set("customer", "p-clerk")
    assert code(lambda: m.svc.begin_totp_enrolment(claims, password=pw, source="thief")) == "IDN-061"
    m.svc.begin_totp_enrolment(claims, password=pw, source="owner")
    assert code(lambda: m.svc.begin_totp_enrolment(claims, password=pw)) == "IDN-060"


# -- Line-by-line review fixes ----------------------------------------------------
def test_session_only_code_guesses_never_lock_sign_in(m):
    fid, pw = enrolled(m)
    for rnd in range(6):  # each round locks the step-up key, longer each time
        claims = m.w.claims("p-clerk", mfa=True)
        got = [code(lambda: m.svc.step_up(claims, "000000")) for _ in range(6)]
        assert got[-1] == "IDN-061"
        m.w.clock.advance(totp.PERIOD)
        sign_in(m, pw, m.code(fid), f"owner-{rnd}")  # the owner still gets in
        m.w.clock.advance(totp.PERIOD)


def test_step_up_lockouts_escalate_until_a_success(m):
    fid, pw = enrolled(m)
    claims = m.w.claims("p-clerk", mfa=True)
    for _ in range(6):
        code(lambda: m.svc.step_up(claims, "000000"))
    m.w.clock.advance(901)
    claims = m.w.claims("p-clerk", mfa=True)
    for _ in range(6):
        code(lambda: m.svc.step_up(claims, "000000"))
    m.w.clock.advance(901)  # the second lock is 1800 s
    claims = m.w.claims("p-clerk", mfa=True)
    assert code(lambda: m.svc.step_up(claims, m.code(fid))) == "IDN-061"


def test_paced_code_guesses_still_reach_the_account_lock(m):
    fid, pw = enrolled(m)
    results = []
    for i in range(11):  # under 5 per window, each from its own source
        results.append(code(lambda: sign_in(m, pw, "000000", f"slow-{i}")))
        m.w.clock.advance(180)
    assert results[:10] == ["IDN-060"] * 10
    assert results[10] == "IDN-060"  # the 11th since the last lock: locked, same answer (N3)
    assert code(lambda: sign_in(m, pw, m.code(fid), "owner")) == "IDN-060"
    m.w.clock.advance(901)
    sign_in(m, pw, m.code(fid), "owner")


def test_source_is_proven_only_after_a_completed_sign_in(m):
    pw = m.passwords.set("customer", "p-clerk")
    assert code(lambda: m.svc.sign_in(Realm.CUSTOMER, "p-clerk", pw, None, tenant_id="t-zz",
                                      source="x")) != "IDN-060"
    assert m.factors._proven == {}


# -- Q-837: the code lane -----------------------------------------------------------
def spray(m, n=4):
    """Rotating sources, no code: past the free guesses the account is backing off."""
    for i in range(n):
        code(lambda: sign_in(m, "bad", None, f"bot-{i}"))
    assert code(lambda: sign_in(m, "bad", None, "bot-last")) == "IDN-061"


def backing_off(m):
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    fid, pw = enrolled(m)
    spray(m)
    return fid, pw


def test_owner_on_an_unproven_source_is_not_held_off_by_a_paced_spray(m):
    """Was the strict xfail pinning Q-837: one wrong password per back-off slot from rotating
    sources no longer keeps out an owner on a new device who sends password and code."""
    m.svc.cfg = replace(FAST, backoff_free=3, backoff_cap=4)
    fid, pw = enrolled(m)
    for i in range(3):
        assert code(lambda: sign_in(m, "bad", None, f"bot-{i}")) == "IDN-060"
    for i in range(10):  # each time a slot opens the sprayer takes it first
        m.w.clock.advance(4)
        assert code(lambda: sign_in(m, "bad", None, f"bot-r{i}")) == "IDN-060"  # took the slot
        assert code(lambda: sign_in(m, pw, None, "owner-new-phone")) == "IDN-061"  # no code: held
    sign_in(m, pw, m.code(fid), "owner-new-phone")  # password and code: in, first try
    assert "lane:customer:p-clerk" not in m.factors._attempts


def test_code_lane_gives_one_answer_and_the_same_number_of_store_calls(w):
    """Abuse: a sprayer adds a code to get past the back-off. Right password, wrong password
    and right code with a wrong password all look the same."""
    m = MfaWorld(w, Spy())
    fid, pw = backing_off(m)
    seen = []
    for n, (p, c) in enumerate(((pw, "000000"), ("nope", "000000"), ("nope", m.code(fid)))):
        m.factors.calls.clear()
        assert code(lambda: sign_in(m, p, c, f"guess-{n}")) == "IDN-061"
        seen.append([k for _, k in m.factors.calls])
    assert seen == [["pw", "lane"], ["pw", "pad"], ["pw", "lane"]]  # a proven factor counts on the lane key
    assert m.factors._proven == {}


def test_right_password_guesses_in_the_code_lane_never_lock_the_account(m):
    """Abuse: a stranger whose guesses include the password (a dictionary) sends them with a
    code at any rate. That closes only the code lane; the account key is never counted, so the
    owner still gets in on a proven source and, once the spray stops, anywhere."""
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    fid, pw = enrolled(m)
    sign_in(m, pw, m.code(fid), "owner-laptop")
    m.w.clock.advance(totp.PERIOD)
    spray(m)
    for i in range(30):
        assert code(lambda: sign_in(m, pw, "000000", f"dict-{i}")) == "IDN-061"
    assert "customer:p-clerk" not in m.factors._attempts
    assert code(lambda: sign_in(m, pw, m.code(fid), "owner-new")) == "IDN-061"  # lane closed
    sign_in(m, pw, m.code(fid), "owner-laptop")  # proven source: not locked


def test_a_closed_code_lane_looks_the_same_as_an_open_one(w):
    """Abuse: the lane closes only after right-password guesses, so its state must not show.
    Same answer and same store calls before and after it closes."""
    m = MfaWorld(w, Spy())
    fid, pw = backing_off(m)

    def probe(tag):
        out = []
        for p in (pw, "nope"):
            m.factors.calls.clear()
            out.append((code(lambda: sign_in(m, p, "000000", f"{tag}-{p == pw}")),
                        len(m.factors.calls)))
        return out
    before = probe("a")
    for i in range(12):
        code(lambda: sign_in(m, pw, "000000", f"close-{i}"))
    assert m.factors._attempts["lane:customer:p-clerk"].locked > m.w.clock()
    assert probe("b") == before == [("IDN-061", 2), ("IDN-061", 2)]


def test_code_guesses_with_the_password_are_capped_in_the_code_lane(m):
    """Abuse: someone who has the password guesses codes through the lane. The lane's key
    escalates like the account key, so the right code is refused once it has closed."""
    fid, pw = backing_off(m)
    for i in range(6):
        assert code(lambda: sign_in(m, pw, "000000", f"thief-{i}")) == "IDN-061"
    assert code(lambda: sign_in(m, pw, m.code(fid), "thief-lucky")) == "IDN-061"
    m.w.clock.advance(901)
    for i in range(6):
        code(lambda: sign_in(m, pw, "000000", f"thief2-{i}"))
    m.w.clock.advance(901)  # the second close is 1800 s
    assert code(lambda: sign_in(m, pw, m.code(fid), "thief-late")) == "IDN-061"


def test_a_factor_holder_cannot_guess_the_password_through_the_code_lane(m):
    """Abuse (independent review, Q-837 option a): someone holding the second factor but not
    the password sends 500 wrong passwords, each with a valid code, from fresh sources while
    the back-off is closed. A proven code counts on the lane key, so the lane closes after
    max_attempts and the right password with a valid code is then refused too."""
    fid, pw = backing_off(m)
    for i in range(500):
        assert code(lambda: sign_in(m, f"guess-{i}", m.code(fid), f"thief-{i}")) == "IDN-061"
    assert code(lambda: sign_in(m, pw, m.code(fid), "thief-501")) == "IDN-061"
    assert m.factors._attempts["lane:customer:p-clerk"].strikes >= 1
    assert "customer:p-clerk" not in m.factors._attempts  # the account key is never counted


def test_step_up_success_clears_only_its_own_key(m):
    """Abuse (independent review): a routine step-up proves the factor on a live session, not the
    password, so it must not lift the account lock or reset the code lane's escalation."""
    fid, pw = backing_off(m)
    for i in range(6):
        code(lambda: sign_in(m, f"guess-{i}", m.code(fid), f"thief-{i}"))
    claims = m.w.claims("p-clerk", mfa=True)
    code(lambda: m.svc.step_up(claims, "000000"))
    m.w.clock.advance(totp.PERIOD)
    m.svc.step_up(claims, m.code(fid))
    rows = m.factors._attempts
    assert "stepup:customer:p-clerk" not in rows and rows["lane:customer:p-clerk"].strikes >= 1
    m.w.clock.advance(totp.PERIOD)
    assert code(lambda: sign_in(m, pw, m.code(fid), "owner-new")) == "IDN-061"  # lane still closed


def test_password_holder_budget_is_the_account_key_plus_the_lane_key_and_no_more(m):
    """Known cost of Q-837: the lane does not read the account lock, so someone with the
    password gets both budgets. Pinned: once both have closed, the right code is refused on
    either path, and the owner on a proven source is held only by the account lock."""
    m.svc.cfg = replace(FAST, backoff_free=20, backoff_cap=3600, backoff_base=3600)
    fid, pw = enrolled(m)
    for i in range(6):  # normal path: locks the account key
        assert code(lambda: sign_in(m, pw, "000000", f"n-{i}")) == "IDN-060"
    for i in range(20):
        code(lambda: sign_in(m, "bad", None, f"bot-{i}"))
    assert code(lambda: sign_in(m, pw, None, "probe")) == "IDN-061"  # backing off
    for i in range(6):  # code lane: locks the lane key
        assert code(lambda: sign_in(m, pw, "000000", f"l-{i}")) == "IDN-061"
    assert code(lambda: sign_in(m, pw, m.code(fid), "lucky")) == "IDN-061"
    rows = m.factors._attempts
    assert rows["customer:p-clerk"].strikes == rows["lane:customer:p-clerk"].strikes == 1


def test_no_factor_account_keeps_the_back_off_cap(m):
    """Abuse: on an account with no factor a code never signs in, so the lane gives no
    password-only guesses; the right password without a code stays behind the back-off."""
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    pw = m.passwords.set("customer", "p-clerk")
    spray(m)
    assert code(lambda: sign_in(m, pw, "000000", "s-a")) == "IDN-061"
    assert code(lambda: sign_in(m, "bad", "000000", "s-b")) == "IDN-061"
    assert code(lambda: sign_in(m, pw, None, "s-c")) == "IDN-061"
    assert m.factors._proven == {}


def test_an_empty_or_oversized_code_does_not_open_the_code_lane(w):
    m = MfaWorld(w, Spy())
    _, pw = backing_off(m)
    for bad in ("", "1" * 300):
        m.factors.calls.clear()
        assert code(lambda: sign_in(m, pw, bad, "s-a")) == "IDN-061"
        assert m.factors.calls == []  # refused by the back-off, before any counter


def test_code_lane_still_hits_the_source_and_gateway_limits(m):
    fid, pw = backing_off(m)
    for _ in range(5):
        assert code(lambda: sign_in(m, "bad", "000000", "one-bot")) == "IDN-061"
    assert code(lambda: sign_in(m, pw, m.code(fid), "one-bot")) == "IDN-061"  # source locked
    m.sources.blocked.add("limited")
    assert code(lambda: sign_in(m, pw, m.code(fid), "limited")) == "IDN-061"
    sign_in(m, pw, m.code(fid), "owner-new")


def test_an_outage_in_the_code_lane_is_not_a_guess(m):
    fid, pw = backing_off(m)
    good = m.svc.passwords
    m.svc.passwords = type("Bad", (), {"verify": lambda *a: 1 / 0})()
    for _ in range(8):
        assert code(lambda: sign_in(m, pw, m.code(fid), "owner-new")) == "IDN-064"
    m.svc.passwords = good
    sign_in(m, pw, m.code(fid), "owner-new")


def test_enrolment_password_re_entry_stays_behind_the_back_off(m):
    """The lane is for sign-in with a code only; password re-entry on a session has none."""
    m.svc.cfg = replace(FAST, backoff_free=2, backoff_cap=3600, backoff_base=3600)
    pw = m.passwords.set("customer", "p-clerk")
    claims = m.w.claims("p-clerk", mfa=False)
    m.w.clock.advance(400)
    spray(m)
    assert code(lambda: m.svc.begin_totp_enrolment(claims, password=pw, source="new")) == "IDN-061"
