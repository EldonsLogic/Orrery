"""SEC-026 (#832 security L4, Q-483, L3).

(a) Every append names the head seq it folded (`expect_seq`). An event that lands between a fold and its append
(a hold, a resubmission, a second decision) makes the later append refuse (RQ-005 `moved`) instead of writing a log
that `_fold` would reject. A refused append leaves logs, heads and manifest unchanged and the item readable.
(c) `clear_hold` spends a single-use step-up ticket bound to `review.clear_hold`, the item and the digest of the item
as shown (tenant, item, revision, content digest, head seq); the 300 s fresh sign-in window alone clears nothing."""

import copy
import hashlib
import json

import pytest

from rq_support import BP, ReviewError, World, checklist_ids, code, content_digest  # noqa: F401
from identity.mfa.stepup import ticket_hash
from reviewqueue.queue import CLEAR_HOLD_ACTION, DECIDE_ACTION, HOLD_ATTEMPTS, clear_hold_digest

CL = {i: "pass" for i in checklist_ids("blueprint_draft")}
BP2 = {**BP, "n": 4}


def snapshot(q):
    return copy.deepcopy((q._logs, q._heads, q._manifest))


def reenter(w, during):
    """Wrap the real redeemer: after a successful redeem, run `during` once (the interleaved act), then return."""
    real, done = w.q._step_up, []

    def redeemer(*a):
        out = real(*a)
        if not done:
            done.append(1)
            during()
        return out
    w.q._step_up = redeemer


# ----- (a) expect_seq -----------------------------------------------------------------------------------------
def test_stale_expect_seq_is_refused_and_changes_nothing(w):
    iid = w.submit()
    w.claim(iid)
    before = snapshot(w.q)
    for stale in (0, 1, 3, None, "2", True):
        with pytest.raises(ReviewError) as e:
            w.q._append(iid, "t-a", "released", w.clock.t, "s-rev1", {}, expect_seq=stale)
        assert (e.value.code, e.value.detail) == ("RQ-005", "moved")
    assert snapshot(w.q) == before and w.q.invalid() == []


def test_new_item_append_needs_expect_seq_zero(w):
    iid = w.submit()
    before = snapshot(w.q)
    with pytest.raises(ReviewError) as e:
        w.q._append("rq-" + "0" * 32, "t-a", "submitted", w.clock.t, "agent-1", {}, expect_seq=1)
    assert e.value.code == "RQ-005"
    assert snapshot(w.q) == before and w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)["seq"] == 1


def test_hold_landing_inside_decide_refuses_the_decision(w):
    iid = w.submit()
    w.claim(iid)
    reenter(w, lambda: w.hold(iid))
    with pytest.raises(ReviewError) as e:
        w.decide(iid)
    assert (e.value.code, e.value.detail) == ("RQ-005", "moved")
    assert w.q.invalid() == []
    v = w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)
    assert (v["state"], v["hold"], v["seq"], v["decisions"]) == ("claimed", True, 3, [])


def test_second_decision_landing_inside_decide_refuses_the_first(w):
    iid = w.submit()
    w.claim(iid)
    reenter(w, lambda: w.decide(iid, decision="rejected", note="no"))
    with pytest.raises(ReviewError) as e:
        w.decide(iid)
    assert (e.value.code, e.value.detail) == ("RQ-005", "moved")
    assert w.q.invalid() == []
    v = w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)
    assert v["state"] == "rejected" and [d["decision"] for d in v["decisions"]] == ["rejected"]


def test_resubmit_landing_inside_decide_refuses_the_decision(w):
    iid = w.submit(hold=True)
    w.claim(iid)
    reenter(w, lambda: w.q.resubmit(tenant_id="t-a", item_id=iid, content=BP2, author="agent-1", involved=(), linked_staff=()))
    with pytest.raises(ReviewError) as e:
        w.decide(iid, decision="changes_requested", note="fix")
    assert (e.value.code, e.value.detail) == ("RQ-005", "moved")
    assert w.q.invalid() == []
    v = w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)
    assert (v["state"], v["revision"], v["decisions"]) == ("pending", 2, [])


def test_a_refused_decision_still_spent_its_ticket(w):
    """Accepted: the ticket is redeemed before the append, so a refused append leaves it spent (mint a new one)."""
    iid = w.submit()
    c = w.claims("s-rev1")
    w.q.claim(c, tenant_id="t-a", item_id=iid)
    t = w.ticket(c, iid, "rejected", CL, "no")  # a rejection stays valid on a held item, so the retry binds the same
    reenter(w, lambda: w.hold(iid))
    again = lambda: w.q.decide(c, tenant_id="t-a", item_id=iid, decision="rejected", checklist=CL, note="no",  # noqa: E731
                               current_content=BP, step_up_ticket=t)
    assert code(again) == "RQ-005"
    assert w.mfa.factors.take_step_up(ticket_hash(t)) is None  # gone from the store
    with pytest.raises(ReviewError) as e:
        again()  # the same call would now succeed if the ticket had not been consumed
    assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")
    assert w.q._fold(iid, "t-a").status == "claimed"


