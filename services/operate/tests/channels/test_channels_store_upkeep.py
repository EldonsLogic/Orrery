"""What the channel stores keep, and what they clean up (OPR-015, ADR-0151): marks of claims, offers, links and numbers."""
import pytest
from test_channels_phone import U1, U2, Phones
from test_channels_store_contract import A, B, DAY, NOW, OTHER, P1, P2, pg, w  # noqa: F401  (pg and w are fixtures)


def test_a_late_claim_holds_nothing_whatever_others_did_with_the_event_since(w):  # noqa: F811
    key = ("t1", "e1", "u1", "push")
    w.s.claims.release(*key, "try-a")  # try-a gave up; its claim is still on the way
    assert w.s.claims.claim(*key, "try-b") is True
    w.s.claims.release(*key, "try-b")
    assert w.s.claims.claim(*key, "try-a") is False and w.s.claims.claim(*key, "try-b") is False
    assert not w.s.claims.is_claimed(*key) and w.s.claims.claim(*key, "try-c") is True


def test_a_late_claim_does_not_take_over_one_that_is_held(w):  # noqa: F811
    key = ("t1", "e1", "u1", "push")
    w.s.claims.release(*key, "try-a")
    w.s.claims.claim(*key, "try-b")
    assert w.s.claims.claim(*key, "try-a") is False and w.s.claims.is_claimed(*key)
    w.s.claims.release(*key, "try-a")
    assert w.s.claims.claim(*key, "try-b") is True


def test_a_person_keeps_their_newest_offers_only(w):  # noqa: F811
    def offer(oid, person=P1, channel="whatsapp"):
        w.s.opt_ins.start(person, oid, channel, "consent-v1", "ar", keep=3)
        w.clock[0] += 1

    def code(oid, person=P1, channel="whatsapp"):
        return w.s.opt_ins.set_code(person, oid, channel, A, "123456", valid=600, offer_age=3600, per_person=99,
                                    per_number=99)

    offer("coded")
    assert code("coded") == "ok"
    offer("other-channel", channel="push")
    offer("other-person", P2)
    offer("other-company", OTHER)
    for i in range(6):
        offer(f"o-{i}")
    offer("o-3")  # the same call again
    assert [code(f"o-{i}") for i in range(6)] == ["gone"] * 3 + ["ok"] * 3
    assert w.confirm("coded") == "ok"  # an offer with a code is a try of the day and stays
    assert [code("other-channel", channel="push"), code("other-person", P2), code("other-company", OTHER)] == ["ok"] * 3


def test_the_newest_offer_stays_also_when_the_clock_stands_still(w):  # noqa: F811
    for oid in ("z", "y", "a", "b"):
        w.s.opt_ins.start(P1, oid, "whatsapp", "consent-v1", "ar", keep=1)
        assert w.coded(P1, A, oid=oid, per_person=99, per_number=99)[1] == "ok"  # never the offer just made goes


@pytest.mark.parametrize("end", ["stop", "withdrawn", "left", "unsent"])
def test_a_code_may_go_out_until_somebody_ends_its_opt_in(w, end):  # noqa: F811
    oid, _ = w.coded(P1, A)
    assert w.s.opt_ins.is_open(P1, oid) is True
    assert not any(w.s.opt_ins.is_open(p, o) for p, o in ((P2, oid), (OTHER, oid), (P1, "o-none")))
    {"stop": lambda: w.s.opt_ins.stop("whatsapp", A), "unsent": lambda: w.s.opt_ins.unsent(P1, oid),
     "withdrawn": lambda: w.s.opt_ins.close("t1", "u1", "whatsapp", "withdrawn"),
     "left": lambda: w.s.opt_ins.close("t1", "u1", None, "membership_ended")}[end]()
    assert w.s.opt_ins.is_open(P1, oid) is False


def test_an_offer_without_a_code_is_not_open(w):  # noqa: F811
    w.s.opt_ins.start(P1, "o-1", "whatsapp", "consent-v1", "ar", keep=5)
    assert w.s.opt_ins.is_open(P1, "o-1") is False


