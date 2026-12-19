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
from reviewqueue.queue import CLEAR_HOLD_ACTION, DECIDE_ACTION, clear_hold_digest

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
    t = w.ticket(c, iid, "approved", CL, "ok")
    reenter(w, lambda: w.hold(iid))
    assert code(lambda: w.q.decide(c, tenant_id="t-a", item_id=iid, decision="approved", checklist=CL, note="ok",
                                   current_content=BP, step_up_ticket=t)) == "RQ-005"
    with pytest.raises(ReviewError) as e:
        w.q.decide(c, tenant_id="t-a", item_id=iid, decision="changes_requested", checklist=CL, note="x",
                   current_content=BP, step_up_ticket=t)
    assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")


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
    w.hold(iid)
    assert code(lambda: w.q.clear_hold(c, tenant_id="t-a", item_id=iid, step_up_ticket=t)) == "RQ-003"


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
