"""BPL-016: a component request is approved by two different people, one of them a founder (Q-420)."""
import pytest
from cr_support import (AGENT, CLERK, FOUNDER_B, LATE, REVIEWER, RID, SECOND, T0, T1, T2, T3, TEN2, approve, ask, build, forge,
                        gap, good_draft)

from component_request import Actor, RequestError
from component_request import codes as C


def human(name, roles=("component_reviewer",), verified=True):
    return Actor("human", name, roles, verified)


def in_review(**kw):
    s, _ = build(**kw)
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    return s


def refused(code, fn):
    with pytest.raises(RequestError) as e:
        fn()
    assert e.value.code == code


def test_one_approval_leaves_the_request_in_review():
    s = in_review()
    r = s.approve(RID, SECOND, T3)
    assert (r["status"], r["decision"]) == ("in_review", None)
    assert [(a["by"], a["at"]) for a in r["approvals"]] == [("reviewer-c", T3)]
    last = r["history"][-1]
    assert (last["event"], last["actor"], last["actor_kind"], last["to"]) == ("approval_recorded", "reviewer-c", "human", "in_review")


def test_the_second_approval_by_another_person_approves():
    s = in_review()
    s.approve(RID, SECOND, T3)
    r = s.approve(RID, REVIEWER, LATE)
    assert r["status"] == "approved" and [a["by"] for a in r["approvals"]] == ["reviewer-c", "founder-b"]
    assert (r["decision"]["by"], r["decision"]["at"]) == ("founder-b", LATE) and r["history"][-1]["event"] == "approved"
    assert all(a["draft_digest"] == r["draft_digest"] and a["need"] == r["need"] for a in r["approvals"])


@pytest.mark.parametrize("again", ["reviewer-c", "Reviewer-C"])
def test_the_same_person_cannot_give_both_approvals(again):
    s = in_review()
    s.approve(RID, SECOND, T3)
    refused(C.SAME_APPROVER, lambda: s.approve(RID, human(again), LATE))
    assert s.get(RID)["status"] == "in_review" and len(s.get(RID)["approvals"]) == 1


def test_two_people_who_are_not_founders_are_not_enough():
    s = in_review()
    s.approve(RID, SECOND, T3)
    refused(C.FOUNDER_NEEDED, lambda: s.approve(RID, human("reviewer-d"), LATE))
    assert len(s.get(RID)["approvals"]) == 1
    assert s.approve(RID, REVIEWER, LATE)["status"] == "approved"      # a founder can still finish it


def test_the_founder_may_be_the_first_of_the_two():
    s = in_review()
    s.approve(RID, FOUNDER_B, T3)
    assert s.approve(RID, SECOND, LATE)["status"] == "approved"


def test_a_founder_is_someone_the_host_lists_now_never_a_role_or_a_name():
    listed = ["founder-b"]
    s = in_review(founders=lambda: listed)
    s.approve(RID, SECOND, T3)
    listed.clear()                                                      # founder-b stopped being one in between
    refused(C.FOUNDER_NEEDED, lambda: s.approve(RID, human("founder-b", ("component_reviewer", "founder")), LATE))


def test_a_founder_who_left_before_the_second_approval_no_longer_counts():
    listed = ["founder-b", "founder-z"]
    s = in_review(founders=lambda: listed)
    s.approve(RID, REVIEWER, T3)
    listed.remove("founder-b")
    refused(C.FOUNDER_NEEDED, lambda: s.approve(RID, SECOND, LATE))
    assert s.get(RID)["status"] == "in_review"
    assert s.approve(RID, human("founder-z"), LATE)["status"] == "approved"      # a founder of today can still finish it


# ---- an id is matched whole: a line break at its end is not another person ----------------------------------------------
def test_a_line_break_does_not_make_a_second_person():
    s = in_review()
    s.approve(RID, REVIEWER, T3)
    refused(C.NOT_HUMAN, lambda: s.approve(RID, human("founder-b\n"), LATE))
    assert s.get(RID)["status"] == "in_review" and len(s.get(RID)["approvals"]) == 1


@pytest.mark.parametrize("who", ["founder-a\n", "discovery-agent\n"])           # who submitted it; who asked for it
def test_a_line_break_does_not_hide_a_person_who_may_not_approve(who):
    s = in_review()
    refused(C.NOT_HUMAN, lambda: s.approve(RID, human(who), T3))
    assert s.get(RID)["approvals"] == []


