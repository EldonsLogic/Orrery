"""The digest that is worked out once is the one of `build_state.canon`, for every content and at every moment (WEB-062)."""
import copy
from collections import OrderedDict

import pytest
from test_online import Browser, Provider, make, static  # noqa: F401  (make and static are fixtures)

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
