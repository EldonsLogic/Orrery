"""WEB-062: the check of the host's proxy, its part on the visitor's address, against the real service behind made-up proxies. No call leaves this machine."""
import threading
from types import SimpleNamespace
from wsgiref.simple_server import make_server

import pytest
import test_online as T

from services.studio import check_proxy, online
from services.studio.online_store import Limits, Store
from test_load_check import Quiet, Threaded
from test_online import static  # noqa: F401  (a fixture)

HEADER, VISITOR, KEY = "X-Forwarded-For", "192.0.2.7", "HTTP_X_FORWARDED_FOR"
# What a proxy leaves in the header the service reads, from what the visitor wrote there.
PROXIES = {
    "writes one entry": lambda sent: VISITOR,
    "adds its entry at the end": lambda sent: f"{sent}, {VISITOR}" if sent else VISITOR,
    "passes the visitor's own on": lambda sent: sent or VISITOR,
    "adds a balancer behind the visitor": lambda sent: f"{sent or VISITOR}, 35.191.0.1",
    "names itself, from inside": lambda sent: "172.18.0.1",
    "adds the port": lambda sent: f"{VISITOR}:51234",
}


@pytest.fixture()
def behind(static):  # noqa: F811
    """behind(proxy, header) -> a Site: the service with the header it reads, behind a proxy that changes it."""
    running = []

    def start(proxy, header=HEADER):
        web = make_server("127.0.0.1", 0, None, server_class=Threaded, handler_class=Quiet)
        address = f"http://127.0.0.1:{web.server_port}"
        app = online.App(origin=address, passcode=T.PASS, secret=T.HOST_KEY, end_day=T.END, store=Store(":memory:", Limits()), static=static, ip_header=header)
        key = "HTTP_" + header.upper().replace("-", "_")
        web.set_app(lambda env, reply: app({**env, key: proxy(env.get(key, ""))}, reply))
        threading.Thread(target=web.serve_forever, daemon=True).start()
        running.append(web)
        return check_proxy.Site(address)
    yield start
    for web in running:
        web.shutdown()
        web.server_close()


@pytest.mark.parametrize("kind,said", [
    ("writes one entry", ""), ("adds its entry at the end", ""), ("adds a balancer behind the visitor", ""),
    ("passes the visitor's own on", "invent"), ("names itself, from inside", "DEMO_IP_HEADER"), ("adds the port", "DEMO_IP_HEADER")])
def test_an_invented_address_changes_nothing_or_the_check_fails(behind, kind, said):
    problem = check_proxy.invented(behind(PROXIES[kind]), HEADER)
    assert said in problem and bool(said) == bool(problem)


SECOND = "198.51.100.20"


@pytest.mark.parametrize("kind,then,said", [
    ("writes one entry", "", ""),
    ("adds a balancer behind the visitor", "", "one address for both"),
    ("writes one entry", "nobody changes the network", "one address for both"),
    ("writes one entry", "nobody goes back", "can't tell"),
    ("writes one entry", "a restart before the second network", "can't tell"),
    ("writes one entry", "a restart after the second network", "can't tell"),
    ("adds a balancer behind the visitor", "a restart before the second network", "can't tell"),
    ("writes one entry", "a quarter of an hour", "can't tell"),
    ("adds a balancer behind the visitor", "a quarter of an hour", "can't tell")])
def test_two_networks_count_apart_or_the_check_fails(static, monkeypatch, kind, then, said):  # noqa: F811
    """A header that names one address for everybody can't be invented either. A count that is gone looks like a second visitor, so it proves nothing."""
    here, now, asked = [VISITOR], [T.time.time()], []
    make = lambda: online.App(origin=T.ORIGIN, passcode=T.PASS, secret=T.HOST_KEY, end_day=T.END, store=Store(":memory:", Limits()), static=static,  # noqa: E731
                              ip_header=HEADER, clock=lambda: now[0])
    app = [make()]

    def wrong_passcode(site, more=""):
        invented = dict(x.split(": ") for x in more.split("\r\n") if x).get(HEADER, "")
        r = T.Browser(app[0]).call("POST", "/v1/demo/sign-in", {"passcode": "not it"}, **{KEY: PROXIES[kind](invented).replace(VISITOR, here[0])})
        return r.json["error"]["code"]
    monkeypatch.setattr(check_proxy, "wrong_passcode", wrong_passcode)

    def change(words):
        asked.append(words)
        second = "second network" in words
        if then != ("nobody changes the network" if second else "nobody goes back"):
            here[0] = SECOND if second else VISITOR
        if then == f"a restart {'before' if second else 'after'} the second network":
            app[0] = make()
        if second and then == "a quarter of an hour":
            now[0] += online.TRY_WINDOW
    assert check_proxy.invented(None, HEADER) == ""
    problem = check_proxy.two_networks(None, change)
    assert said in problem and bool(said) == bool(problem) and "second network" in asked[0]


