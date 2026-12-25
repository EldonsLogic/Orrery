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


@pytest.mark.parametrize("kind,good", [("writes one entry", True), ("adds a balancer behind the visitor", False)])
def test_another_network_is_another_visitor_or_the_check_fails(behind, kind, good):
    """The second half: a header that names one address for everybody can't be invented either."""
    here = [VISITOR]
    site = behind(lambda sent: PROXIES[kind](sent).replace(VISITOR, here[0]))
    assert check_proxy.invented(site, HEADER) == ""
    here[0] = "198.51.100.20"
    assert check_proxy.other_network(site) == ("" if good else "the service sees one address for every visitor, so all judges would share one limit")


def test_a_service_that_does_not_answer_is_a_failure_with_words(behind):
    site = check_proxy.Site("http://127.0.0.1:9")  # nobody listens there
    assert "too little to tell" in check_proxy.invented(site, HEADER) and "too little to tell" in check_proxy.other_network(site)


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


@pytest.mark.parametrize("problem", ["", "a visitor can invent an address, so every limit per address is gone"])
def test_the_whole_check_fails_with_it(monkeypatch, problem):
    for name, value in {"healthy": lambda site: (True, 200), "largest_file": lambda site: "/a.js", "slow_headers": lambda site: True, "slow_body": lambda site: True,
                        "slow_reply": lambda site, path: True, "stays_up": lambda *a: "", "invented": lambda site, header: problem if header == "X-Visitor" else "?"}.items():
        monkeypatch.setattr(check_proxy, name, value)
    said = []
    assert check_proxy.check("https://demo.example.com", said.append, "X-Visitor") is (not problem)
    assert said[-1].startswith("FAIL" if problem else "PASS") and ("--other-network" in said[-1]) is (not problem)


@pytest.mark.parametrize("name", ["X-Forwarded-For\r\nX-More: 1", "", "a b", "X:Y"])
def test_only_a_header_name_is_taken(name):
    with pytest.raises(ValueError, match="header name"):
        check_proxy.invented(SimpleNamespace(), name)
