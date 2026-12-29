"""WEB-062, ADR-0141 item 7: the list of tools, the accountant's view and the search in the online judge demo. Each rule has a test
that fails without it. What the three answers say: test_practice_plan_tools.py."""
from __future__ import annotations

import json

import pytest

from services.datasets.plan_month import sample_month
from services.studio import online, online_answers, pace
from services.studio.practice.accountant import accountant_rows
from services.studio.practice.find import find
from services.studio.practice.tool_list import tool_rows
from test_online import ORIGIN, Browser, Provider, make, static  # noqa: F401  (fixtures)
from test_online_answers import plan_of
from test_online_limits import still
from test_online_practice import PATH, RECORDS, approved, refused, sid

TOOLS, ACCOUNTANT, SEARCH = "/v1/demo/tools", "/v1/demo/accountant", "/v1/demo/search"


def looks(b, text="distribution", role="owner", **env):
    return b.call("POST", SEARCH, {"role": role, "text": text}, **env)


def all_three(b, **env):
    return b.call("GET", TOOLS, **env), b.call("GET", ACCOUNTANT, **env), looks(b, **env)


def test_the_answers_are_those_of_the_plan_this_judge_approved(make):
    b = approved(make(Provider()))
    got, plan = all_three(b), plan_of(b)
    digest = online.content_digest(plan)
    records = b.call("GET", RECORDS).json
    assert [r.json for r in got] == [tool_rows(plan, approved_digest=digest), accountant_rows(plan, approved_digest=digest),
                                     find(plan, records, role="owner", text="distribution", approved_digest=digest)]
    assert all(r.status == 200 and r.headers["Cache-Control"] == "no-store" for r in got) and got[2].json["hits"]
    name = sample_month(plan)["customers"][0]["name"]["en"]
    assert looks(b, name).json["hits"][0]["name"]["en"] == name
    assert "customer" not in {h["kind"] for h in looks(b, name, "purchasing").json["hits"]}  # the plan's rights, not the page's


def test_they_need_a_session_our_origin_and_our_host(make):
    app = make(Provider())
    b = approved(app)
    assert [r.status for r in all_three(Browser(app))] == [401] * 3
    assert [r.status for r in all_three(b, HTTP_ORIGIN="https://evil.test")] == [403] * 3
    assert [r.status for r in all_three(b, HTTP_SEC_FETCH_SITE="cross-site")] == [403] * 3
    assert [r.status for r in all_three(b, HTTP_HOST="evil.test")] == [421] * 3
    assert looks(b, HTTP_ORIGIN=None).status == 403 and looks(b, CONTENT_TYPE="text/plain").status == 400
    assert b.call("POST", TOOLS, {}).status == b.call("POST", ACCOUNTANT, {}).status == b.call("GET", SEARCH).status == 404
    assert [r.status for r in all_three(b, HTTP_ORIGIN=ORIGIN)] == [200] * 3


def test_they_open_only_for_the_plan_this_judge_approved(make):
    b = Browser(make(Provider())).sign_in()
    assert all(refused(r, 409, "not_approved") for r in all_three(b))
    b.to_plan()
    assert all(refused(r, 409, "not_approved") for r in all_three(b))
    assert b.approve().status == 200 and [r.status for r in all_three(b)] == [200] * 3
    b.answers()["q_branches"]["values"] = {"branches": 3}  # another plan
    assert all(refused(r, 409, "not_approved") for r in all_three(b))


def test_the_package_is_asked_with_the_digest_of_the_approval(make, monkeypatch):
    b, seen = approved(make(Provider())), []
    assert b.call("GET", PATH).status == 200
    for module, name in ((online, "tool_rows"), (online, "accountant_rows"), (online_answers, "find")):
        monkeypatch.setattr(module, name, lambda *a, approved_digest, **k: seen.append(approved_digest) or {})
    monkeypatch.setattr(b.app.spaces.get(sid(b)), "_given", lambda plan: "the one of the approval")
    all_three(b)
    assert seen == ["the one of the approval"] * 3


@pytest.mark.parametrize("body", [{}, {"role": "owner"}, {"text": "al"}, {"role": "owner", "text": "al", "kind": "customer"}, [], b"{"])
def test_a_search_is_one_role_and_one_text(make, body):
    assert approved(make(Provider())).call("POST", SEARCH, body).status == 400


def test_a_search_that_cannot_be_made_says_what_to_do_and_never_repeats_the_words(make, capfd):
    b = approved(make(Provider()))
    assert b.call("POST", SEARCH, {"role": "owner", "text": "x" * online_answers.ASK_BYTES}).status == 413
    for text, role in (("zebra", "platform_admin"), ("zebra", None), ("z", "owner"), ("zebra" * 20, "owner"), (["zebra"], "owner")):
        r = looks(b, text, role)
        assert refused(r, 409, "PRACTICE-SEARCH") and b"zebra" not in r.raw
    out = looks(b, "zebra")
    assert out.status == 200 and out.json["hits"] == [] and b"zebra" not in out.raw
    said = capfd.readouterr()
    assert "zebra" not in said.err + said.out and "zebra" not in "\n".join(b.app.store._db.iterdump())


def test_they_share_the_measured_share_of_questions(make, monkeypatch):
    monkeypatch.setattr(pace, "WORK_SPACE", (3, 0.0))
    b = approved(still(make(Provider())))
    assert [r.status for r in all_three(b)] == [200] * 3
    assert all(refused(r, 429, "busy") for r in all_three(b)) and b.call("GET", PATH).status == 200
    assert looks(b).json == {"error": {"code": "busy", "message": online.ONLINE_LABELS["refused"]["busy"]}}   # a refused search speaks of nothing else


def test_nobody_gets_an_answer_about_another_judges_company(make):
    app = make(Provider())
    a, b = approved(app), approved(app, ip="203.0.113.10")
    b.answers()["q_company_name"]["values"] = {"name_en": "Zebra Company", "name_ar": "شركة زيبرا"}
    space = app.spaces.get(sid(b))
    space.identity = online.TestPhone(space.tenant, online.SUBJECT)
    assert b.approve().status == 200
    assert all(b"Zebra" not in r.raw and "زيبرا" not in json.dumps(r.json, ensure_ascii=False) for r in all_three(a))
    assert all(r.json["company"]["en"] == "Zebra Company" for r in all_three(b)) and online.content_digest(plan_of(a)) != online.content_digest(plan_of(b))


# ---- the name in the line above the pages
NAME = "/v1/demo/company"


def test_the_name_is_the_one_on_the_plan_this_judge_approved(make):
    app = make(Provider())
    b = approved(app)
    r = b.call("GET", NAME)
    assert r.status == 200 and r.headers["Cache-Control"] == "no-store" and r.json == {"company": plan_of(b)["company"]["legalName"]}


def test_the_name_needs_a_session_our_origin_our_host_and_an_approved_plan(make):
    app = make(Provider())
    b, other = approved(app), Browser(app, ip="203.0.113.77").sign_in()
    assert Browser(app).call("GET", NAME).status == 401 and b.call("POST", NAME, {}).status == 404
    assert b.call("GET", NAME, HTTP_ORIGIN="https://evil.test").status == b.call("GET", NAME, HTTP_SEC_FETCH_SITE="cross-site").status == 403
    assert b.call("GET", NAME, HTTP_HOST="evil.test").status == 421
    r = other.call("GET", NAME)
    assert (r.status, r.json["error"]["code"]) == (409, "not_approved") and b"Noor" not in r.raw
