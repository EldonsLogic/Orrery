"""BPL-017: a person sees what the factory would refuse before approving, and an approval can be taken back and the request
opened again; an older sealed copy put back is noticed (Eldon on PR 921, items 56 and 60)."""
import copy
import threading

import pytest
from cr_support import (AGENT, CLERK, LATE, REVIEWER, RID, SECOND, T0, T1, T2, T3, TEN2, approve, ask, build, forge, gap,
                        good_draft)

from component_request import Actor, RequestError, labels_for
from component_request import codes as C

NEXT_DAY = "2026-11-21T16:00:00Z"
LATER = {"host_now": lambda: "2026-11-22T00:00:00Z"}
ITEM = {"part": "component", "code": "FDR-003", "reason": "route_to_human", "hits": ["role"], "way_out": "new_draft"}


def human(name, roles=("component_reviewer",), verified=True):
    return Actor("human", name, roles, verified)


def in_review(**kw):
    s, _ = build(**kw)
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    return s


def approved(**kw):
    s = in_review(**kw)
    approve(s, RID, T3)
    return s


def refused(code, fn):
    with pytest.raises(RequestError) as e:
        fn()
    assert e.value.code == code


# ---- a person sees the warning before approving (item 56) ------------------------------------------------------------
def test_nobody_approves_without_having_seen_the_warnings():
    s = in_review(warnings=lambda r: [dict(ITEM)])
    for seen in (None, "", "0" * 64, True, []):
        refused(C.WARNING_NOT_SEEN, lambda: s.approve(RID, SECOND, T3, seen=seen))
    assert s.get(RID)["approvals"] == []
    told = s.warnings(RID)
    assert told["items"] == [ITEM]
    s.approve(RID, SECOND, T3, seen=told["seen"])
    refused(C.WARNING_NOT_SEEN, lambda: s.approve(RID, REVIEWER, LATE))                 # the second person as well
    r = s.approve(RID, REVIEWER, LATE, seen=told["seen"])
    assert r["status"] == "approved"                                                    # a person may still say yes
    assert [h["detail"] for h in r["history"][-2:]] == [{"warnings": ["FDR-003"]}] * 2   # and the history says so


def test_the_warnings_seen_are_for_this_draft_and_this_list():
    found = [dict(ITEM)]
    s = in_review(warnings=lambda r: copy.deepcopy(found))
    old = s.warnings(RID)["seen"]
    found.append(dict(ITEM, code="FDR-012"))
    refused(C.WARNING_NOT_SEEN, lambda: s.approve(RID, SECOND, T3, seen=old))
    found.pop()
    s.reject(RID, SECOND, T3, "quality")
    s.reopen(RID, SECOND, T3)
    s._drafter.result["manifest"]["description"] = "Another text for the same list."
    s.draft(RID, T3, AGENT)
    s.submit_for_review(RID, T3, CLERK)
    refused(C.WARNING_NOT_SEEN, lambda: s.approve(RID, SECOND, T3, seen=old))


def test_without_warnings_nothing_has_to_be_confirmed():
    s = in_review(warnings=lambda r: [])
    assert s.warnings(RID)["items"] == [] and s.approve(RID, SECOND, T3)["history"][-1]["detail"] == {}


@pytest.mark.parametrize("check", [None, lambda r: None, lambda r: 1 / 0, lambda r: ["FDR-003"], lambda r: [{}],
                                   lambda r: [{"code": 3}], lambda r: [dict(ITEM, hits={1})]])
def test_a_check_that_is_missing_or_fails_approves_nothing(check):
    s = in_review(warnings=check)
    refused(C.CHECK_MISSING, lambda: s.warnings(RID))
    refused(C.CHECK_MISSING, lambda: s.approve(RID, SECOND, T3))
    assert s.get(RID)["approvals"] == []


@pytest.mark.parametrize("who,code", [(("founder-z", "founder-z"), C.SAME_APPROVER), (("person-1", "person-2"), C.FOUNDER_NEEDED)])
def test_two_approvals_at_the_same_moment_follow_the_same_rules(who, code):
    meet, said = threading.Barrier(2), []

    def check(record):
        try:
            meet.wait(0.5)                                      # both are past the rules before either is written down
        except threading.BrokenBarrierError:
            pass
        return []
    s = in_review(warnings=check)

    def give(name):
        try:
            said.append(s.approve(RID, human(name), T3)["status"])
        except RequestError as exc:
            said.append(exc.code)
    both = [threading.Thread(target=give, args=(w,)) for w in who]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert sorted(said) == sorted(["in_review", code]) and len(s.get(RID)["approvals"]) == 1


def test_the_check_gets_a_copy_and_needs_a_draft():
    s = in_review(warnings=lambda r: r["draft"]["manifest"].clear() or [])
    s.warnings(RID)
    assert s.get(RID)["draft"]["manifest"]["id"] == good_draft()["manifest"]["id"]
    s2, _ = build()
    ask(s2, gap(), T0)
    refused(C.BAD_TRANSITION, lambda: s2.warnings(RID))


