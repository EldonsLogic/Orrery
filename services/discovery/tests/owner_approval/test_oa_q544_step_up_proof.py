"""Q-541 / Q-544: before any decision is sealed the host proves a live step-up through the non-consuming
`identity.step_up_available(claims)`; the proof is recorded in the sealed decision. A session without one seals nothing,
spends nothing and burns no try."""
import pytest

from owner_approval import OwnerApprovalError

from support import BP, T, Claims, approve, build, seen


def refused(fn, *a, **k):
    with pytest.raises(OwnerApprovalError) as e:
        fn(*a, **k)
    return e.value.code, e.value.detail


def decide(svc, claims, decision, reason):
    sb, sq = seen(svc, claims)
    return svc.decide(claims, tenant_id=T, blueprint_id=BP, decision=decision, reason=reason, note="",
                      seen_blueprint_digest=sb, seen_quote_digest=sq)


@pytest.mark.parametrize("answer", [False, None, 1, 0, "yes", "True", [True], RuntimeError("store down")])
def test_no_live_step_up_seals_nothing(answer):
    svc, w, ident = build()
    ident.available = answer
    claims = Claims()
    before = claims.uses
    assert refused(approve, svc, claims) == ("OA-003", "step_up")
    assert refused(decide, svc, claims, "reject", "not_for_us") == ("OA-003", "step_up")
    assert refused(decide, svc, claims, "request_changes", "unclear") == ("OA-003", "step_up")
    assert svc._log.read(T, BP) == ()           # nothing sealed
    assert w.calls == []                        # the gate is never asked
    assert claims.uses == before                # no step-up consumed by the flow


def test_the_check_gets_the_callers_own_claims():
    svc, w, ident = build()
    seen_claims = []
    ident.available = lambda c: seen_claims.append(c) or True
    claims = Claims()
    approve(svc, claims)
    assert seen_claims and all(c is claims for c in seen_claims)


def test_refused_attempts_do_not_burn_the_try_cap():
    svc, w, ident = build()
    ident.available = False
    for _ in range(8):
        assert refused(approve, svc, Claims())[0] == "OA-003"
    ident.available = True
    assert approve(svc, Claims())["state"] == "approved"


@pytest.mark.parametrize("decision,reason", [("approve", "agree"), ("reject", "not_for_us"), ("request_changes", "unclear")])
def test_the_proof_is_sealed_in_the_decision(decision, reason):
    svc, w, ident = build()
    if decision == "approve":
        approve(svc, Claims())
    else:
        decide(svc, Claims(), decision, reason)
    recs = [r for r in svc._log.read(T, BP) if r["body"]["type"] == "decision"]
    assert len(recs) == 1 and recs[0]["body"]["data"]["stepUp"] == "available"


def test_a_sealed_decision_without_the_proof_is_damaged():
    """The fold reads the proof back: a decision record without it (or with another value) is OA-009."""
    svc, w, ident = build()
    approve(svc, Claims())
    recs = svc._log.read(T, BP)
    for bad in ({}, {"stepUp": True}, {"stepUp": "none"}):
        body = dict(recs[0]["body"], data={k: v for k, v in recs[0]["body"]["data"].items() if k != "stepUp"} | bad)
        with pytest.raises(OwnerApprovalError) as e:
            svc._fold(T, BP, [dict(recs[0], body=body)])
        assert e.value.code == "OA-009"


def test_reading_needs_no_step_up():
    svc, w, ident = build()
    ident.available = False
    assert svc.review(Claims(), tenant_id=T, blueprint_id=BP)["schema"] == "owner_approval/1"


@pytest.mark.parametrize("decision,reason", [("reject", "not_for_us"), ("request_changes", "unclear")])
def test_a_hint_that_passes_but_a_consumption_that_fails_seals_nothing_at_draft(decision, reason):
    """Not forwarded (draft): the flow's own consumption is the authority; when it fails nothing is sealed (ADR-0124)."""
    svc, w, ident = build()
    ident.available = True          # the host's hint passed
    claims = Claims(uses=0)         # but there is no step-up left to consume
    assert refused(decide, svc, claims, decision, reason)[0] == "OA-003"
    assert svc._log.read(T, BP) == ()   # nothing sealed
    assert w.calls == []                # no gate call
    assert svc.status(T, BP)["state"] == "awaiting"
