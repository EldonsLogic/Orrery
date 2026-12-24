"""The digest that is worked out once is the one of `build_state.canon`, for every content and at every moment, and a decision takes
nothing from memory (WEB-062)."""
import copy
import json
from collections import OrderedDict

import pytest
from studio_testlib import REPO
from test_online import Browser, Provider, make, static  # noqa: F401  (make and static are fixtures)
from test_online_limits import at_once

from services.studio import digests
from services.studio.practice.build import library

from build_state import canon  # noqa: E402  (services.studio put the packages on the path)
from build_state.errors import BuildStateError  # noqa: E402

PLAN = {"name": "Al Noor", "items": [1, 2, {"on": True, "none": None}], "arabic": "النور"}


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(digests, "_known", OrderedDict())


def test_it_is_the_digest_of_the_state_machine():
    for content in (PLAN, {}, *library()[:3], {"b": 1, "a": 2}, {"a": 2, "b": 1}, {"a": (1, 2)}, {"a": [1, 2]}, {"a": True}, {"a": 1}, {"a": "1"}):
        assert digests.content_digest(content) == digests.content_digest(content) == canon.content_digest(content)
    assert len({digests.content_digest({"a": v}) for v in (True, 1, "1", None, "True")}) == 5


def test_a_change_after_the_first_look_is_another_content():
    plan = copy.deepcopy(PLAN)
    before = digests.content_digest(plan)
    plan["items"][2]["on"] = 1
    assert digests.content_digest(plan) == canon.content_digest(plan) != before
    plan["items"][2]["on"] = True
    assert digests.content_digest(plan) == before


class Text(str):
    pass


class Plan(dict):
    pass


@pytest.mark.parametrize("wrong", [{"a": 1.0}, {1: "a"}, {"a": b"1"}, {"a": {1}}, {"a": Text("1")}, Plan(a=1), {"a": float("nan")}, {"a": "\ud800"}, {"a": 10 ** 19}, [1], None, "a",
                                   {"a": "x" * (canon.MAX_STR + 1)}], ids=str)
def test_what_a_plan_may_not_hold_is_refused_each_time_also_beside_content_that_looks_the_same(wrong):
    for fine in ({"a": 1}, {"1": "a"}, {"a": "1"}):
        digests.content_digest(fine)
    for _ in range(2):
        with pytest.raises(BuildStateError):
            digests.content_digest(wrong)


def test_anew_is_for_its_own_thread_and_ends_with_the_decision(monkeypatch):
    digests.content_digest(PLAN)
    digests._known[next(iter(digests._known))] = "f" * 64
    with pytest.raises(ZeroDivisionError), digests.worked_out_anew():
        assert digests.content_digest(PLAN) == canon.content_digest(PLAN)
        assert at_once(lambda: digests.content_digest(PLAN)) == ["f" * 64]
        1 / 0
    assert digests.content_digest(PLAN) == "f" * 64


def test_it_keeps_two_hashes_and_no_word_and_forgets_the_oldest(monkeypatch):
    monkeypatch.setattr(digests, "MOST", 3)
    for n in range(5):
        digests.content_digest({**PLAN, "n": n})
    assert len(digests._known) == 3
    assert all(type(k) is bytes and len(k) == 32 and canon.DIGEST_RE.fullmatch(v) for k, v in digests._known.items())
    assert digests.content_digest({**PLAN, "n": 4}) in digests._known.values()


def test_a_page_works_out_the_digest_of_its_plan_once(make, monkeypatch):
    judge = Browser(make(Provider())).sign_in()
    judge.to_plan()
    worked_out = []
    monkeypatch.setattr(digests, "_known", OrderedDict())
    monkeypatch.setattr(digests, "_work_out", lambda content: worked_out.append(1) or canon.content_digest(content))
    for path in ("/v1/discovery/review", "/v1/discovery/draft", "/v1/demo/next"):
        assert judge.call("GET", path).status == 200
    assert 1 <= len(worked_out) == len(digests._known) <= 2


