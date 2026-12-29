"""WEB-062: the load run of the online demo and the stand-in for the AI, against the real service on this machine. No call leaves it."""
import importlib
import json
import os
import re
import sys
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

    def start(send, stand_in=True):
        web = make_server("127.0.0.1", 0, None, server_class=Threaded, handler_class=Quiet)
        address = f"http://127.0.0.1:{web.server_port}"
        found["store"] = Store(":memory:", Limits())
        web.set_app(online.App(origin=address, passcode=T.PASS, secret=T.HOST_KEY, end_day=T.END, store=found["store"], static=static, send=send, stand_in=stand_in))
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
    assert said[-2].startswith("The stand-in for the AI answered.") and "one token per call" in said[-2] and "money" in said[-2]
    assert any(x == "3 of 3 judges came to the end." for x in said)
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
    monkeypatch.setattr(load_check.Judge, "to_plan", lambda self: (self.ask("sign in", "POST", "/v1/demo/sign-in", {"passcode": T.PASS}, good=60), self.ask("slow page", "GET", "/healthz", good=0)))
    monkeypatch.setattr(load_check.Judge, "approve", lambda self: None)
    monkeypatch.setattr(load_check.Judge, "company", lambda self: None)
    monkeypatch.setattr(load_check.Judge, "read", lambda self, step, path: None)
    assert seen[0][1] == 200 and load_check.run(judge.origin, T.PASS, judges=1, pause=0, say=said.append) is False
    assert any(x.startswith("  slow page") and "SLOW: 1 over 0" in x for x in said)
    assert load_check.run(judge.origin, T.PASS, judges=1, pause=0, say=said.append, slow_is_fine=True) is True and said[-1].startswith("PASS, but 1 slow")


def test_the_run_fails_when_an_answer_ends_a_judges_way_in_any_other_manner(demo, monkeypatch):
    """Whatever it is: only judges who did the last step count."""
    start, _ = demo
    url = start(the_example)
    for fault in (AttributeError("no such part"), RuntimeError("anything")):
        def ends(self, fault=fault):
            raise fault
        monkeypatch.setattr(load_check.Judge, "to_plan", ends)
        said = []
        assert load_check.run(url, T.PASS, judges=2, pause=0, say=said.append, slow_is_fine=True) is False
        assert any("0 of 2 judges" in x for x in said) and any("STOPPED  before the first step" in x and type(fault).__name__ in x for x in said) and said[-1].startswith("FAIL")


def test_the_run_fails_when_a_judge_ends_without_a_word(demo, monkeypatch):
    """`SystemExit` ends a thread and nobody hears of it."""
    start, _ = demo
    monkeypatch.setattr(load_check.Judge, "to_plan", lambda self: sys.exit())
    said = []
    assert load_check.run(start(the_example), T.PASS, judges=2, pause=0, say=said.append, slow_is_fine=True) is False
    assert "0 of 2 judges came to the end." in said


def test_the_run_fails_when_a_judge_waits_for_one_who_never_comes(demo, monkeypatch):
    start, _ = demo
    for step in ("to_plan", "approve", "company"):
        monkeypatch.setattr(load_check.Judge, step, lambda self: None)

    class Never(threading.Barrier):
        def wait(self, timeout=None):
            raise threading.BrokenBarrierError
    monkeypatch.setattr(load_check.threading, "Barrier", Never)
    said = []
    assert load_check.run(start(the_example), T.PASS, judges=2, pause=0, say=said.append, slow_is_fine=True) is False
    assert any("0 of 2 judges" in x for x in said) and sum("waited for a judge who did not come" in x for x in said) == 2


def test_the_run_fails_when_a_judge_can_not_sign_out(demo, monkeypatch):
    """Signing out deletes what the judge did, and the run says that it does."""
    start, _ = demo
    once = load_check.Judge._once
    monkeypatch.setattr(load_check.Judge, "_once", lambda self, method, path, body=None: (500, b"{}") if path == "/v1/demo/sign-out" else once(self, method, path, body))
    said = []
    assert load_check.run(start(the_example), T.PASS, judges=1, pause=0, gaps=(0.2,) * 60, say=said.append, slow_is_fine=True) is False
    assert any(x.startswith("  STOPPED  sign out: 500") for x in said)


