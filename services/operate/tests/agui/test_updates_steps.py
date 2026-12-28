"""OPR-027, ADR-0097 item 9: the open streams of all companies share the threads for their steps. A company has a share
of them, so one whose services are slow but answer in time does not hold up the streams of another."""
import asyncio
import threading
import time
from functools import partial
from types import SimpleNamespace

import pytest

from agui import handle_updates_request
from agui.steps import Steps

from conftest import make  # noqa: F401  (make is a fixture)
from test_updates import FakeFeed, cfg_for, note, updates
from test_updates_alerts import soon


async def until(condition, seconds=10):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        await asyncio.sleep(0.002)
    return condition()


async def frames(res, out):
    async for frame in res.body.aiter():
        out.append(frame)


@pytest.mark.parametrize("asks", ["feed", "authorizer"])
def test_a_company_with_a_slow_service_does_not_hold_up_another_one(make, asks):
    """Ten screens of one company wait for its service. The other company's stream runs from start to end meanwhile."""
    deps, _ = make()
    over, waiting, lock = threading.Event(), [], threading.Lock()

    def slow(tenant):
        if tenant == "t_acme":
            with lock:
                waiting.append(1)
            over.wait(20)

    class Feed(FakeFeed):
        def read(self, principal, *a):
            if asks == "feed":
                slow(principal.tenant_id)
            return [note(1, tenant_id=principal.tenant_id, audience_roles=("sales", "owner"))]

    def authorize(principal, n):
        if asks == "authorizer":
            slow(principal.tenant_id)
        return frozenset(n.params)

    cfg = cfg_for(Feed(), authorize=authorize, feed_seconds=20, call_seconds=20, max_streams_per_subject=10)
    cfg.surface_roles = lambda tenant_id: {"inbox": ("sales", "owner")}
    first = [updates(deps, cfg=cfg, polls=1) for _ in range(10)]
    second = handle_updates_request(deps, method="POST", headers={"authorization": "Bearer tok-b"}, max_polls=1,
                                    host="other.example.test", body=b'{"surfaces":["inbox"]}')

    async def run():
        tasks = [asyncio.create_task(frames(res, [])) for res in first]
        full = await until(lambda: len(waiting) == cfg.steps.share and cfg.steps.waiting("t_acme") == 10 - len(waiting))
        got = []
        await asyncio.wait_for(frames(second, got), 10)
        still = len(waiting), any(t.done() for t in tasks)
        over.set()
        await asyncio.gather(*tasks)
        return full, got, still

    full, got, still = asyncio.run(run())
    assert full and b"notification.new" in b"".join(got) and b"RUN_FINISHED" in got[-1]
    assert still == (cfg.max_steps_per_tenant, False)  # all of that happened while the first company still waited
    cfg.steps._pool.shutdown(wait=True)  # the last step of a stream closes its generator, and the stream does not wait
    assert not cfg.steps._running and not cfg.steps._lines and cfg._open == {}


@pytest.mark.parametrize("fails", [False, True])
def test_the_step_that_closes_a_stream_is_counted_until_it_has_ended_and_not_after(make, fails):
    """Ten clients leave. Four of the closing steps run and are held, six wait in the line. The streams have given their
    slots back by then, and nobody is told how the closing steps end."""
    deps, _ = make()
    cfg, hold, closing, lock = cfg_for(FakeFeed(), max_streams_per_subject=10), threading.Event(), [], threading.Lock()

    def close(gen):
        with lock:
            closing.append(1)
        hold.wait(20)
        gen.close()
        if fails:
            raise RuntimeError("the last record could not be written")

    async def run():
        streams = [updates(deps, cfg=cfg, polls=50).body for _ in range(10)]
        clients = [stream.aiter() for stream in streams]
        for client in clients:
            await anext(client)
        for stream, client in zip(streams, clients):
            stream._gen = SimpleNamespace(close=partial(close, stream._gen))
            await client.aclose()

    asyncio.run(run())
    assert soon(lambda: len(closing) == cfg.steps.share) and cfg._open == {}
    assert cfg.steps._running == {"t_acme": cfg.steps.share} and cfg.steps.waiting("t_acme") == 10 - cfg.steps.share
    hold.set()
    assert soon(lambda: len(closing) == 10)  # all of them have begun, so the pool has them
    cfg.steps._pool.shutdown(wait=True)
    assert not cfg.steps._running and not cfg.steps._lines