def test_every_step_that_takes_a_person_or_a_time_matches_it_whole():
    s, _ = build()
    refused(C.MALFORMED_INTAKE, lambda: ask(s, gap(), T0, subject="discovery-agent\n"))
    refused(C.MALFORMED_INTAKE, lambda: ask(s, gap(), T0, tenant="tenant-aaa1\n"))
    refused(C.BAD_CLOCK, lambda: ask(s, gap(), T0 + "\n"))
    ask(s, gap(), T0)
    refused(C.NOT_HUMAN, lambda: s.draft(RID, T1, Actor("agent", "drafter-x\n")))
    s.draft(RID, T1, AGENT)
    refused(C.NOT_HUMAN, lambda: s.submit_for_review(RID, T2, human("founder-a\n")))
    refused(C.NOT_HUMAN, lambda: s.attest_generalisable(RID, human("attester-1\n"), T2))


def test_evidence_with_a_line_break_does_not_count():
    s, _ = build()
    bad = [{"kind": "blueprint", "id": "/entities/13\n"}, {"kind": "provenance", "id": "interview:turn-013\n"}]
    r = ask(s, gap(evidence=bad), T0)["request"]
    assert not any(r["tenants"].values())


@pytest.mark.parametrize("founders", [None, lambda: [], lambda: None, lambda: 1 / 0, lambda: "founder-b", lambda: ["founder-b", 5]])
def test_without_a_readable_founder_list_nothing_is_approved(founders):
    s = in_review(founders=founders)
    refused(C.FOUNDER_NEEDED, lambda: s.approve(RID, REVIEWER, T3))
    assert s.get(RID)["approvals"] == []


@pytest.mark.parametrize("who,code", [(CLERK, C.SELF_APPROVAL), (human("discovery-agent"), C.SELF_APPROVAL),
                                      (AGENT, C.NOT_HUMAN), (human("x", verified=False), C.NOT_HUMAN), (human("x", ()), C.NOT_HUMAN)])
def test_the_second_approver_passes_the_same_checks_as_the_first(who, code):
    s = in_review()
    s.approve(RID, REVIEWER, T3)
    refused(code, lambda: s.approve(RID, who, LATE))
    assert s.get(RID)["status"] == "in_review"


def test_who_attested_may_not_approve_and_who_approved_may_not_attest():
    s = in_review()
    s.attest_generalisable(RID, human("attester-1"), T3)
    s.approve(RID, SECOND, T3)
    refused(C.SELF_APPROVAL, lambda: s.approve(RID, human("attester-1"), LATE))
    refused(C.SELF_APPROVAL, lambda: s.attest_generalisable(RID, SECOND, LATE))
    assert s.approve(RID, REVIEWER, LATE)["status"] == "approved"


# ---- everyone who asked and everyone who attested, not only the latest ---------------------------------------------------
def test_an_earlier_attester_of_generalisation_may_not_approve():
    s = in_review()
    s.attest_generalisable(RID, human("Attester-1"), T3)
    s.attest_generalisable(RID, human("attester-2"), T3)
    for who in ("attester-1", "Attester-1", "attester-2"):
        refused(C.SELF_APPROVAL, lambda: s.approve(RID, human(who), LATE))
    assert approve(s, RID, LATE)["status"] == "approved"


def test_who_attested_before_a_reopen_may_not_approve_after_it():
    result = good_draft()
    result["spec"]["fields"][0]["type"] = "integer"                             # parks the draft: a person attests it
    s, d = build(result=result)
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.attest_risk_class(RID, human("attester-1"), "plain", T1)
    s.submit_for_review(RID, T2, CLERK)
    s.reject(RID, SECOND, T2, "quality")
    s.reopen(RID, SECOND, T2)
    d.result = good_draft()
    s.draft(RID, T3, AGENT)
    s.submit_for_review(RID, T3, CLERK)
    assert s.get(RID)["classification"]["draft_attested_by"] is None
    refused(C.SELF_APPROVAL, lambda: s.approve(RID, human("attester-1"), LATE))
    assert approve(s, RID, LATE)["status"] == "approved"


