"""BPL-017: nothing waits for a model. While `draft` waits for its answer every other change goes through, and an answer that
comes after the request went on is thrown away. Two threads and a model that answers when the test lets it."""
import copy
import json
import threading

import pytest
from cr_support import AGENT, CLERK, LATE, REVIEWER, RID, T0, T1, T2, T3, TEN2, approve, ask, build, gap, good_draft

from component_request import RequestError
from component_request import codes as C

NOTE = gap(ref="visit_note")
B = "CR-" + NOTE["request_key"]
DRAFT_B = json.loads(json.dumps(good_draft(), ensure_ascii=False).replace("visit_checklist", "visit_note"))
OTHER_B = json.loads(json.dumps(DRAFT_B, ensure_ascii=False).replace('"en": "', '"en": "Second '))
FAILS = RuntimeError("down")


class Model:
    """Call n waits for `let[n]` and then gives answer n, or raises it."""
    def __init__(self, *answers):
        self.answers, self.calls = answers, 0
        self.asked, self.let = [[threading.Event() for _ in answers] for _ in range(2)]

    def draft(self, brief):
        n, self.calls = self.calls, self.calls + 1
        self.asked[n].set()
        assert self.let[n].wait(10)
        if isinstance(self.answers[n], Exception):
            raise self.answers[n]
        return copy.deepcopy(self.answers[n])


@pytest.fixture
def start():
    """start(fn, *args) runs it in a thread; `.done()` is True when it ends within two seconds, `.said` what came of it."""
    models = []

    class Run(threading.Thread):
        said = None

        def __init__(self, fn, *args):
            super().__init__(daemon=True)
            self.do = lambda: fn(*args)
            self.start()

        def run(self):
            try:
                self.said = self.do().get("status")
            except RequestError as exc:
                self.said = exc.code

        def done(self):
            self.join(2)
            return not self.is_alive()
    Run.models = models
    yield Run
    for m in models:                                            # a red test must not leave a thread behind
        for e in m.let:
            e.set()


def store(start, *answers):
    """A store with B requested, and a model that will give these answers for B."""
    s, _ = build()
    s._drafter = Model(*answers)
    start.models.append(s._drafter)
    ask(s, NOTE, T0)
    return s, s._drafter


def test_an_approval_is_withdrawn_at_once_while_another_request_waits_for_the_model(start):
    s, _ = build()
    ask(s, gap(), T0)
    s.draft(RID, T1, AGENT)
    s.submit_for_review(RID, T2, CLERK)
    approve(s, RID, T3)
    ask(s, NOTE, T3)
    s._drafter = model = Model(DRAFT_B)
    start.models.append(model)
    drafting = start(s.draft, B, T3, AGENT)
    assert model.asked[0].wait(2)
    stop = start(s.withdraw, RID, REVIEWER, LATE, "mistake")
    assert stop.done() and stop.said == "withdrawn" and drafting.is_alive()
    assert s.get(RID)["status"] == "withdrawn"
    model.let[0].set()
    assert drafting.done() and drafting.said == "drafted" and s.invalid() == []


@pytest.mark.parametrize("answer", [DRAFT_B, FAILS, None])
@pytest.mark.parametrize("reopened", [False, True])
def test_an_answer_for_a_request_that_was_withdrawn_meanwhile_is_thrown_away(start, answer, reopened):
    s, model = store(start, answer, OTHER_B)
    first = start(s.draft, B, T1, AGENT)
    assert model.asked[0].wait(2)
    model.let[1].set()
    second = start(s.draft, B, T1, AGENT)
    assert second.done() and second.said == "drafted"
    s.submit_for_review(B, T2, CLERK)
    approve(s, B, T3)
    s.withdraw(B, REVIEWER, LATE, "mistake")
    if reopened:                                                # `requested` again, but not the request the model was asked about
        s.reopen(B, REVIEWER, LATE)
    before = s.get(B)
    model.let[0].set()
    assert first.done() and first.said == C.BAD_TRANSITION
    assert s.get(B) == before and s.invalid() == []


@pytest.mark.parametrize("late", [OTHER_B, FAILS, None])
def test_two_drafts_of_one_request_at_the_same_moment_give_one_draft(start, late):
    s, model = store(start, DRAFT_B, late)
    first = start(s.draft, B, T1, AGENT)
    assert model.asked[0].wait(2)
    second = start(s.draft, B, T1, AGENT)
    assert model.asked[1].wait(2)
    model.let[0].set()
    assert first.done() and first.said == "drafted"
    before = s.get(B)
    model.let[1].set()
    assert second.done() and second.said == C.BAD_TRANSITION
    assert s.get(B) == before and s.invalid() == []
    assert before["draft"]["manifest"]["name"] == DRAFT_B["manifest"]["name"]
    assert [h["event"] for h in before["history"]].count("drafted") == 1


@pytest.mark.parametrize("answer,status", [(DRAFT_B, "drafted"), (FAILS, "requested")])
def test_evidence_that_comes_while_the_model_answers_is_kept_and_so_is_the_answer(start, answer, status):
    s, model = store(start, answer)
    drafting = start(s.draft, B, T1, AGENT)
    assert model.asked[0].wait(2)
    more = start(ask, s, NOTE, T2, TEN2)
    more.join(2)
    assert not more.is_alive() and len(s.get(B)["tenants"]) == 2
    model.let[0].set()
    assert drafting.done() and drafting.said == status
    r = s.get(B)
    times = [h["at"] for h in r["history"]]
    assert times == sorted(times) and times[-1] == T2 and len(r["tenants"]) == 2