def test_a_network_that_is_not_up_yet_is_asked_again_and_not_for_ever(monkeypatch):
    words, asked = iter(["got no answer", "got no answer", "wrong_passcode", "too_many_tries"]), []
    monkeypatch.setattr(check_proxy, "wrong_passcode", lambda site: next(words))
    assert check_proxy.two_networks(None, asked.append) == "" and len(asked) == 4 and "does not answer yet" in asked[1]
    monkeypatch.setattr(check_proxy, "wrong_passcode", lambda site: "got no answer")
    assert "too little to tell" in check_proxy.two_networks(None, asked.append)


def test_a_service_that_does_not_answer_is_a_failure_with_words(behind):
    site = check_proxy.Site("http://127.0.0.1:9")  # nobody listens there
    assert "too little to tell" in check_proxy.invented(site, HEADER) and "too little to tell" in check_proxy.two_networks(site, lambda words: None)


def test_the_header_the_service_reads_is_always_among_the_invented_ones(behind):
    """A name of its own, given with --ip-header; without it the check would try only the usual ones and pass."""
    site = behind(PROXIES["passes the visitor's own on"], "X-Visitor")
    assert "invent" in check_proxy.invented(site, "X-Visitor")


def test_a_second_run_from_the_same_network_says_the_same(behind):
    good, bad = behind(PROXIES["writes one entry"]), behind(PROXIES["passes the visitor's own on"])
    for _ in range(2):
        assert check_proxy.invented(good, HEADER) == "" and "invent" in check_proxy.invented(bad, HEADER)


def test_it_tries_as_often_as_one_address_may_and_claims_a_new_one_each_time(monkeypatch):
    sent = []
    monkeypatch.setattr(check_proxy, "wrong_passcode", lambda site, more="": sent.append(more) or "wrong_passcode")
    assert "invent" in check_proxy.invented(SimpleNamespace(), HEADER)
    assert len(sent) == online.TRIES + 1 == len(set(sent)) and any("2001:db8:" in x for x in sent) and any(": 198." in x for x in sent)
    assert all(f"\r\n{name}: " in "\r\n" + x for x in sent for name in (HEADER, "X-Real-IP", "Forwarded", "X_Forwarded_For"))


def test_each_run_claims_addresses_of_its_own(monkeypatch):
    """Else a service that believes them would have counted them often enough after ten runs, and the check would pass."""
    sent, drawn = [], iter((1, 100, 2, 5000))
    monkeypatch.setattr(check_proxy.random, "randrange", lambda end: next(drawn))
    monkeypatch.setattr(check_proxy, "wrong_passcode", lambda site, more="": sent.append(more) or "wrong_passcode")
    check_proxy.invented(SimpleNamespace(), HEADER)
    first = set(sent)
    sent.clear()
    check_proxy.invented(SimpleNamespace(), HEADER)
    assert not first & set(sent)


@pytest.fixture()
def parts(monkeypatch):
    """The parts of the check, each made up and good; `parts["invented"] = ...` changes one."""
    for name, value in {"healthy": lambda site: (True, 200), "largest_file": lambda site: "/a.js", "slow_headers": lambda site: True, "slow_body": lambda site: True,
                        "slow_reply": lambda site, path: True, "stays_up": lambda *a: "", "invented": lambda site, header: "" if header == "X-Visitor" else "?",
                        "two_networks": lambda site, change: ""}.items():
        monkeypatch.setattr(check_proxy, name, value)
    return monkeypatch


