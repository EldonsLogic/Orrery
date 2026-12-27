"""BPL-017: the warnings check is asked, and an approval is taken back, while other people go on working. The order is fixed
with events, as in `test_overlapping_changes.py`."""
import pytest
from cr_support import AGENT, CLERK, LATE, REVIEWER, RID, SECOND, T0, T1, T2, T3, TEN2, approve, ask, build, gap
from test_overlapping_changes import FOUNDER_Z, Lock, by, first, said  # noqa: F401  (`first` is a fixture)

from component_request import Actor
from component_request import codes as C

ITEM = {"part": "component", "code": "FDR-003", "reason": "route_to_human", "hits": ["role"], "way_out": "new_draft"}
NOTE = gap(ref="visit_note")
B = "CR-" + NOTE["request_key"]


def human(name):
    return Actor("human", name, ("component_reviewer",), True)


def review(s, at=T0):
    """One request, asked for or opened again, up to the review."""
    s.draft(RID, max(at, T1), AGENT)
    s.submit_for_review(RID, max(at, T2), CLERK)


def in_review(**kw):
    s, _ = build(**kw)
    ask(s, gap(), T0)
    review(s)
    return s


def approved(**kw):
    s = in_review(**kw)
    approve(s, RID, T3)
    return s


# ---- approvals, while the warnings check answers -------------------------------------------------------------------------
@pytest.mark.parametrize("late,early,code", [("founder-z", "founder-z", C.SAME_APPROVER), ("person-1", "person-2", C.FOUNDER_NEEDED)])
def test_an_approval_given_while_the_warnings_are_looked_up_counts(first, late, early, code):  # noqa: F811
    s = in_review(warnings=first.host([]))
    first.start(lambda: s.approve(RID, human(late), T3))
    assert said(lambda: s.approve(RID, human(early), T3)) == "in_review"
    assert first.finish() == code
    assert (s.get(RID)["status"], by(s), s.invalid()) == ("in_review", [early], [])


def test_an_approval_does_not_reach_a_request_that_was_withdrawn_and_opened_again(first):  # noqa: F811
    """The new draft is the same text, so digest and `seen` fit: only that the request went on tells the two apart."""
    s = in_review(warnings=first.host([ITEM]))
    seen = s.warnings(RID)["seen"]
    first.start(lambda: s.approve(RID, FOUNDER_Z, LATE, seen=seen))
    for who in (SECOND, REVIEWER):
        s.approve(RID, who, T3, seen=seen)
    s.withdraw(RID, CLERK, LATE, "mistake")
    s.reopen(RID, CLERK, LATE)
    review(s, LATE)
    assert s.warnings(RID)["seen"] == seen
    assert first.finish() == C.BAD_TRANSITION
    assert (s.get(RID)["status"], by(s)) == ("in_review", [])


@pytest.mark.parametrize("slow", ["founders", "warnings"])
def test_a_withdrawal_does_not_wait_for_the_host_of_another_approval(first, slow):  # noqa: F811
    s = approved()
    s._drafter.result["manifest"]["provides"][0]["artifacts"][0]["ref"] = "visit_note"
    s._drafter.result["spec"]["fields"] = [dict(f, entity="visit_note") for f in s._drafter.result["spec"]["fields"]]
    ask(s, NOTE, T3)
    s.draft(B, T3, AGENT)
    s.submit_for_review(B, T3, CLERK)
    setattr(s, *{"founders": ("_founders", first.host(("founder-b",))), "warnings": ("_foresee", first.host([]))}[slow])
    first.start(lambda: s.approve(B, SECOND, LATE))
    assert said(lambda: s.withdraw(RID, REVIEWER, LATE, "mistake")) == "withdrawn" and first.thread.is_alive()
    assert first.finish() == "in_review" and s.invalid() == []


# ---- a withdrawal, and the mark of the latest version --------------------------------------------------------------------
def test_two_withdrawals_at_the_same_moment_are_one():
    s = approved()
    s._lock = Lock(lambda: s.withdraw(RID, SECOND, LATE, "new_facts"))      # after the other has read the record
    assert said(lambda: s.withdraw(RID, REVIEWER, LATE, "mistake")) == C.BAD_TRANSITION
    r = s.get(RID)
    assert (r["decision"]["by"], r["decision"]["reason"]) == ("reviewer-c", "new_facts") and s.invalid() == []
    assert [h["event"] for h in r["history"]].count("withdrawn") == 1


