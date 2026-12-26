"""BPL-016: a component request is approved by two different people, one of them a founder (Q-420, Eldon 2026-12-24)."""
import pytest
from cr_support import AGENT, CLERK, FOUNDER_B, LATE, REVIEWER, RID, SECOND, T0, T1, T2, T3, approve, ask, build, forge, gap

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