@pytest.mark.parametrize("name", ["invented", "two_networks"])
def test_the_whole_check_fails_with_one_of_its_parts(parts, name):
    said = []
    assert check_proxy.check("https://demo.example.com", "X-Visitor", said.append, print) is True and said[-1].startswith("PASS")
    parts.setattr(check_proxy, name, lambda *a: "what happened")
    assert check_proxy.check("https://demo.example.com", "X-Visitor", said.append, print) is False
    assert said[-1].startswith("FAIL") and any(x.startswith("FAIL") and "what happened" in x for x in said)


@pytest.mark.parametrize("name,tried", [("stays_up", True), ("slow_reply", True), ("invented", False)])
def test_the_second_network_is_tried_after_another_failure_too_when_this_one_is_refused(parts, name, tried):
    """The proxy's own cap can fail the many connections, and the README lets that pass; the two networks must be known then."""
    said, asked = [], []
    parts.setattr(check_proxy, name, lambda *a: False if name == "slow_reply" else "what happened")
    parts.setattr(check_proxy, "two_networks", lambda site, change: asked.append(1) or "")
    assert check_proxy.check("https://demo.example.com", "X-Visitor", said.append, print) is False
    assert bool(asked) == tried == ("pass  two networks: each is counted by itself" in said) and said[-1].startswith("FAIL")


def test_the_result_says_for_which_header_it_holds_and_what_is_not_shown(parts, capsys):
    """M1: the wrong name, or one network alone, must not read like a full PASS."""
    parts.setattr(check_proxy.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    address = ["https://demo.example.com", "--ip-header", "X-Visitor"]
    assert check_proxy.main(address) == 0
    said = capsys.readouterr().out
    assert "PASS: " in said and '"ip_header": "X-Visitor"' in said and "an invented address in X-Visitor and 7 usual headers" in said
    assert check_proxy.main([*address, "--one-network"]) == 0
    said = capsys.readouterr().out
    assert "PASS" not in said and '"ip_header": "X-Visitor"' in said and "all judges count as one address" in said.splitlines()[-1]


@pytest.mark.parametrize("words,typed,why", [
    ([], True, "--ip-header"), (["--one-network"], True, "--ip-header"), (["--ip-header", "X-Visitor"], False, "--one-network"), (["--ip-header", "a b"], True, "header name")])
def test_it_does_not_start_what_it_cannot_tell(monkeypatch, capsys, words, typed, why):
    for name, value in {"healthy": lambda site: (True, 200), "largest_file": lambda site: "/a.js", "slow_headers": lambda site: True,
                        "slow_body": lambda site: True, "slow_reply": lambda site, path: True}.items():
        monkeypatch.setattr(check_proxy, name, value)
    monkeypatch.setattr(check_proxy.sys, "stdin", SimpleNamespace(isatty=lambda: typed))
    with pytest.raises(SystemExit) as stop:
        check_proxy.main(["https://demo.example.com", *words])
    said = capsys.readouterr()
    assert stop.value.code != 0 and why in said.err and "PASS" not in said.out


def test_whoever_stops_at_the_question_gets_no_pass(parts, capsys):
    def ended(site, change):
        raise EOFError
    parts.setattr(check_proxy, "two_networks", ended)
    parts.setattr(check_proxy.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    assert check_proxy.main(["https://demo.example.com", "--ip-header", "X-Visitor"]) == 1
    said = capsys.readouterr().out
    assert "FAIL" in said and "PASS" not in said


@pytest.mark.parametrize("trouble", ["", "/healthz answered 503"])
def test_the_watch_from_a_second_network_needs_no_header(monkeypatch, capsys, trouble):
    held = []
    monkeypatch.setattr(check_proxy, "stays_up", lambda site, first, visitors, hold: held.append((visitors, hold)) or trouble)
    assert check_proxy.main(["https://demo.example.com", "--watch"]) == (1 if trouble else 0) and held == [(0, 300)]
    assert capsys.readouterr().out.startswith("FAIL" if trouble else "PASS")


@pytest.mark.parametrize("name", ["X-Forwarded-For\r\nX-More: 1", "", "a b", "X:Y"])
def test_only_a_header_name_is_taken(name):
    with pytest.raises(ValueError, match="header name"):
        check_proxy.invented(SimpleNamespace(), name)
