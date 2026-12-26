"""OPR-027: an open updates stream holds no worker thread while it waits, and gives its slot back on disconnect."""
import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agui.streaming import ALIVE, Pause, UpdatesStream

from conftest import HOST, make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, allow_all, _need_web_stack, cfg_for, note, updates

KEY_U1 = ("t_acme", "u_1")


def open_stream(deps, cfg, polls=50):
    res = updates(deps, cfg=cfg, polls=polls)
    assert res.status == 200
    return res


async def until(condition, seconds=10):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        await asyncio.sleep(0.005)


def test_async_iteration_sends_the_same_frames(make):
    deps, _ = make()
    cfg = cfg_for(FakeFeed([note(1)]), poll_seconds=0)
    res = open_stream(deps, cfg, polls=2)

    async def run():
        return [f async for f in res.body.aiter()]

    raw = b"".join(asyncio.run(run())).decode()
    assert "notification.new" in raw and "live.update" in raw and "RUN_FINISHED" in raw
    assert cfg._open == {}


def test_waiting_streams_hold_no_worker_thread(make):
    """Sixty idle streams on two worker threads: all of them reach their wait at the same time. With a thread per
    stream (a sleep inside the generator) only two could ever be waiting."""
    deps, _ = make()
    n = 60
    cfg = cfg_for(FakeFeed(), poll_seconds=30, step_workers=2, max_streams_per_subject=n,
                  max_streams_per_tenant=n, max_streams_total=n)
    responses = [open_stream(deps, cfg) for _ in range(n)]
    pinged = []

    async def consume(res):
        async for frame in res.body.aiter():
            if b"live.ping" in frame:
                pinged.append(1)

    async def run():
        tasks = [asyncio.create_task(consume(r)) for r in responses]
        await until(lambda: len(pinged) >= n)
        workers = len(cfg.steps._pool._threads)  # every thread this stream's pool ever started
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await until(lambda: not cfg._open)
        return workers

    workers = asyncio.run(run())
    assert len(pinged) == n and 1 <= workers <= 2
    assert cfg._open == {}  # cancelled streams give every slot back


@pytest.mark.parametrize("waits", ["for a service", "in the line of its company"])
def test_a_stream_says_that_it_is_alive_while_its_next_frame_takes_long(make, waits):
    """The step goes on only after a comment line has arrived, so the line came while it still waited."""
    deps, _ = make()
    entered, leave = threading.Event(), threading.Event()

    class Slow(FakeFeed):
        def read(self, *a):
            if waits == "for a service":
                entered.set()
                leave.wait(10)
            return super().read(*a)

    cfg = cfg_for(Slow([note(1)]), poll_seconds=0, feed_seconds=20, alive_seconds=0.01)
    if waits == "in the line of its company":
        entered.set()
        for _ in range(cfg.steps.share):
            cfg.executor("t_acme").submit(leave.wait, 10)
    res = open_stream(deps, cfg, polls=1)

    async def run():
        got, alive = [], 0
        async for frame in res.body.aiter():
            if frame == ALIVE:
                alive += entered.is_set() and not leave.is_set()
                if alive == 2:  # and again after the same time
                    leave.set()
            else:
                got.append(frame)
        return b"".join(got), alive

    raw, alive = asyncio.run(run())
    assert alive == 2 and raw.count(b"data: ") == raw.count(b"\n\n") == 4  # started, the item's two frames, finished
    assert b"notification.new" in raw and b"RUN_FINISHED" in raw and cfg._open == {}


def test_the_time_to_a_comment_line_is_counted_from_the_last_bytes(monkeypatch):
    """On a clock that only the waits and the pause move. The steps take 4, 3, 23 and 0 s; the pause takes 2 s."""
    now, takes, timeouts, real = [0.0], [4, 3, 23, 0], [], asyncio

    async def wait(steps, timeout):
        timeouts.append(timeout)
        assert len(timeouts) < 20, "it never stops asking"
        spent = min(timeout, takes[0])
        now[0], takes[0] = now[0] + spent, takes[0] - spent
        if takes[0]:
            return set(), steps
        takes.pop(0)
        return await real.wait(steps)

    async def sleep(seconds):
        now[0] += seconds

    def loop():
        return SimpleNamespace(time=lambda: now[0], run_in_executor=real.get_running_loop().run_in_executor)

    monkeypatch.setattr("agui.streaming.asyncio", SimpleNamespace(wait=wait, sleep=sleep, get_running_loop=loop))

    async def run(stream):
        return [(now[0], frame) async for frame in stream.aiter()]

    with ThreadPoolExecutor(1) as pool:
        steps = (item for item in (b"one", Pause(2), b"two"))
        got = real.run(run(UpdatesStream(steps, lambda: None, None, lambda: pool, 10)))
    assert got == [(4, b"one"), (14, ALIVE), (24, ALIVE), (32, b"two")]
    assert timeouts == [10, 10, 5, 10, 10, 10]  # the third step began 5 s after the last bytes


def test_a_client_that_leaves_at_a_comment_line_gives_the_slot_back_once_the_step_ends(make):
    deps, _ = make()
    entered, leave = threading.Event(), threading.Event()

    class Slow(FakeFeed):
        def read(self, *a):
            entered.set()
            leave.wait(10)
            return []

    cfg = cfg_for(Slow(), poll_seconds=0, feed_seconds=20, alive_seconds=0.01)
    res = open_stream(deps, cfg)

    async def run():
        frames = res.body.aiter()
        async for frame in frames:
            if frame == ALIVE and entered.is_set():
                break
        await frames.aclose()
        held = dict(cfg._open)
        leave.set()
        await until(lambda: not cfg._open)
        return held

    assert asyncio.run(run()) == {KEY_U1: 1} and cfg._open == {}