# ----- (c) clear_hold spends a bound ticket ---------------------------------------------------------------------
def held(w):
    iid = w.submit(hold=True)
    return iid, w.claims("s-rev2")


def clear_ticket(w, c, iid, action=CLEAR_HOLD_ACTION, **over):
    w.clock.t += 30
    it = w.q._fold(iid, "t-a")
    b = {"tenant_id": "t-a", "item_id": iid, "revision": it.revision, "content_dg": it.digest, "seq": it.head_seq, **over}
    dg = clear_hold_digest(b["tenant_id"], b["item_id"], b["revision"], b["content_dg"], b["seq"])
    return w.mfa.svc.step_up_for(c, w.mfa.code(w.factor[c.subject]), action, iid, dg)


def test_action_names():
    assert (CLEAR_HOLD_ACTION, DECIDE_ACTION) == ("review.clear_hold", "review.decide")


def test_clear_hold_digest_pinned():
    body = ["review.clear_hold/v1", "t-a", "rq-1", 2, "sha256:" + "a" * 64, 5]
    want = hashlib.sha256(json.dumps(body, separators=(",", ":")).encode()).hexdigest()
    assert clear_hold_digest("t-a", "rq-1", 2, "sha256:" + "a" * 64, 5) == want


def test_clear_hold_with_bound_ticket(w):
    iid, c = held(w)
    v = w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=clear_ticket(w, c, iid))
    assert v["hold"] is False


def test_fresh_sign_in_alone_does_not_clear(w):
    iid, c = held(w)
    for bad in (None, "", 7, "not-a-ticket", "0" * 64):
        with pytest.raises(ReviewError) as e:
            w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=bad)
        assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")
    assert w.q._fold(iid, "t-a").hold is True


@pytest.mark.parametrize("over", [{"action": DECIDE_ACTION}, {"revision": 2}, {"seq": 2}, {"tenant_id": "t-b"},
                                  {"content_dg": content_digest(BP2)}])
def test_ticket_bound_elsewhere_does_not_clear(w, over):
    iid, c = held(w)
    action = over.pop("action", CLEAR_HOLD_ACTION)
    t = clear_ticket(w, c, iid, action=action, **over)
    assert code(lambda: w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)) == "RQ-003"
    assert w.q._fold(iid, "t-a").hold is True


def test_ticket_is_single_use_and_bound_to_the_session(w):
    iid, c = held(w)
    t = clear_ticket(w, c, iid)
    other = w.claims("s-rev2")  # same reviewer, another session
    assert code(lambda: w.q.clear_hold(other, tenant_id="t-a", item_id=iid, step_up_ticket=t)) == "RQ-003"
    t = clear_ticket(w, c, iid)
    w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)
    assert w.mfa.factors.take_step_up(ticket_hash(t)) is None  # consumed, not merely mismatched later
    w.hold(iid)
    assert code(lambda: w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)) == "RQ-003"


def test_clear_hold_ticket_is_consumed_even_when_the_append_is_refused(w):
    """The interleaved claim changes the seq, so a retry with `t` could not match anyway: check the store directly."""
    iid, c = held(w)
    t = clear_ticket(w, c, iid)
    reenter(w, lambda: w.claim(iid))
    assert code(lambda: w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)) == "RQ-005"
    assert w.mfa.factors.take_step_up(ticket_hash(t)) is None
    v = w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)
    assert (v["hold"], v["state"], v["seq"]) == (True, "claimed", 2) and w.q.invalid() == []


# ----- (a) every other expect_seq site, interleaved between its fold and its append -----------------------------
def stale_fold(w, acts):
    """The next len(acts) top-level folds each return the item as read, then run one act: the caller holds a stale fold."""
    real, left, busy = w.q._fold, list(acts), []

    def fold(*a, **k):
        it = real(*a, **k)
        if left and not busy:
            busy.append(1)
            try:
                left.pop(0)()
            finally:
                busy.clear()
        return it
    w.q._fold = fold


def view(w, iid):
    return w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)


def moved(fn):
    with pytest.raises(ReviewError) as e:
        fn()
    return (e.value.code, e.value.detail) == ("RQ-005", "moved")