# --- the sweep --------------------------------------------------------------------------------------------------------
AGES = {"opt_in_age": 2 * DAY, "link_kept": 7 * DAY, "link_age": 90 * DAY}


@pytest.mark.parametrize("age", AGES)
@pytest.mark.parametrize("bad", [DAY - 1, 0, -DAY, float("nan"), float("-inf")])
def test_a_sweep_with_an_age_under_a_day_is_refused_and_changes_nothing(w, age, bad):  # noqa: F811
    w.link(P1, A)
    w.s.inbox.put("t1", "u1", "e1", "report_ready", 1, "h1", 60)
    late, _ = w.coded(P2, B)
    w.clock[0] += 120
    with pytest.raises(Exception):
        w.s.opt_ins.sweep(**{**AGES, age: bad})
    assert w.binding().address == A and w.confirm(late, P2) == "ok" and w.s.inbox.open(P1, "h1")[0] == "expired"


def test_the_codes_of_a_day_still_count_after_the_shortest_sweep(w):  # noqa: F811
    for i in range(3):
        w.coded(P1, A, oid=f"o-{i}")
    w.clock[0] += DAY - 1
    w.s.opt_ins.sweep(opt_in_age=DAY, link_kept=DAY, link_age=DAY)
    assert w.coded(P2, A)[1] == "number_limit"


def test_a_sweep_ends_the_consent_with_the_link_and_says_whose_it_was(w):  # noqa: F811
    w.link(P1, A)
    w.clock[0] += 50 * DAY
    w.link(P2, B)
    w.clock[0] += 41 * DAY
    assert w.s.opt_ins.sweep(**AGES) == [("t1", "u1", "whatsapp")]
    assert w.binding() is None and w.consent().revoked_at == w.clock[0]
    assert w.binding(P2).address == B and w.consent(P2).revoked_at is None
    w.clock[0] += 1
    assert w.s.opt_ins.sweep(**AGES) == []


def test_the_daily_job_leaves_a_row_for_every_link_it_ends():
    r = Phones()
    r.link(U1)
    r.now[0] += 89 * DAY
    r.link(U2, "+966500000002")
    r.phones.sweep()
    assert r.rows() == ["linked", "linked"]
    r.now[0] += 2 * DAY
    r.phones.sweep()
    r.phones.sweep()
    (row,) = [e for e in r.audit_log if e.get("outcome") == "expired"]
    assert (row["tenant_id"], row["user_id"], row["channel"]) == (*U1, "whatsapp")
    assert r.bindings.get(*U1, "whatsapp") is None and r.bindings.get(*U2, "whatsapp")
    r.link(("t2", "u1"))  # the number is free


def test_the_daily_job_ends_links_also_while_the_audit_is_down(caplog):
    r = Phones()
    r.link(U1)
    r.now[0] += 91 * DAY
    r.audit = lambda e: 1 / 0
    r.phones.sweep()
    assert r.bindings._rows == {} and "outcome=expired" in caplog.text


# --- inbox links ------------------------------------------------------------------------------------------------------
def test_only_an_unused_link_of_that_person_can_be_taken_back(w):  # noqa: F811
    for i in (1, 2, 3):
        w.s.inbox.put("t1", "u1", "e1", "run_failed", 1, f"h{i}", 60)
    w.s.inbox.unlink("t1", "u1", "h1")
    for tenant, user in (("t1", "u2"), ("t2", "u1")):
        w.s.inbox.unlink(tenant, user, "h2")
    assert w.s.inbox.open(P1, "h1") == ("unknown", None) and w.s.inbox.open(P1, "h2")[0] == "ok"
    w.s.inbox.unlink("t1", "u1", "h2")
    assert w.s.inbox.open(P1, "h2") == ("used", None) and w.s.inbox.open(P1, "h3")[0] == "ok"
    assert [i.event_id for i in w.s.inbox.items(P1, 9)] == ["e1"]