@pytest.mark.parametrize("ends", ["the client leaves while the item is asked about", "sending fails", "the server stops"])
def test_the_count_of_a_shown_item_is_over_however_the_stream_ends_at_its_frame(make, ends):
    """Three polls without an answer, then a yes and the frame, which nobody gets."""
    _need_web_stack()
    from agui.app import create_app
    deps, _ = make()
    asked, entered, leave = [], threading.Event(), threading.Event()

    def authorize(principal, n):
        asked.append(n.seq)
        if len(asked) <= 3:
            raise RuntimeError("down")
        if len(asked) == 5 and ends.startswith("the client"):
            entered.set()
            leave.wait(10)
        return allow_all(principal, n)

    cfg = deps.updates = cfg_for(FakeFeed([note(1)]), authorize=authorize, poll_seconds=0, call_seconds=20)
    counted, sent = [], []

    async def run():
        body, gone = [{"type": "http.request", "body": b'{"surfaces": ["inbox"]}'}], asyncio.Event()

        async def receive():
            if body:
                return body.pop()
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            raw = message.get("body", b"")
            if b"live.ping" in raw:
                counted.append(len(cfg._tries._companies) + len(cfg._own_tries._companies))
            if b"notification.new" in raw:
                if ends == "the server stops":
                    cfg.steps._pool.shutdown(wait=False)
                raise OSError("gone")
            sent.append(raw)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https",
                 "path": "/v1/agent/updates", "raw_path": b"/v1/agent/updates", "query_string": b"", "root_path": "",
                 "headers": [(b"host", HOST.encode()), (b"authorization", b"Bearer tok-a")]}
        served = asyncio.create_task(create_app(deps)(scope, receive, send))
        if ends.startswith("the client"):
            await until(entered.is_set)
            gone.set()
            await asyncio.wait({served}, timeout=10)
            leave.set()
        await asyncio.gather(served, return_exceptions=True)
        await until(lambda: not cfg._open)

    asyncio.run(run())
    assert counted == [2, 2, 2] and len(asked) == 5 and b"notification.new" not in b"".join(sent)
    assert not cfg._open and not cfg._tries._companies and not cfg._own_tries._companies


def test_cancel_while_a_step_is_running_releases_once_the_step_ends(make):
    deps, _ = make()
    entered, leave = threading.Event(), threading.Event()

    class Slow(FakeFeed):
        def read(self, principal, surfaces, cursor, limit):
            entered.set()
            leave.wait(5)
            return []

    cfg = cfg_for(Slow(), poll_seconds=0)
    res = open_stream(deps, cfg)

    async def run():
        async def consume():
            async for _ in res.body.aiter():
                pass

        task = asyncio.create_task(consume())
        await until(entered.is_set)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        res.body.close()  # closing while the worker is still inside the generator must not raise
        held = dict(cfg._open)
        leave.set()
        await until(lambda: not cfg._open)
        return held

    held = asyncio.run(run())
    assert held == {KEY_U1: 1}  # the slot stays taken while its work still runs
    assert cfg._open == {}


def _asgi_call(app, cfg, spec_version, mode):
    """Drive the real route. `mode` is how the client goes away: it sends http.disconnect (ASGI before 2.4), or a
    send raises OSError (2.4 and later), on the second body frame or already on the response start."""
    body = json.dumps({"surfaces": ["inbox"]}).encode()
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": spec_version}, "http_version": "1.1",
             "method": "POST", "path": "/v1/agent/updates", "raw_path": b"/v1/agent/updates", "query_string": b"",
             "root_path": "", "scheme": "http", "server": (HOST, 80), "client": ("127.0.0.1", 1),
             "headers": [(b"host", HOST.encode()), (b"authorization", b"Bearer tok-a"),
                         (b"content-length", str(len(body)).encode())]}

    async def run():
        gone = asyncio.Event()
        sent, requests = [], []

        async def receive():
            if not requests:
                requests.append(1)
                return {"type": "http.request", "body": body, "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if mode == "oserror_on_start" and message["type"] == "http.response.start":
                raise OSError("gone")
            if message["type"] == "http.response.body":
                if mode == "oserror" and sent:
                    raise OSError("gone")
                sent.append(message["body"])
                if mode == "disconnect":
                    gone.set()

        try:
            await asyncio.wait_for(app(scope, receive, send), 5)
        except asyncio.TimeoutError:
            raise
        except Exception:
            pass  # Starlette reports a vanished client as an exception; the slot is what we check
        await until(lambda: not cfg._open, 5)

    asyncio.run(run())


@pytest.mark.parametrize("spec,mode", [("2.3", "disconnect"), ("2.4", "oserror"), ("2.4", "oserror_on_start")])
def test_slot_is_released_when_the_client_disconnects(make, monkeypatch, spec, mode):
    _need_web_stack()
    import agui.updates as up
    from agui.app import create_app
    deps, _ = make()
    cfg = cfg_for(FakeFeed(), poll_seconds=30, max_polls=50)
    deps.updates = cfg
    kept = []  # hold every stream so garbage collection (__del__) cannot be what frees the slot
    real = up.UpdatesStream

    def keep(*a, **k):
        s = real(*a, **k)
        kept.append(s)
        return s

    monkeypatch.setattr(up, "UpdatesStream", keep)
    _asgi_call(create_app(deps), cfg, spec, mode)
    assert len(kept) == 1
    assert cfg._open == {}
