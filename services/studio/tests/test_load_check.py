"""WEB-062: the load run of the online demo and the stand-in for the AI, against the real service on this machine. No call leaves it."""
import json
import re
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import pytest
import test_online as T

from services.studio import load_check, online, stand_in_ai
from services.studio.online_store import Limits, Store
from studio_testlib import REPO
from test_online import Provider, static  # noqa: F401  (a fixture)


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


class Threaded(ThreadingMixIn, WSGIServer):
    daemon_threads = True


@pytest.fixture()
def demo(static):  # noqa: F811
    """(start(send) -> address, the service's store): the service as judges reach it, with the example's facts as the AI's answer."""
    running, found = [], {}

    def start(send):
        web = make_server("127.0.0.1", 0, None, server_class=Threaded, handler_class=Quiet)
        address = f"http://127.0.0.1:{web.server_port}"
        found["store"] = Store(":memory:", Limits())
        web.set_app(online.App(origin=address, passcode=T.PASS, secret=T.HOST_KEY, end_day=T.END, store=found["store"], static=static, send=send))
        threading.Thread(target=web.serve_forever, daemon=True).start()
        running.append(web)
        return address
    yield start, found
    for web in running:
        web.shutdown()
        web.server_close()


def the_example(route, request, ctx):
    said = stand_in_ai.reply_to({"messages": [{"content": request.payload["user"]}]})
    return T.ProviderResponse(output=said, model_id=T.MODEL, input_tokens=1, output_tokens=1)


def test_judges_go_the_whole_way_and_leave_nothing_behind(demo):
    start, found = demo
    said = []
    assert load_check.run(start(the_example), T.PASS, judges=3, pause=0, gaps=(0.2,) * 60, say=said.append) is True, "\n".join(said)
    steps = "\n".join(said)
    for step in ("story", "plan made", "approve the plan", "company, first look", "a question", "search", "approve an invoice", "approval page, all at once"):
        assert re.search(rf"^  {step} +median", steps, re.M), steps
    assert said[-1] == "PASS" and T.PASS not in steps
    assert found["store"]._db.execute("SELECT COUNT(*) FROM spaces WHERE closed = 0 OR answers IS NOT NULL OR practice IS NOT NULL").fetchone() == (0,)  # each judge signed out


def test_the_run_fails_when_a_page_is_slow_or_a_judge_is_stopped(demo, monkeypatch):
    start, _ = demo
    said = []
    assert load_check.run(start(None), T.PASS, judges=1, pause=0, say=said.append) is False
    assert any("STOPPED  plan made" in x and "stand-in" in x for x in said)  # without an AI the interview asks one question at a time
    said.clear()
    assert load_check.run(start(the_example), "another passcode", judges=2, pause=0, say=said.append, slow_is_fine=True) is False
    assert sum("STOPPED  sign in: 403" in x for x in said) == 2 and "another passcode" not in "\n".join(said)
    said.clear()
    judge = load_check.Judge(start(the_example), T.PASS, seen := [])
    judge.ask("sign in", "POST", "/v1/demo/sign-in", {"passcode": T.PASS}, good=0)
    monkeypatch.setattr(load_check.Judge, "to_plan", lambda self: self.ask("slow page", "GET", "/healthz", good=0))
    monkeypatch.setattr(load_check.Judge, "approve", lambda self: None)
    monkeypatch.setattr(load_check.Judge, "company", lambda self: None)
    monkeypatch.setattr(load_check.Judge, "read", lambda self, step, path: None)
    assert seen[0][1] == 200 and load_check.run(judge.origin, T.PASS, judges=1, pause=0, say=said.append) is False
    assert any(x.startswith("  slow page") and "SLOW: 1 over 0" in x for x in said)
    assert load_check.run(judge.origin, T.PASS, judges=1, pause=0, say=said.append, slow_is_fine=True) is True and said[-1].startswith("PASS, but 1 slow")


def test_a_busy_service_is_asked_again_like_a_page_does_and_the_wait_counts(monkeypatch):
    seen, waited, answers = [], [], [(429, b'{"error": {"code": "busy"}}')] * 2 + [(200, b"{}")]
    judge = load_check.Judge("https://demo.example.com", "x", seen)
    monkeypatch.setattr(judge, "_once", lambda *a: answers.pop(0))
    monkeypatch.setattr(load_check.time, "sleep", waited.append)
    judge.ask("page", "GET", "/v1/demo/figures")
    assert waited == [2, 3] and seen[0][:3] == ("page", 200, 2)
    source = (REPO / "web/app/src/demo/patient.ts").read_text(encoding="utf-8")
    assert [int(x.replace("_", "")) for x in re.search(r"BUSY_GAPS[^\[]*\[([^\]]+)\]", source)[1].split(",")] == [1000 * g for g in load_check.GAPS]


@pytest.mark.parametrize("address", ["demo.example.com", "ftp://demo.example.com", "https://demo.example.com/chat/", "https://demo.example.com?x=1"])
def test_only_the_address_judges_open_is_taken(address):
    with pytest.raises(ValueError):
        load_check.Judge(address, "x", [])


@pytest.fixture()
def stand_in():
    web = stand_in_ai.server("127.0.0.1", 0, 0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}"
    web.shutdown()
    web.server_close()


def test_the_stand_in_answers_the_services_own_calls(stand_in, monkeypatch):
    anthropic = pytest.importorskip("anthropic")  # the image has it; the whole way with it runs in online-demo-image.yml
    from services.studio import demo_ai
    client = anthropic.Anthropic(base_url=stand_in, api_key="made-up", max_retries=0, timeout=5)
    assert demo_ai.answers_for_us(client, anthropic) == (True, "")
    send = demo_ai.transport(client, anthropic)
    body = {"system": "s", "schema": {"type": "object"}, "user": json.dumps({"message": load_check.STORY})}
    got = send(T.NS(model_id=T.MODEL), T.NS(payload=body, max_output_tokens=100), None)
    assert len(json.loads(got.output)["facts"]) == len(stand_in_ai.FACTS) and (got.input_tokens, got.output_tokens, got.model_id) == (1, 1, T.MODEL)


def test_the_stand_in_finds_only_words_that_stand_in_the_message():
    ask = lambda user: json.loads(stand_in_ai.reply_to({"messages": [{"content": json.dumps(user)}]}))  # noqa: E731
    assert ask({"message": "hello"}) == {"facts": [], "other_requests": []}
    assert ask({"question": "is business good", "ids": ["overdue"]}) == {"id": "none"}
    for lang in ("en", "ar"):
        story = json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["demo"]["chat"]["exampleText"]
        facts = ask({"message": story})["facts"]
        assert {f["question"] for f in facts} == set(stand_in_ai.FACTS) and all(f["quote"] in story for f in facts)
