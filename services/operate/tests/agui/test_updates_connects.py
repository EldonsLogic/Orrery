"""OPR-027, ADR-0097 item 9: opening a stream asks the tenant lookup and the identity service. That runs on threads of
its own, so connects that hang never hold up an open stream, and one company has only a share of them. Through the real
route."""
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import HOST, make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, _need_web_stack, cfg_for, updates
from test_updates_alerts import soon
from test_updates_async import until
from test_updates_calls import SOON, hang  # noqa: F401  (hang is a fixture)

OTHER = "other.example.test"
WHERE = json.dumps({"surfaces": ["inbox"]}).encode()


async def request(app, host=HOST, token=None, frames=None, method="POST"):
    """One request through the route: (status, headers). `frames` collects what a stream sends while it runs."""
    signed = [(b"authorization", b"Bearer " + token.encode())] if token else []
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
             "method": method, "path": "/v1/agent/updates", "raw_path": b"/v1/agent/updates", "query_string": b"",
             "root_path": "", "scheme": "http", "server": (host, 80), "client": ("127.0.0.1", 1),
             "headers": [(b"host", host.encode())] + signed}
    asked, start = [], []

    async def receive():
        if not asked:
            asked.append(1)
            return {"type": "http.request", "body": WHERE, "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        if message["type"] == "http.response.start":
            start.append(message)
        elif frames is not None:
            frames.append(message["body"])

    await app(scope, receive, send)
    return start[0]["status"], dict(start[0]["headers"])


@pytest.fixture
def world(make):
    _need_web_stack()
    from agui.app import create_app
    deps, _ = make()

    def build(**kw):
        kw = {"call_seconds": 10, "poll_seconds": 0.01, "max_polls": 2, **kw}
        deps.updates = cfg = cfg_for(FakeFeed(), **kw)
        cfg.surface_roles = lambda tenant_id: {"inbox": ("owner", "sales")}
        return create_app(deps), cfg

    return deps, build


async def end(tasks):
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def test_connects_that_hang_do_not_hold_up_an_open_stream(world):
    deps, build = world
    app, cfg = build(max_polls=10 ** 6)
    known, over, asked = deps.resolve_tenant, threading.Event(), []

    def lookup(host):
        return known(host) if host == OTHER else asked.append(host) or over.wait(20) and None

    deps.resolve_tenant = lookup

    async def run():
        frames = []
        tasks = [asyncio.create_task(request(app, OTHER, "tok-b", frames))]
        await until(lambda: len(frames) > 2)
        tasks += [asyncio.create_task(request(app, f"made-up-{i}.example.test")) for i in range(40)]  # nobody signed in
        await until(lambda: len(asked) >= cfg.step_workers)
        before = len(frames)
        await until(lambda: len(frames) > before + 20, 8)  # less than the 10 s after which the lookups give up
        went_on = len(frames) > before + 20
        over.set()
        await end(tasks)
        return went_on

    assert asyncio.run(run())


def test_a_company_has_a_share_of_the_connects_and_another_company_connects(world):
    deps, build = world
    app, cfg = build()
    verify, over = deps.verifier.verify, threading.Event()
    deps.verifier.verify = lambda token, tenant: (tenant == "t_acme" and over.wait(20), verify(token, tenant))[1]

    async def run():
        tasks = [asyncio.create_task(request(app, HOST, "tok-a")) for _ in range(cfg.max_connects_per_tenant + 4)]
        await until(lambda: sum(t.done() for t in tasks) == 4)
        refused = [t.result() for t in tasks if t.done()]
        other = await asyncio.wait_for(request(app, OTHER, "tok-b"), 5)
        running = cfg.connects.running()
        over.set()
        await asyncio.gather(*tasks)
        return refused, other[0], running

    refused, other, running = asyncio.run(run())
    assert [(status, headers[b"retry-after"]) for status, headers in refused] == [(429, b"5")] * 4
    assert other == 200 and running == cfg.max_connects_per_tenant == 10
    assert cfg.connects.running() == 0 and cfg._open == {}


def test_the_process_has_a_limit_of_connects_and_a_host_we_do_not_serve_takes_no_place(world):
    deps, build = world
    alerts = []
    app, cfg = build(max_connects_per_tenant=2, max_connects_total=4, on_alert=lambda *a: alerts.append(a))
    over = threading.Event()
    deps.resolve_tenant = lambda host: over.wait(20) and None

    async def run():
        tasks = [asyncio.create_task(request(app, f"made-up-{i // 2}.example.test")) for i in range(4)]
        await until(lambda: cfg.connects.running() == 4)
        out = [(await asyncio.wait_for(request(app, host), 5))[0] for host in (HOST, OTHER, "127.0.0.1", "evil.test")]
        out.append((await asyncio.wait_for(request(app, method="GET"), 5))[0])
        over.set()
        await asyncio.gather(*tasks)
        return out

    assert asyncio.run(run()) == [429, 429, 401, 401, 405]
    assert cfg.connect_refused_count == 2 and soon(lambda: alerts) and alerts == [("connect_refused", "")]


def test_a_place_is_given_back_after_a_timeout_and_after_an_error(world, monkeypatch, hang):
    import agui.app
    deps, build = world
    app, cfg = build(call_seconds=SOON, max_connects_per_tenant=2)
    known, deps.resolve_tenant = deps.resolve_tenant, hang
    assert [asyncio.run(request(app))[0] for _ in range(6)] == [500] * 6 and cfg.connects.running() == 0

    def broken(*a, **kw):
        raise RuntimeError("a fault in the handler")

    with monkeypatch.context() as m:
        m.setattr(agui.app, "handle_updates_request", broken)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                asyncio.run(request(app))
    assert soon(lambda: cfg.connects.running() == 0)
    deps.resolve_tenant, cfg.call_seconds = known, 5
    assert asyncio.run(request(app, OTHER, "tok-b"))[0] == 200


def test_a_client_that_goes_away_while_it_connects_leaves_no_place_and_no_slot_behind(world, monkeypatch):
    import agui.app
    deps, build = world
    app, cfg = build()
    answers, real = [], agui.app.handle_updates_request  # kept: the garbage collector must not be what frees the slot
    monkeypatch.setattr(agui.app, "handle_updates_request",
                        lambda *a, **kw: answers.append(real(*a, **kw)) or answers[-1])
    verify, asked, over = deps.verifier.verify, threading.Event(), threading.Event()
    deps.verifier.verify = lambda *a: (asked.set(), over.wait(20), verify(*a))[2]

    async def run():
        task = asyncio.create_task(request(app, HOST, "tok-a"))
        await until(asked.is_set)
        await end([task])
        still = cfg.connects.running()  # its work goes on, so its place stays taken
        over.set()
        await until(lambda: answers and not cfg.connects.running() and not cfg._open)
        return still, answers[0].status

    assert asyncio.run(run()) == (1, 200) and cfg.connects.running() == 0 and cfg._open == {}


@pytest.mark.parametrize("where", ["identity service", "screen map"])
def test_what_hangs_while_connecting_takes_no_place_of_an_open_stream(make, hang, where):
    """Anybody can send connects with a made-up token. They must not get the identity checks of open streams refused."""
    deps, _ = make()
    cfg, known = cfg_for(FakeFeed(), call_seconds=SOON), deps.verifier.verify
    if where == "screen map":
        cfg.surface_roles = hang
    else:
        deps.verifier.verify = hang
    assert [updates(deps, cfg=cfg).status for _ in range(5)] == [500] * 5
    assert cfg._connecting.stuck() == 4 and cfg._calls.stuck() == 0
    cfg.call_seconds = 5
    assert cfg.ask("verify", "t_acme", 5, known, "tok-a", "t_acme").subject == "u_1"


def test_a_connect_that_never_started_gives_its_place_back():
    from agui.connects import Connects
    connects, over = Connects(5, 5), threading.Event()
    connects._pool = ThreadPoolExecutor(1)
    connects.submit("a", lambda: over.wait(20))
    waiting = connects.submit("a", lambda: None)
    assert waiting.cancel() and connects.running() == 1
    over.set()
    assert soon(lambda: connects.running() == 0) and not connects._running  # nothing is kept about a quiet company
    connects._pool.shutdown()
    with pytest.raises(RuntimeError):
        connects.submit("a", lambda: None)
    assert connects.running() == 0