# ---- an approval can be taken back (item 60) -------------------------------------------------------------------------
@pytest.mark.parametrize("who", [REVIEWER, SECOND, CLERK, human("somebody-else")])
def test_any_verified_reviewer_can_withdraw_an_approval_with_a_reason(who):
    s = approved()
    r = s.withdraw(RID, who, LATE, "mistake")
    assert r["status"] == "withdrawn" and r["decision"] == {"by": who.id, "at": LATE, "outcome": "withdrawn", "reason": "mistake"}
    last = r["history"][-1]
    assert (last["event"], last["actor"], last["from"], last["to"], last["detail"]) == (
        "withdrawn", who.id, "approved", "withdrawn", {"reason": "mistake"})
    assert len(r["approvals"]) == 2 and s.list("approved") == []


@pytest.mark.parametrize("who", [AGENT, human("x", roles=()), human("x", verified=False), None])
def test_only_a_verified_human_reviewer_withdraws(who):
    s = approved()
    refused(C.NOT_HUMAN, lambda: s.withdraw(RID, who, LATE, "mistake"))
    assert s.get(RID)["status"] == "approved"


@pytest.mark.parametrize("reason", [None, "", "because", ["mistake"]])
def test_a_withdrawal_needs_a_known_reason(reason):
    s = approved()
    refused(C.BAD_TRANSITION, lambda: s.withdraw(RID, REVIEWER, LATE, reason))
    assert s.get(RID)["status"] == "approved"


def test_only_an_approved_request_can_be_withdrawn():
    s = in_review()
    s.approve(RID, SECOND, T3)
    refused(C.BAD_TRANSITION, lambda: s.withdraw(RID, REVIEWER, LATE, "mistake"))
    approved_one = approved()
    approved_one.withdraw(RID, REVIEWER, LATE, "mistake")
    refused(C.BAD_TRANSITION, lambda: approved_one.withdraw(RID, REVIEWER, LATE, "mistake"))
    refused(C.BAD_TRANSITION, lambda: approved_one.approve(RID, REVIEWER, LATE))


def test_a_withdrawn_request_can_be_opened_again_and_starts_from_nothing():
    s = approved()
    s.withdraw(RID, REVIEWER, LATE, "new_facts")
    r = s.reopen(RID, REVIEWER, LATE)
    assert (r["status"], r["approvals"], r["decision"], r["draft"]) == ("requested", [], None, None)
    s.draft(RID, LATE, AGENT)
    s.submit_for_review(RID, LATE, CLERK)
    assert s.approve(RID, SECOND, LATE)["status"] == "in_review"                        # two new approvals
    assert s.approve(RID, REVIEWER, LATE)["status"] == "approved"


def test_a_withdrawn_request_is_closed_until_a_person_opens_it():
    s = approved()
    before = s.withdraw(RID, REVIEWER, LATE, "mistake")
    out = ask(s, gap(), LATE, tenant=TEN2)
    assert out["outcome"] == "duplicate" and out["request"] == before


def test_an_approval_can_be_given_and_taken_back_a_day_later():
    s = in_review(**LATER)
    s.approve(RID, SECOND, T3)
    assert s.approve(RID, REVIEWER, NEXT_DAY)["status"] == "approved"
    assert s.withdraw(RID, REVIEWER, "2026-11-21T23:00:00Z", "new_facts")["status"] == "withdrawn"


def test_taking_back_needs_no_list_of_founders_and_no_check():
    s = approved()
    s._founders = s._foresee = None
    assert s.withdraw(RID, REVIEWER, LATE, "mistake")["status"] == "withdrawn"


# ---- an older sealed copy that is put back ---------------------------------------------------------------------------
@pytest.mark.parametrize("then", [lambda s: s.withdraw(RID, REVIEWER, LATE, "mistake"),
                                  lambda s: (s.withdraw(RID, REVIEWER, LATE, "mistake"), s.reopen(RID, REVIEWER, LATE))])
def test_the_approved_copy_put_back_after_a_withdrawal_is_noticed(then):
    s = approved()
    old = copy.deepcopy(s._records[RID])
    then(s)
    s._records[RID] = old
    refused(C.NOT_LATEST, lambda: s.get(RID))
    refused(C.NOT_LATEST, lambda: s.withdraw(RID, REVIEWER, LATE, "mistake"))
    assert s.list() == [] and s.invalid() == [(RID, C.NOT_LATEST)]


def test_an_older_copy_with_one_approval_is_noticed_too():
    s = in_review()
    s.approve(RID, SECOND, T3)
    old = copy.deepcopy(s._records[RID])
    s.reject(RID, REVIEWER, LATE, "out_of_scope")
    s._records[RID] = old
    refused(C.NOT_LATEST, lambda: s.approve(RID, REVIEWER, LATE))


def test_a_record_the_store_has_no_mark_for_is_not_trusted():
    s, other = approved(), build()[0]
    other._records.update(copy.deepcopy(s._records))                                    # same key, another store
    refused(C.NOT_LATEST, lambda: other.get(RID))


def test_the_latest_copy_and_one_sealed_again_are_read():
    s = approved()
    s._records[RID] = copy.deepcopy(s._records[RID])
    assert s.get(RID)["status"] == "approved"
    forge(s, RID, lambda r: None, reseal=True)
    assert s.get(RID)["status"] == "approved"


def test_the_new_codes_and_the_status_have_texts_in_both_languages():
    from component_request import label
    for code in (C.WARNING_NOT_SEEN, C.CHECK_MISSING, C.NOT_LATEST):
        text = labels_for(code)
        assert len(text["en"]) > 40 and any("\u0600" < c < "\u06ff" for c in text["ar"])
    assert label("status.withdrawn", "en") and label("status.withdrawn", "ar")