# -- the share itself ------------------------------------------------------------------------------------------------
def test_a_company_runs_its_share_and_the_rest_in_the_order_they_came():
    steps, gates, ran = Steps(2, 8), [threading.Event() for _ in range(6)], []

    def step(i):
        ran.append(i)
        gates[i].wait(20)
        return i

    work = [steps.submit("a", step, i) for i in range(6)]
    assert steps.waiting("a") == 4
    assert [steps.submit("b", lambda: "ok").result(5) for _ in range(3)] == ["ok"] * 3
    for i in range(6):  # each end lets exactly the next one in
        gates[i].set()
        assert work[i].result(5) == i
        assert steps.waiting("a") == max(0, 3 - i) and soon(lambda: len(ran) == min(6, i + 3))
    assert ran[2:] == [2, 3, 4, 5] and sorted(ran[:2]) == [0, 1]
    assert not steps._running and not steps._lines  # nothing is kept about a company that is quiet


@pytest.mark.parametrize("per_company,total,share", [(4, 8, 4), (8, 8, 7), (20, 8, 7), (4, 2, 1), (4, 1, 1), (0, 8, 1)])
def test_a_share_is_never_all_threads_and_never_none(per_company, total, share):
    assert Steps(per_company, total).share == share


def test_an_error_and_a_step_nobody_wants_any_more_give_the_place_on():
    steps, gate, ran = Steps(1, 2), threading.Event(), []
    first = steps.submit("a", lambda: gate.wait(20) and 1 / 0)
    dropped, third = steps.submit("a", ran.append, "dropped"), steps.submit("a", ran.append, "third")
    assert dropped.cancel()
    gate.set()
    with pytest.raises(ZeroDivisionError):
        first.result(5)
    third.result(5)
    assert ran == ["third"] and not steps._running and not steps._lines


def test_a_step_whose_thread_cannot_start_never_runs_and_gives_its_place_back_once(monkeypatch):
    """The pool puts a step into its own line before it starts a thread for it. When that fails, a thread that is there
    already finds the step later, although whoever asked for it was told that it failed."""
    steps, gate, ran = Steps(1, 3), threading.Event(), []

    def fails(thread):
        raise RuntimeError("can't start new thread")

    first, waits = steps.submit("a", gate.wait, 20), steps.submit("a", ran.append, "a, from the line")
    assert soon(first.running)
    with monkeypatch.context() as no_more:
        no_more.setattr(threading.Thread, "start", fails)
        with pytest.raises(RuntimeError):
            steps.submit("b", ran.append, "b")
        gate.set()
        with pytest.raises(RuntimeError):
            waits.result(5)
    assert steps.submit("c", lambda: "ok").result(5) == "ok"  # it came after both, so they have been passed by now
    assert ran == [] and soon(lambda: not steps._running) and not steps._lines


@pytest.mark.parametrize("error", [RuntimeError, MemoryError, SystemExit])
def test_whatever_stops_a_step_from_the_line_the_ended_one_is_answered_and_no_place_is_lost(monkeypatch, error):
    steps, gate, ran = Steps(1, 3), threading.Event(), []
    first, waits = steps.submit("a", lambda: gate.wait(20) and "ok"), steps.submit("a", ran.append, "from the line")
    submit, failed = steps._pool.submit, []

    def fails_once(*a):
        if not failed:
            failed.append(a)
            raise error("no")
        return submit(*a)

    monkeypatch.setattr(steps._pool, "submit", fails_once)
    behind = steps.submit("a", lambda: "ran")
    gate.set()
    assert first.result(5) == "ok"
    with pytest.raises(error):
        waits.result(5)
    assert behind.result(5) == "ran" and ran == []
    assert soon(lambda: not steps._running) and not steps._lines


@pytest.mark.parametrize("from_the_line", [False, True])
def test_a_step_that_a_thread_took_before_the_pool_raised_is_answered_and_counted_once(from_the_line):
    steps, gate = Steps(1, 3), threading.Event()
    before = [steps.submit("a", gate.wait, 20)] if from_the_line else []

    def quick(run, step):
        run(step)
        raise RuntimeError("can't start new thread")

    steps._pool.submit = quick
    work = steps.submit("a", lambda: "ok")
    gate.set()
    assert work.result(5) == "ok" and all(w.result(5) for w in before)
    assert soon(lambda: not steps._running) and not steps._lines


def test_when_the_process_stops_whoever_waits_is_told():
    steps, gate = Steps(1, 2), threading.Event()
    first, second = steps.submit("a", gate.wait, 20), steps.submit("a", lambda: "never")
    steps._pool.shutdown(wait=False)
    gate.set()
    assert first.result(5)
    with pytest.raises(RuntimeError):
        second.result(5)
    with pytest.raises(RuntimeError):
        steps.submit("a", lambda: "never")
    assert not steps._running and not steps._lines