def test_a_plan_changed_by_one_amount_after_the_page_was_shown_has_a_new_digest(make):
    judge = Browser(make(Provider())).sign_in()
    judge.to_plan()
    plan = judge.call("GET", "/v1/discovery/draft").json["blueprint"]
    shown = judge.call("GET", "/v1/discovery/review").json["view"]["blueprintDigest"]
    assert digests.content_digest(plan) == shown
    limit = next(c for r in plan["approvals"] for c in r.get("conditions", []) if type(c.get("value")) is int)
    limit["value"] += 1
    assert digests.content_digest(plan) == canon.content_digest(plan) != shown


def test_judges_with_other_plans_never_get_the_digest_of_each_other(make):
    app = make(Provider())
    judges = [Browser(app).sign_in() for _ in range(4)]
    for n, judge in enumerate(judges):
        judge.to_plan()
        judge.answers()["q_company_name"]["values"]["name_en"] = f"Company {n % 3}"  # the last one has the plan of the first, to the name
    pages = at_once(*(lambda j=j: [j.call("GET", "/v1/discovery/review").json["view"]["blueprintDigest"] for _ in range(3)] for j in judges))
    own = [canon.content_digest(j.call("GET", "/v1/discovery/draft").json["blueprint"]) for j in judges]
    assert pages == [[d] * 3 for d in own] and len(set(own[:3])) == 3


def forget_nothing_but_know_it_wrong(judge) -> None:
    """What an earlier page left in memory now says something else: another digest for each content, another amount in the plan."""
    for key in digests._known:
        digests._known[key] = "f" * 64
    space = judge.app.spaces.get(judge.app.store.space_of(judge.cookie.split("=")[1]))
    answers, plan, held = space._plan
    space._plan = answers, plan.replace('"value": 10000', '"value": 10001', 1), held
    assert space._plan[1] != plan


@pytest.mark.parametrize("decision", ["approve", "reject", "request_changes"])
def test_a_decision_on_the_plan_is_worked_out_again_and_not_answered_from_memory(make, decision):
    judge = Browser(make(Provider())).sign_in()
    judge.to_plan()
    real = judge.call
    code = real("GET", "/v1/demo/phone").json["code"]

    def call(method, path, body=None, **env):  # between the page and the press
        if path == "/v1/discovery/decision":
            forget_nothing_but_know_it_wrong(judge)
        return real(method, path, body, **env)
    judge.call = call
    got = judge.approve(code, decision)
    assert got.status == 200, got.json
    digests._known.clear()
    assert real("GET", "/v1/discovery/review").json["view"]["state"]["value"] == {"approve": "approved", "reject": "rejected", "request_changes": "changes_requested"}[decision]


def test_an_approval_in_the_practice_company_is_worked_out_again_and_not_answered_from_memory(make):
    judge = Browser(make(Provider())).sign_in()
    judge.to_plan()
    assert judge.approve().status == 200
    page = judge.call("GET", "/v1/demo/practice").json
    forget_nothing_but_know_it_wrong(judge)
    got = judge.call("POST", "/v1/demo/practice/release", {"ids": [page["held"][0]["id"]], "planDigest": page["planDigest"]})
    assert got.status == 200 and got.json["approved"] == 1, got.json


@pytest.mark.parametrize("decision", ["approve", "reject", "request_changes"])
def test_a_page_that_was_open_while_the_plan_changed_in_another_tab_decides_nothing(make, decision):
    judge = Browser(make(Provider())).sign_in()
    judge.to_plan()
    real, sent = judge.call, []

    def call(method, path, body=None, **env):  # the other tab, between the page and the press
        if path == "/v1/discovery/decision":
            judge.answers()["q_branches"]["values"] = {"branches": 3}
            assert real("GET", "/v1/discovery/draft").status == 200  # the other tab shows the new plan
            sent.append(body)
        return real(method, path, body, **env)
    judge.call = call
    got = judge.approve(decision=decision)
    assert (got.status, got.json) == (409, {"error": {"code": "OA-006"}}) and len(sent) == 1
    now = real("GET", "/v1/discovery/review").json["view"]
    assert now["state"]["value"] == "awaiting" and now["blueprintDigest"] != sent[0]["seenBlueprintDigest"]
    for lang in ("en", "ar"):  # the page has a sentence for it
        words = json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["ownerApproval"]["error"]["OA-006"]
        assert words == {"en": "The plan or the price changed. Please read it again.", "ar": "تغيرت الخطة أو السعر. يرجى قراءتها من جديد."}[lang]