def test_with_the_real_ai_the_run_starts_only_when_somebody_says_so(demo):
    """Ten stories cost money there. The service itself says which AI it has, and the run says which one answered."""
    start, found = demo
    calls, said = [], []

    def real(*sent):
        calls.append(1)
        return the_example(*sent)
    url = start(real, stand_in=False)
    assert load_check.run(url, T.PASS, judges=1, pause=0, say=said.append, slow_is_fine=True) is False
    assert not calls and found["store"].count() == 0 and "--real-ai" in said[-1] and len(said) == 1
    said.clear()
    assert load_check.run(url, T.PASS, judges=1, pause=0, gaps=(0.2,) * 60, say=said.append, slow_is_fine=True, real_ai=True) is True
    assert calls and "cost money" in said[-2] and "stand-in for the AI answered" not in "\n".join(said)


def test_an_address_where_the_demo_does_not_answer_is_named(demo, monkeypatch, capsys):
    start, _ = demo
    monkeypatch.setenv("DEMO_PASSCODE", "x")
    for url, once in ((start(the_example), (200, b"<html>")), (start(the_example), (502, b"{}")), ("http://127.0.0.1:9", None)):
        with monkeypatch.context() as m:
            if once:
                m.setattr(load_check.Judge, "_once", lambda *a, once=once: once)
            with pytest.raises(SystemExit):
                load_check.main([url, "--real-ai"])
    assert capsys.readouterr().err.count("does not answer at this address") == 3


def test_the_word_for_the_real_ai_reaches_the_run(monkeypatch):
    monkeypatch.setenv("DEMO_PASSCODE", "x")
    asked = []
    monkeypatch.setattr(load_check, "run", lambda *a, **k: asked.append(k["real_ai"]) or True)
    assert load_check.main(["https://demo.example.com"]) == load_check.main(["https://demo.example.com", "--real-ai"]) == 0 and asked == [False, True]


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
    assert len(asked) == 6 and any(x.startswith("  STOPPED  company, first look: 429") and x.endswith("(judge 1)") for x in said) and said[-1].startswith("FAIL")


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


def test_a_page_is_asked_for_again_when_the_service_says_and_never_earlier(monkeypatch):
    judge = load_check.Judge("http://127.0.0.1:1", "p", [])
    waits, answers = [], [(429, b'{"error": {"code": "busy"}}', 9), (429, b'{"error": {"code": "busy"}}', 1), (200, b"{}", 0)]

    def once(*a):
        status, raw, judge.later = answers.pop(0)
        return status, raw
    monkeypatch.setattr(judge, "_once", once)
    monkeypatch.setattr(load_check.time, "sleep", waits.append)
    judge.ask("company, first look", "GET", "/v1/demo/practice")
    assert waits == [9, 3]