@pytest.mark.parametrize("parked", [False, True])                               # the draft proves plain at once, or a person attests it
@pytest.mark.parametrize("who", ["reviewer-d", "founder-c"])
@pytest.mark.parametrize("part", ["drafted", "submitted"])
def test_who_drafted_or_submitted_before_a_reopen_may_not_approve_after_it(part, who, parked):
    result = good_draft()
    if parked:
        result["spec"]["fields"][0]["type"] = "integer"
    s, d = build(result=result)
    ask(s, gap(), T0)
    s.draft(RID, T1, human(who) if part == "drafted" else AGENT)
    if parked:
        s.attest_risk_class(RID, human("attester-1"), "plain", T1)
    s.submit_for_review(RID, T2, human(who) if part == "submitted" else CLERK)
    s.reject(RID, SECOND, T2, "quality")
    s.reopen(RID, SECOND, T2)
    d.result = good_draft()
    s.draft(RID, T3, AGENT)
    s.submit_for_review(RID, T3, CLERK)
    refused(C.SELF_APPROVAL, lambda: s.approve(RID, human(who.capitalize()), LATE))
    assert approve(s, RID, LATE)["status"] == "approved"


@pytest.mark.parametrize("evidence", [None, []])                                # brings something new; brings nothing
def test_everyone_who_asked_for_the_same_need_is_a_requester(evidence):
    s = in_review()
    for _ in range(2):                                                          # asking again adds no second entry
        ask(s, gap(evidence=evidence), T3, TEN2, subject="reviewer-d")
    r = s.get(RID)
    assert [h["actor"] for h in r["history"]].count("reviewer-d") == 1 and r["requested_by"] == "discovery-agent"
    for step in (lambda: s.approve(RID, human("Reviewer-D"), LATE), lambda: s.reject(RID, human("reviewer-d"), LATE, "quality"),
                 lambda: s.attest_generalisable(RID, human("reviewer-d"), LATE)):
        refused(C.SELF_APPROVAL, step)
    assert approve(s, RID, LATE)["status"] == "approved"


@pytest.mark.parametrize("who", ["reviewer-d", "founder-a"])                    # founder-a submitted it as well
def test_who_asked_for_a_rejected_request_may_not_approve_it_after_a_reopen(who):
    s = in_review()
    s.reject(RID, REVIEWER, T3, "quality")
    before = s.get(RID)
    after = ask(s, gap(), T3, TEN2, subject=who)["request"]
    assert (after["status"], after["tenants"]) == ("rejected", before["tenants"])
    s.reopen(RID, REVIEWER, T3)
    s.draft(RID, T3, AGENT)
    s.submit_for_review(RID, T3, human("clerk-2"))
    refused(C.SELF_APPROVAL, lambda: s.approve(RID, human(who), LATE))


def test_a_new_person_who_asks_does_not_touch_an_approved_or_a_refused_request():
    s = in_review()
    approved = approve(s, RID, T3)
    assert ask(s, gap(), LATE, TEN2, subject="reviewer-d")["request"] == approved == s.get(RID)
    refused_one = ask(s, gap(ref="payroll_run"), T3)["request"]
    assert ask(s, gap(ref="payroll_run"), LATE, TEN2, subject="reviewer-d")["request"] == refused_one


def test_an_approver_who_asks_for_the_same_need_afterwards_does_not_count():
    s = in_review()
    s.approve(RID, SECOND, T3)
    ask(s, gap(), T3, TEN2, subject="reviewer-c")
    refused(C.SELF_APPROVAL, lambda: s.approve(RID, REVIEWER, LATE))
    s.reject(RID, REVIEWER, LATE, "other")                                      # the way out
    assert s.reopen(RID, REVIEWER, LATE)["status"] == "requested"


def test_the_founder_list_is_compared_without_capitals():
    s = in_review(founders=lambda: ("Founder-B",))
    s.approve(RID, SECOND, T3)
    assert s.founder_ids() == {"founder-b"} and s.approve(RID, REVIEWER, LATE)["status"] == "approved"


def test_a_reopened_request_starts_with_no_approvals():
    s = in_review()
    s.approve(RID, SECOND, T3)
    s.reject(RID, REVIEWER, LATE, "quality")
    assert s.reopen(RID, REVIEWER, LATE)["approvals"] == []


def test_an_approval_written_into_the_store_without_the_key_is_not_counted():
    s = in_review()
    forge(s, RID, lambda r: r["approvals"].append({"by": "reviewer-c", "at": T3}))
    refused(C.INTEGRITY, lambda: s.approve(RID, REVIEWER, LATE))


def test_a_record_of_the_one_approver_format_is_not_read():
    s = in_review()
    approve(s, RID, T3)
    forge(s, RID, lambda r: (r.pop("approvals"), r.update(schema="1")), reseal=True)
    refused(C.RECORD_INVALID, lambda: s.get(RID))