def test_a_change_that_is_refused_marks_nothing_as_the_latest_version():
    s = in_review()
    s._lock = Lock(lambda: s.approve(RID, FOUNDER_Z, T3))
    assert said(lambda: s.approve(RID, SECOND, T3)) == C.BAD_TRANSITION
    assert s._latest == {RID: s._records[RID]["seal"]} and s.approve(RID, SECOND, T3)["status"] == "approved"


def test_a_reader_never_sees_a_new_record_with_the_mark_of_the_old_one(first):  # noqa: F811
    s = in_review()
    stop = first.host(None)

    class Marks(dict):
        def __setitem__(self, k, v):                            # the record is stored, its mark not yet: the change stops here
            stop()
            super().__setitem__(k, v)
    s._latest, s._lock = Marks(s._latest), Lock(None)
    first.start(lambda: s.approve(RID, SECOND, T3))
    s._lock.sneak = first.go.set                                # goes on only when the reader waits for the lock
    assert by(s) == ["reviewer-c"]
    assert first.finish() == "in_review"


def test_a_record_that_changes_while_it_is_read_is_read_again():
    s = approved()
    mac = s._mac

    def meanwhile(rec):                                         # the record is read, its mark not yet
        s._mac = mac
        s.withdraw(RID, REVIEWER, LATE, "mistake")
        return mac(rec)
    s._mac = meanwhile
    assert s.get(RID)["status"] == "withdrawn"


# ---- who asks while the request is approved --------------------------------------------------------------------------------
def opened_again(s):
    s.reopen(RID, CLERK, LATE)
    review(s, LATE)
    return s


@pytest.mark.parametrize("who", [REVIEWER, SECOND, human("reviewer-d")])
def test_who_asked_while_it_was_approved_may_not_approve_after_a_withdrawal_and_a_reopen(who):
    s = approved()
    before = s.get(RID)
    out = ask(s, gap(), LATE, TEN2, subject=who.id.title())
    assert out["outcome"] == "duplicate" and out["request"] == before == s.get(RID)         # the approval is not touched
    s.withdraw(RID, CLERK, LATE, "new_facts")
    opened_again(s)
    for _ in range(2):                                          # the second time: approved, withdrawn and opened again once more
        assert said(lambda: s.approve(RID, who, LATE)) == C.SELF_APPROVAL
        others = [p for p in (human("person-1"), FOUNDER_Z) if p != who]
        assert [said(lambda p=p: s.approve(RID, p, LATE)) for p in others] == ["in_review", "approved"]
        s.withdraw(RID, CLERK, LATE, "new_facts")
        opened_again(s)
    asked = [h for h in s.get(RID)["history"] if h["event"] == "requested" and h["actor"] == who.id.title()]
    assert len(asked) == 1 and asked[0]["detail"]["asked_at"] == LATE and len(asked[0]["detail"]["tenant"]) == 24


def test_who_asks_while_the_approval_is_being_withdrawn_is_kept():
    s = approved()
    s._lock = Lock(lambda: ask(s, gap(), LATE, TEN2, subject="founder-b"))                  # the withdrawal has read the record
    assert said(lambda: s.withdraw(RID, CLERK, LATE, "mistake")) == "withdrawn"
    assert said(lambda: opened_again(s).approve(RID, REVIEWER, LATE)) == C.SELF_APPROVAL


def test_who_asks_just_after_the_withdrawal_is_told_to_ask_again():
    s = approved()
    s._lock = Lock(lambda: s.withdraw(RID, CLERK, LATE, "mistake"))                         # the one who asks has read the record
    again = lambda: ask(s, gap(), LATE, TEN2, subject="founder-b")["request"]  # noqa: E731
    assert said(again) == C.BAD_TRANSITION and s._asked_since == {}
    assert said(again) == "withdrawn" and s.get(RID)["history"][-1]["actor"] == "founder-b"
    assert said(lambda: opened_again(s).approve(RID, REVIEWER, LATE)) == C.SELF_APPROVAL


def test_a_person_the_history_names_already_is_not_written_down_twice():
    s = approved()
    ask(s, gap(), LATE)
    s.withdraw(RID, CLERK, LATE, "mistake")
    assert [h["event"] for h in s.reopen(RID, CLERK, LATE)["history"]].count("requested") == 1 and s._asked_since == {}
