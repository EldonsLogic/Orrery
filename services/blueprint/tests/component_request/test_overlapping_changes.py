"""BPL-016: changes that overlap. The host's founder list and the drafting model are asked while other people go on working,
and each change is stored whole or not at all. The order is fixed with events, never with a sleep."""
import copy
import json
import threading

import pytest
from cr_support import AGENT, CLERK, LATE, REVIEWER, RID, SECOND, T0, T1, T2, T3, TEN2, ask, build, gap, good_draft

from component_request import Actor, RequestError
from component_request import codes as C

FOUNDERS = ("founder-a", "founder-b", "founder-z")
FOUNDER_Z = Actor("human", "founder-z", ("component_reviewer",), True)
OTHER = json.loads(json.dumps(good_draft(), ensure_ascii=False).replace('"en": "', '"en": "Second '))


def said(fn):
    try:
        return fn()["status"]
    except RequestError as e:
        return e.code


class Stopped:
    """One call in a thread of its own, which stops inside the host's code until `finish` lets it go on."""
    def __init__(self):
        self.inside, self.go, self.test = threading.Event(), threading.Event(), threading.current_thread()

    def host(self, answer):
        """What the host answers: at once to the test, and to the stopped call only when the test lets it."""
        def fn(*_):
            if threading.current_thread() is not self.test:
                self.inside.set()
                if not self.go.wait(10):
                    raise RuntimeError("never let go")
            return copy.deepcopy(answer)
        return fn

    def start(self, fn):
        def run():
            self.said = said(fn)
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        assert self.inside.wait(10)

    def finish(self):
        self.go.set()
        self.thread.join(10)
        assert not self.thread.is_alive()
        return self.said


@pytest.fixture
def first():
    c = Stopped()
    yield c
    c.go.set()                                                  # a red test must not leave a thread behind


def in_review(first):
    s, _ = build(founders=first.host(FOUNDERS))
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    return s


def by(s):
    return [a["by"] for a in s.get(RID)["approvals"]]


# ---- approvals ----------------------------------------------------------------------------------------------------------
def test_two_approvals_of_one_person_at_the_same_moment_are_one_approval(first):
    s = in_review(first)
    first.start(lambda: s.approve(RID, REVIEWER, T3))
    assert said(lambda: s.approve(RID, REVIEWER, T3)) == "in_review"
    assert first.finish() == C.SAME_APPROVER
    assert (s.get(RID)["status"], by(s)) == ("in_review", ["founder-b"])


def test_a_third_approval_that_comes_too_late_leaves_the_approved_record_as_it_is(first):
    s = in_review(first)
    s.approve(RID, SECOND, T3)
    first.start(lambda: s.approve(RID, REVIEWER, T3))
    assert said(lambda: s.approve(RID, FOUNDER_Z, T3)) == "approved"
    before = s.get(RID)
    assert first.finish() == C.BAD_TRANSITION
    assert s.invalid() == [] and s.get(RID) == before and by(s) == ["reviewer-c", "founder-z"]


def test_two_people_who_approve_at_the_same_moment_are_the_two_approvers(first):
    s = in_review(first)
    first.start(lambda: s.approve(RID, SECOND, T3))
    assert said(lambda: s.approve(RID, REVIEWER, T3)) == "in_review"
    assert first.finish() == "approved"
    r = s.get(RID)
    assert by(s) == ["founder-b", "reviewer-c"] and r["decision"]["by"] == "reviewer-c"
    assert [h["event"] for h in r["history"]][-2:] == ["approval_recorded", "approved"]


def test_two_people_at_the_same_moment_still_need_a_founder(first):
    s = in_review(first)
    first.start(lambda: s.approve(RID, SECOND, T3))
    s.approve(RID, Actor("human", "reviewer-d", ("component_reviewer",), True), T3)
    assert first.finish() == C.FOUNDER_NEEDED
    assert (s.get(RID)["status"], by(s)) == ("in_review", ["reviewer-d"])


def test_an_approval_does_not_reach_a_request_that_was_rejected_meanwhile(first):
    s = in_review(first)
    first.start(lambda: s.approve(RID, SECOND, T3))
    s.reject(RID, REVIEWER, T3, "quality")
    before = s.get(RID)
    assert first.finish() == C.BAD_TRANSITION
    assert s.get(RID) == before and before["approvals"] == []