def test_resubmit_with_a_stale_fold_is_refused(w):
    iid = w.submit(hold=True)
    stale_fold(w, [lambda: w.claim(iid)])
    assert moved(lambda: w.q.resubmit(tenant_id="t-a", item_id=iid, content=BP2, author="agent-1", involved=(), linked_staff=()))
    v = view(w, iid)
    assert (v["state"], v["revision"], v["seq"]) == ("claimed", 1, 2) and w.q.invalid() == []


def test_claim_with_a_stale_fold_is_refused(w):
    iid = w.submit()
    stale_fold(w, [lambda: w.claim(iid, "s-rev2")])
    assert moved(lambda: w.claim(iid, "s-rev1"))
    v = view(w, iid)
    assert (v["claim"]["by"], v["seq"]) == ("s-rev2", 2) and w.q.invalid() == []


def test_release_with_a_stale_fold_is_refused(w):
    iid = w.submit()
    w.claim(iid)
    stale_fold(w, [lambda: w.hold(iid)])
    assert moved(lambda: w.q.release(w.claims("s-rev1"), tenant_id="t-a", item_id=iid))
    v = view(w, iid)
    assert (v["state"], v["hold"], v["seq"]) == ("claimed", True, 3) and w.q.invalid() == []


def test_clear_hold_with_a_stale_fold_is_refused(w):
    iid, c = held(w)
    t = clear_ticket(w, c, iid)
    stale_fold(w, [lambda: w.claim(iid)])
    assert moved(lambda: w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t))
    assert view(w, iid)["hold"] is True and w.q.invalid() == []


def test_hold_retries_when_another_event_lands_first(w):
    iid = w.submit()
    stale_fold(w, [lambda: w.claim(iid)])
    w.hold(iid)
    v = view(w, iid)
    assert (v["state"], v["hold"], v["seq"]) == ("claimed", True, 3) and w.q.invalid() == []
    assert [e.detail for e in w.audit.events() if e.action == "review.hold"][-1].endswith("attempts=2")


def test_hold_sees_a_racing_hold_and_does_not_add_a_second(w):
    iid = w.submit()
    stale_fold(w, [lambda: w.hold(iid, reason="scan")])
    assert code(lambda: w.hold(iid)) == "RQ-005"
    assert view(w, iid)["seq"] == 2 and w.q.invalid() == []


def test_hold_gives_up_after_the_last_attempt_and_says_moved(w):
    iid = w.submit()
    rel = lambda: w.q.release(w.claims("s-rev1"), tenant_id="t-a", item_id=iid)  # noqa: E731
    stale_fold(w, [lambda: w.claim(iid), rel, lambda: w.claim(iid)][:HOLD_ATTEMPTS])
    assert moved(lambda: w.hold(iid))
    v = view(w, iid)
    assert (v["hold"], v["seq"]) == (False, 1 + HOLD_ATTEMPTS) and w.q.invalid() == []


def test_old_sign_in_with_a_ticket_clears(w):
    """The ticket is the fresh factor; the 300 s sign-in window is no longer asked."""
    iid = w.submit(hold=True)
    c = w.claims("s-rev2", auth_age=3000)
    assert w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=clear_ticket(w, c, iid))["hold"] is False


def test_refused_clear_hold_does_not_spend_the_ticket(w):
    """Every other check runs first: a refusal before the spend leaves the ticket usable."""
    iid, c = held(w)
    t = clear_ticket(w, c, iid)
    assert code(lambda: w.q.clear_hold(c, tenant_id="t-b", item_id=iid, step_up_ticket=t)) == "RQ-004"
    assert w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)["hold"] is False


def test_hold_retry_reads_the_clock_again_after_a_later_racing_event(w):
    iid = w.submit()

    def later_claim():
        w.clock.t += 5  # the racing event is stamped after the hold first read the clock
        w.claim(iid)
    stale_fold(w, [later_claim])
    w.hold(iid)
    v = view(w, iid)
    assert (v["state"], v["hold"], v["seq"]) == ("claimed", True, 3) and w.q.invalid() == []


def test_hold_survives_an_event_stamped_later_between_clock_and_fold(w):
    iid = w.submit()
    real, calls, busy = w.q._now, [], []

    def now():
        v = real()
        calls.append(v)
        if len(calls) == 2 and not busy:  # the in-loop reading of the first attempt
            busy.append(1)
            w.clock.t += 5
            w.claim(iid)
        return v
    w.q._now = now
    w.hold(iid)
    v = view(w, iid)
    assert (v["state"], v["hold"], v["seq"]) == ("claimed", True, 3) and w.q.invalid() == []
