"""WEB-062: the load run of the online demo and the stand-in for the AI, against the real service on this machine. No call leaves it."""
import json
import re
import threading
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import pytest
import test_online as T

from services.studio import load_check, online, pace, stand_in_ai
from services.studio.online_store import Limits, Store
from studio_testlib import REPO
from test_online import Provider, static  # noqa: F401  (a fixture)
from test_online_limits import events, host  # noqa: F401  (a fixture)


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


class Threaded(ThreadingMixIn, WSGIServer):
    daemon_threads, request_queue_size = True, 64  # all judges connect at one moment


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
    # Slow is fine here: how fast it is, is asked of the real host (README, "The load run"), not of the machine that runs the tests.
    assert load_check.run(start(the_example), T.PASS, judges=3, pause=0, gaps=(0.2,) * 60, say=said.append, slow_is_fine=True) is True, "\n".join(said)
    steps = "\n".join(said)
    for step in ("story", "plan made", "approve the plan", "company, first look", "a question", "search", "approve an invoice", "approval page, all at once"):
        assert re.search(rf"^  {step} +median", steps, re.M), steps
    assert said[-1].startswith("PASS") and T.PASS not in steps
    assert "one token per call" in said[-2] and "money" in said[-2]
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


def test_the_run_fails_when_a_judge_has_no_company_after_the_repeats(demo, monkeypatch):
    """There the page stops asking and says that the demo is busy. Also on a machine where slow is fine."""
    start, _ = demo
    once, asked = load_check.Judge._once, []

    def no_company(self, method, path, body=None):
        if path != "/v1/demo/practice":
            return once(self, method, path, body)
        asked.append(path)
        return 429, b'{"error": {"code": "busy"}}'
    monkeypatch.setattr(load_check.Judge, "_once", no_company)
    said = []
    assert load_check.run(start(the_example), T.PASS, judges=1, pause=0, gaps=(0.05,) * 5, say=said.append, slow_is_fine=True) is False
    assert len(asked) == 6 and any(x.startswith("  STOPPED  company, first look: 429") for x in said) and said[-1].startswith("FAIL")


def test_an_approval_has_a_time_of_its_own(demo, monkeypatch):
    """Ten who press at one moment are heard one after the other (pace.Turns), so it may take longer than a page."""
    start, _ = demo
    assert load_check.PAGE < load_check.APPROVAL < pace.TURN_SECONDS < 20  # seconds after which a page gives up, WAIT_MS in web/app
    monkeypatch.setattr(load_check, "APPROVAL", 0)
    said = []
    load_check.run(start(the_example), T.PASS, judges=1, pause=0, gaps=(0.2,) * 60, say=said.append, slow_is_fine=True)
    assert {x.split("  ")[1] for x in said if "over 0" in x} == {"approve the plan", "approve an invoice"}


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


@pytest.mark.parametrize("address", ["http://demo.example.com", "http://192.168.1.7:8080", "http://localhost.example.com", "http://127.0.0.1.example.com"])
def test_the_passcode_leaves_this_machine_only_encrypted(address, monkeypatch, capsys):
    monkeypatch.setattr(load_check.http.client.HTTPConnection, "connect", lambda self: pytest.fail("it must not even call"))
    with pytest.raises(ValueError, match="https"):
        load_check.Judge(address, "x", [])
    monkeypatch.setenv("DEMO_PASSCODE", "the passcode of the day")
    with pytest.raises(SystemExit) as stop:
        load_check.main([address])
    said = capsys.readouterr()
    assert stop.value.code == 2 and "https" in said.err and "passcode of the day" not in said.err + said.out


@pytest.mark.parametrize("address", ["http://localhost:8080", "http://127.0.0.1:8080", "http://[::1]:8080", "https://demo.example.com"])
def test_a_run_on_this_machine_needs_no_https(address):
    assert load_check.Judge(address, "x", []).origin == address


@pytest.mark.parametrize("address,host_and_port", [("http://[::1]", ("::1", 80)), ("http://localhost", ("localhost", 80)), ("https://demo.example.com", ("demo.example.com", 443))])
def test_an_address_without_a_port_is_called_at_the_usual_one(address, host_and_port):
    line = load_check.Judge(address, "x", []).line
    assert (line.host, line.port) == host_and_port


@pytest.mark.parametrize("key", ["a real key, as an example", "made-up ", "", None])
def test_the_service_does_not_start_when_a_real_key_would_go_to_another_address(host, monkeypatch, key):  # noqa: F811
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://10.0.0.9:9000")
    monkeypatch.setenv("ANTHROPIC_API_KEY", key) if key is not None else monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(online.StudioConfigError, match="ANTHROPIC_BASE_URL") as stop:
        online.create_app()
    assert "a real key" not in str(stop.value) and "10.0.0.9" not in str(stop.value) and host.asked == [] and host.made == []


def test_the_made_up_key_goes_to_the_stand_in_and_every_other_to_the_provider(host, monkeypatch, capsys):  # noqa: F811
    assert online.create_app() and events(capsys)[-1]["ai_stand_in"] is False
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "")  # a setting left empty on the host's page
    assert online.create_app() and events(capsys)[-1]["ai_stand_in"] is False
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://10.0.0.9:9000")
    assert online.create_app() and events(capsys)[-1]["ai_stand_in"] is True
    assert [kw["base_url"] for kw in host.made] == ["https://api.anthropic.com", "https://api.anthropic.com", "http://10.0.0.9:9000"]


@pytest.fixture()
def stand_in():
    web = stand_in_ai.server("127.0.0.1", 0, 0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}"
    web.shutdown()
    web.server_close()


def test_the_stand_in_answers_the_services_own_calls(stand_in, monkeypatch):
    anthropic = pytest.importorskip("anthropic")  # the image has it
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
        assert facts and {f["question"] for f in facts} <= set(stand_in_ai.FACTS) and all(f["quote"] in story for f in facts)