def test_an_approval_does_not_reach_a_draft_that_replaced_the_one_it_was_given_for(first):
    s = in_review(first)
    first.start(lambda: s.approve(RID, SECOND, T3))
    s.reject(RID, REVIEWER, T3, "quality")
    s.reopen(RID, REVIEWER, T3)
    s._drafter.result = OTHER
    s.draft(RID, T3, AGENT)
    s.submit_for_review(RID, T3, CLERK)
    assert first.finish() == C.BAD_TRANSITION
    assert (s.get(RID)["status"], by(s)) == ("in_review", [])


# ---- the store: a change is kept only when the stored record is still the one it was made from ---------------------------
class Lock:
    """The store's lock; `sneak` runs just before it is taken for the first time."""
    def __init__(self, sneak):
        self.lock, self.sneak = threading.Lock(), sneak

    def __enter__(self):
        sneak, self.sneak = self.sneak, None
        if sneak:
            sneak()
        self.lock.acquire()

    def __exit__(self, *_):
        self.lock.release()


@pytest.mark.parametrize("change", [lambda s: s.approve(RID, SECOND, T3), lambda s: s.reject(RID, SECOND, T3, "quality"),
                                    lambda s: s.attest_generalisable(RID, SECOND, T3),
                                    lambda s: ask(s, gap(), T3, TEN2)["request"]])
def test_a_change_made_from_an_older_version_is_not_stored(change):
    s, _ = build()
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    s._lock = Lock(lambda: s.approve(RID, FOUNDER_Z, T3))       # after `change` has read the record, before it is stored
    assert said(lambda: change(s)) == C.BAD_TRANSITION
    assert s.invalid() == [] and by(s) == ["founder-z"] and s.get(RID)["history"][-1]["event"] == "approval_recorded"
    assert len(s.get(RID)["tenants"]) == 1


def test_nobody_gets_between_the_comparison_and_the_store(first):
    s = in_review(first)
    s._founders = lambda: FOUNDERS
    stop = first.host(None)

    class Records(dict):
        def __setitem__(self, k, v):                            # compared, not yet stored: the started call stops here
            stop()
            super().__setitem__(k, v)
    s._records, s._lock = Records(s._records), Lock(None)
    first.start(lambda: s.approve(RID, SECOND, T3))
    s._lock.sneak = first.go.set                                # goes on only when the other change waits for the lock
    assert said(lambda: s.approve(RID, REVIEWER, T3)) == C.BAD_TRANSITION
    assert first.finish() == "in_review" and by(s) == ["reviewer-c"]


def test_two_first_requests_for_one_need_at_the_same_moment_keep_the_first():
    s, _ = build()
    s._lock = Lock(lambda: ask(s, gap(), T0))
    assert said(lambda: ask(s, gap(), T0, TEN2)["request"]) == C.BAD_TRANSITION
    assert len(s.get(RID)["tenants"]) == 1
    assert ask(s, gap(), T0, TEN2)["outcome"] == "duplicate" and len(s.get(RID)["tenants"]) == 2


def test_a_change_that_fails_half_way_leaves_the_stored_record_as_it_was():
    s, _ = build()
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    before, seal = s.get(RID), s._seal
    s._seal = lambda rec: 1 / 0                                 # fails after the approval is written into the copy
    with pytest.raises(ZeroDivisionError):
        s.approve(RID, SECOND, T3)
    s._seal = seal
    assert s.get(RID) == before


# ---- drafts: the model takes its time -----------------------------------------------------------------------------------
def requested(first, answer):
    s, d = build()
    ask(s, gap(), T0)
    d.draft = first.host(answer)
    return s, d


@pytest.mark.parametrize("answer", [good_draft(), None])
def test_two_drafts_of_one_request_at_the_same_moment_give_one_draft(first, answer):
    s, d = requested(first, answer)
    first.start(lambda: s.draft(RID, T1, AGENT))
    d.draft = lambda brief: copy.deepcopy(OTHER)
    assert s.draft(RID, T1, AGENT)["status"] == "drafted"
    before = s.get(RID)
    assert first.finish() == C.BAD_TRANSITION
    assert s.invalid() == [] and s.get(RID) == before
    assert before["draft"]["manifest"]["name"]["en"].startswith("Second")


def test_evidence_that_comes_while_the_model_answers_is_kept_and_so_is_the_draft(first):
    s, _ = requested(first, good_draft())
    first.start(lambda: s.draft(RID, T1, AGENT))
    ask(s, gap(), T2, TEN2)
    assert first.finish() == "drafted"
    r = s.get(RID)
    assert len(r["tenants"]) == 2 and [h["event"] for h in r["history"]] == ["requested", "evidence_added", "drafted"]
    assert [h["at"] for h in r["history"]] == [T0, T2, T2]