def test_a_company_on_its_way_is_asked_for_until_it_is_there_but_not_without_end(monkeypatch):
    judge, now, waits = load_check.Judge("http://127.0.0.1:1", "p", [], gaps=(2, 3)), [0.0], []
    monkeypatch.setattr(load_check.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(load_check.time, "sleep", lambda s: (waits.append(s), now.__setitem__(0, now[0] + s)))
    answers = [b'{"error": {"code": "busy", "making": true}}'] * 9 + [b"{}"]

    def once(*a):
        judge.later = 12
        raw = answers.pop(0)
        return (200 if raw == b"{}" else 429), raw
    monkeypatch.setattr(judge, "_once", once)
    judge.ask("company, first look", "GET", "/v1/demo/practice")
    assert waits == [12] * 9  # more often than a busy service is asked
    waits.clear()
    answers += [b'{"error": {"code": "busy", "making": true}}'] * 99
    with pytest.raises(load_check.Stopped, match="429"):
        judge.ask("company, first look", "GET", "/v1/demo/practice")
    assert load_check.MAKING <= sum(waits) <= load_check.MAKING + 3 * 12


def test_the_judges_can_come_from_one_room_or_from_many_and_only_on_this_machine(demo, monkeypatch):
    start, _ = demo
    url, came = start(the_example), []
    request = load_check.http.client.HTTPConnection.request
    monkeypatch.setattr(load_check.http.client.HTTPConnection, "request", lambda self, method, path, body, head: (came.append(head.get("X-Forwarded-For", "")), request(self, method, path, body, head))[1])
    for rooms, addresses in ((1, {"203.0.113.1"}), (2, {"203.0.113.1", "203.0.113.2"})):
        came.clear()
        assert load_check.run(url, T.PASS, judges=3, pause=0, gaps=(0.2,) * 60, say=lambda line: None, slow_is_fine=True, ip_header="X-Forwarded-For", rooms=rooms) is True
        assert set(came) == {"", *addresses} and came.count("") == 1  # the question which AI answers comes from nobody
    with pytest.raises(ValueError, match="this machine"):
        load_check.run("https://demo.example.com", T.PASS, ip_header="X-Forwarded-For")


def test_the_passcode_is_asked_for_without_showing_it_or_read_from_a_file_of_its_owner(monkeypatch, tmp_path, capsys):
    """In front of the command it would stay in the shell's history."""
    used = []
    monkeypatch.setattr(load_check, "run", lambda url, passcode, *a, **k: used.append(passcode) or True)
    monkeypatch.setattr(load_check.getpass, "getpass", lambda prompt: "typed-by-hand")
    monkeypatch.delenv("DEMO_PASSCODE", raising=False)
    monkeypatch.setattr(load_check.sys.stdin, "isatty", lambda: True, raising=False)
    assert load_check.main(["https://demo.example.com"]) == 0
    kept = tmp_path / "passcode"
    kept.write_text("from-a-file\n")
    kept.chmod(0o600)
    assert load_check.main(["https://demo.example.com", "--passcode-file", str(kept)]) == 0
    monkeypatch.setenv("DEMO_PASSCODE", "from-the-settings")
    assert load_check.main(["https://demo.example.com"]) == 0
    assert used == ["typed-by-hand", "from-a-file", "from-the-settings"]
    assert "typed-by-hand" not in (said := capsys.readouterr()).out + said.err


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620])
def test_a_passcode_file_that_others_can_open_is_refused(monkeypatch, tmp_path, capsys, mode):
    monkeypatch.setattr(load_check, "run", lambda *a, **k: pytest.fail("not with this file"))
    kept = tmp_path / "passcode"
    kept.write_text("from-a-file")
    kept.chmod(mode)
    with pytest.raises(SystemExit):
        load_check.main(["https://demo.example.com", "--passcode-file", str(kept)])
    assert "chmod 600" in (said := capsys.readouterr().err) and "from-a-file" not in said


def test_without_a_passcode_and_without_a_person_nothing_starts(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(load_check, "run", lambda *a, **k: pytest.fail("not without a passcode"))
    monkeypatch.setattr(load_check.getpass, "getpass", lambda prompt: pytest.fail("nobody is there to type"))
    monkeypatch.delenv("DEMO_PASSCODE", raising=False)
    monkeypatch.setattr(load_check.sys.stdin, "isatty", lambda: False, raising=False)
    (tmp_path / "empty").touch(0o600)
    for more in ([], ["--passcode-file", str(tmp_path / "empty")], ["--passcode-file", str(tmp_path / "none")]):
        with pytest.raises(SystemExit):
            load_check.main(["https://demo.example.com", *more])
    assert "--passcode-file" in capsys.readouterr().err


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
    def says():
        """What the log and `/healthz`, which the load run asks, say about the AI."""
        app = online.create_app()
        health = T.Browser(app).call("GET", "/healthz").json
        app.store.close()
        return events(capsys)[-1]["ai_stand_in"], health
    assert says() == (False, {"ok": True})  # so no load run starts by itself
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "")  # a setting left empty on the host's page
    assert says() == (False, {"ok": True})
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://10.0.0.9:9000")
    assert says() == (True, {"ok": True, "aiStandIn": True})
    assert [kw["base_url"] for kw in host.made] == ["https://api.anthropic.com", "https://api.anthropic.com", "http://10.0.0.9:9000"]


