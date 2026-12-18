"""SEC-026 (ADR-0047 F2): a review decision spends a single-use step-up ticket bound to this session, the action
`review.decide`, the item id and the digest of what is decided (tenant, item, revision, content digest, decision,
checklist, note). A fresh MFA sign-in alone records nothing. Against the real MfaService."""

import hashlib

import pytest

from identity import IdentityError
from rq_support import BP, ReviewError, World, checklist_ids, code, content_digest  # noqa: F401
from reviewqueue.queue import DECIDE_ACTION, decision_digest

CL = {i: "pass" for i in checklist_ids("blueprint_draft")}


def claimed(w, sid="s-rev1", ref="bp-1"):
    iid = w.submit(ref=ref)
    c = w.claims(sid)
    w.q.claim(c, tenant_id="t-a", item_id=iid)
    return iid, c


def decide(w, c, iid, ticket, decision="approved", note="ok", checklist=CL):
    return w.q.decide(c, tenant_id="t-a", item_id=iid, decision=decision, checklist=checklist, note=note,
                      current_content=BP, step_up_ticket=ticket)


def state(w, iid):
    return w.q.get(w.claims("s-rev2"), tenant_id="t-a", item_id=iid)["state"]


def test_action_name():
    assert DECIDE_ACTION == "review.decide"


def test_decision_with_bound_ticket(w):
    iid, c = claimed(w)
    assert decide(w, c, iid, w.ticket(c, iid, "approved", CL, "ok"))["state"] == "approved"


def test_fresh_sign_in_alone_records_nothing(w):
    iid, c = claimed(w)
    for bad in (None, "", 7, "x" * 5000, "not-a-ticket"):
        with pytest.raises(ReviewError) as e:
            decide(w, c, iid, bad)
        assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")
    assert state(w, iid) == "claimed"


def test_no_redeemer_fails_closed():
    w = World(step_up=None)
    iid, c = claimed(w)
    assert code(lambda: decide(w, c, iid, w.ticket(c, iid, "approved", CL, "ok"))) == "RQ-003"
    assert state(w, iid) == "claimed"


@pytest.mark.parametrize("answer", [False, 0, "ok"])
def test_redeemer_returning_anything_but_none_fails_closed(answer):
    w = World(step_up=lambda *a: answer)
    iid, c = claimed(w)
    assert code(lambda: decide(w, c, iid, "t")) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_redeemer_that_raises_fails_closed():
    def boom(*a):
        raise RuntimeError("store down")
    w = World(step_up=boom)
    iid, c = claimed(w)
    assert code(lambda: decide(w, c, iid, "t")) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_ticket_is_single_use(w):
    a, c = claimed(w)
    t = w.ticket(c, a, "approved", CL, "ok")
    digest = decision_digest("t-a", a, w.q._fold(a, "t-a").revision, content_digest(BP), "approved", CL, "ok")
    decide(w, c, a, t)
    # the successful decision consumed the ticket: the exact same binding is refused by the store
    with pytest.raises(IdentityError) as e:
        w.mfa.svc.redeem_step_up(c, t, DECIDE_ACTION, a, digest)
    assert e.value.code == "IDN-065"
    assert code(lambda: decide(w, c, a, t)) == "RQ-006"  # the item is decided: the state check refuses first


def test_ticket_for_another_item_refused_and_burned(w):
    a, _ = claimed(w, ref="x1")
    b, _ = claimed(w, ref="x2")
    c = w.claims("s-rev1")
    t = w.ticket(c, a, "approved", CL, "ok")
    assert code(lambda: decide(w, c, b, t)) == "RQ-003"
    assert code(lambda: decide(w, c, a, t)) == "RQ-003"  # the mismatch burned it
    assert state(w, a) == state(w, b) == "claimed"


def test_ticket_for_rejected_cannot_approve(w):
    iid, c = claimed(w)
    t = w.ticket(c, iid, "rejected", CL, "no")
    assert code(lambda: decide(w, c, iid, t, decision="approved", note="no")) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_ticket_for_another_note_or_checklist_refused(w):
    iid, c = claimed(w)
    t = w.ticket(c, iid, "changes_requested", CL, "fix the tax rows")
    assert code(lambda: decide(w, c, iid, t, decision="changes_requested", note="looks fine")) == "RQ-003"
    failed = dict(CL, **{next(iter(CL)): "fail"})
    t = w.ticket(c, iid, "changes_requested", CL, "fix")
    assert code(lambda: decide(w, c, iid, t, decision="changes_requested", note="fix", checklist=failed)) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_ticket_for_another_action_refused(w):
    iid, c = claimed(w)
    t = w.ticket(c, iid, "approved", CL, "ok", action="support.approve")
    assert code(lambda: decide(w, c, iid, t)) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_ticket_from_another_session_refused(w):
    iid, first = claimed(w)
    t = w.ticket(first, iid, "approved", CL, "ok")
    second = w.claims("s-rev1")
    assert code(lambda: decide(w, second, iid, t)) == "RQ-003"
    assert state(w, iid) == "claimed"


def test_refused_validation_does_not_spend_the_ticket(w):
    iid, c = claimed(w)
    t = w.ticket(c, iid, "approved", CL, "ok")
    assert code(lambda: w.q.decide(c, tenant_id="t-a", item_id=iid, decision="approved", checklist=CL, note="ok",
                                   current_content={"other": 1}, step_up_ticket=t)) == "RQ-008"
    assert decide(w, c, iid, t)["state"] == "approved"


def test_old_sign_in_with_a_fresh_ticket_decides(w):
    iid, _ = claimed(w)
    c = w.claims("s-rev1", auth_age=3000)  # the ticket is the step-up, not the sign-in time
    assert decide(w, c, iid, w.ticket(c, iid, "approved", CL, "ok"))["state"] == "approved"


def test_digest_fixed_vector():
    """Clients must reproduce this: compact JSON, raw UTF-8, checklist as [id, verdict] pairs sorted by id."""
    canonical = ('["review.decision/v1","t-a","i-1",2,"' + "a" * 64
                 + '","approved",[["a","pass"],["b","pass"]],"تم"]')
    got = decision_digest("t-a", "i-1", 2, "a" * 64, "approved", {"b": "pass", "a": "pass"}, "تم")
    assert got == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert got == "426a62a7248f0a8a420f0b7b25a3de693faaf1fd02d91d78322cbbd5489f773d"


@pytest.mark.parametrize("wait, ok", [(119, True), (120, False)])
def test_ticket_expires_at_120_seconds(w, wait, ok):
    iid, c = claimed(w)
    t = w.ticket(c, iid, "approved", CL, "ok")
    w.clock.t += wait
    if ok:
        assert decide(w, c, iid, t)["state"] == "approved"
    else:
        with pytest.raises(ReviewError) as e:
            decide(w, c, iid, t)
        assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")
        assert state(w, iid) == "claimed"


def test_ticket_minted_by_another_reviewer_refused(w):
    iid, c = claimed(w)
    other = w.claims("s-rev2")
    t = w.ticket(other, iid, "approved", CL, "ok")
    with pytest.raises(ReviewError) as e:
        decide(w, c, iid, t)
    assert (e.value.code, e.value.detail) == ("RQ-003", "IDN-065")
    assert state(w, iid) == "claimed"