def test_the_uptime_check_sees_a_stand_in_that_was_left_on(host, monkeypatch):  # noqa: F811
    """M2: the text the README gives the monitor, against the service's own answer."""
    text = re.search(r"\*\*Uptime monitor.*?the exact text `([^`]+)`", (REPO / "services/studio/README.md").read_text(encoding="utf-8"))[1].encode()

    def body():
        app = online.create_app()
        got = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/healthz"}, lambda *a: None))
        app.store.close()
        return got
    assert body() == text
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://10.0.0.9:9000")
    assert text not in body()  # also for a monitor that only looks whether the text is there


@pytest.mark.parametrize("address,seconds,asked", [("http://10.0.0.9:9000", 0, False), ("http://10.0.0.9:9000", None, True), ("", 0, True)],
                         ids=["its hour is over", "within the hour", "the provider"])
def test_a_stand_in_that_was_left_on_ends_after_an_hour_and_a_founder_is_told(host, monkeypatch, capsys, address, seconds, asked):  # noqa: F811
    assert online.STAND_IN_SECONDS == 3600
    if seconds is not None:
        monkeypatch.setattr(online, "STAND_IN_SECONDS", seconds)
    calls, heard = [], []
    monkeypatch.setattr(online, "transport", lambda client, sdk: lambda *request: calls.append(1) or the_example(*request))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", address)
    app = online.create_app()
    monkeypatch.setattr(app.notify, "limit", heard.append)
    app._ip_key = ""  # no proxy in front of this test
    assert T.Browser(app).sign_in().say(load_check.STORY)  # an answer either way
    assert bool(calls) == asked and heard == ([] if asked else ["stand_in"]) and (app.store.spent() > 0) == asked
    assert any(x["event"] == "ai_not_reached" for x in events(capsys)) == (not asked)


@pytest.fixture()
def stand_in():
    web = stand_in_ai.server("127.0.0.1", 0, 0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}"
    web.shutdown()
    web.server_close()


def test_the_stand_in_answers_the_services_own_calls(stand_in, monkeypatch):
    # The image has it. GitHub installs it too, so there it is never skipped.
    anthropic = importlib.import_module("anthropic") if os.environ.get("CI") else pytest.importorskip("anthropic")
    from services.studio import demo_ai
    client = anthropic.Anthropic(base_url=stand_in, api_key="made-up", max_retries=0, timeout=5)
    assert demo_ai.answers_for_us(client, anthropic) == (True, "")
    send = demo_ai.transport(client, anthropic)
    body = {"system": "s", "schema": {"type": "object"}, "user": json.dumps({"message": load_check.STORY})}
    got = send(T.NS(model_id=T.MODEL), T.NS(payload=body, max_output_tokens=100), None)
    here = json.loads(stand_in_ai.reply_to({"messages": [{"content": body["user"]}]}))["facts"]
    assert here and json.loads(got.output)["facts"] == here and (got.input_tokens, got.output_tokens, got.model_id) == (1, 1, T.MODEL)


def test_the_stand_in_finds_only_words_that_stand_in_the_message():
    ask = lambda user: json.loads(stand_in_ai.reply_to({"messages": [{"content": json.dumps(user)}]}))  # noqa: E731
    assert ask({"message": "hello"}) == {"facts": [], "other_requests": []}
    assert ask({"question": "is business good", "ids": ["overdue"]}) == {"id": "none"}
    for lang in ("en", "ar"):
        story = json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["demo"]["chat"]["exampleText"]
        facts = ask({"message": story})["facts"]
        assert facts and {f["question"] for f in facts} <= set(stand_in_ai.FACTS) and all(f["quote"] in story for f in facts)
