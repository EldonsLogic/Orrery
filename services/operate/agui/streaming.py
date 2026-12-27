"""Drives a polling stream without holding a thread while it waits (OPR-027, Q-834 option a).

The stream logic stays one synchronous generator that yields `bytes` frames and `Pause` markers. Iterated
synchronously, a Pause calls `sleep`. Iterated with `aiter()`, a Pause is an `asyncio.sleep` and only the steps
between pauses (token check, feed read, authorization) run on a small thread pool (`steps.py`). The stream's slot is
given back once, on end, error, close, cancellation or garbage collection, and never while one of its steps is still
running."""
from __future__ import annotations

import asyncio
import contextvars
from dataclasses import dataclass

_END = object()
ALIVE = b":\n\n"  # a comment line of server-sent events: it says nothing and every client skips it


@dataclass(frozen=True)
class Pause:
    seconds: float


class UpdatesStream:
    def __init__(self, gen, release, sleep, executor, alive_seconds: float = 10.0):
        """`executor` is a callable returning where the steps run (`submit`); synchronous use never calls it.
        `alive_seconds`: with no bytes for so long and a step that waits or runs, `aiter` sends a comment line."""
        self._gen, self._release, self._sleep, self._executor = gen, release, sleep, executor
        self._alive = alive_seconds
        self._done = self._async = False
        self._step = None  # the future of a step running on the pool

    def __iter__(self):
        return self

    def __next__(self):
        try:
            while True:
                item = next(self._gen)
                if not isinstance(item, Pause):
                    return item
                self._sleep(item.seconds)
        except BaseException:
            self.close()
            raise

    async def aiter(self):
        loop, self._async = asyncio.get_running_loop(), True
        last = loop.time()  # when bytes were last sent
        try:
            while not self._done:
                run = contextvars.copy_context().run
                self._step = loop.run_in_executor(self._executor(), run, next, self._gen, _END)
                # `wait` leaves the step alone when time is up or the client goes: a step is never abandoned half way
                while not (await asyncio.wait({self._step}, timeout=max(0.0, last + self._alive - loop.time())))[0]:
                    last = loop.time()
                    yield ALIVE
                item, self._step = self._step.result(), None
                if item is _END:
                    return
                if isinstance(item, Pause):
                    await asyncio.sleep(item.seconds)
                    continue
                last = loop.time()
                yield item
        finally:
            self.close()

    def close(self):
        step = self._step
        if step is not None and not step.done():  # the generator is executing: close when the step has ended
            step.add_done_callback(self._after_step)
            return
        if self._done:
            return
        self._done = True
        self._release()
        if self._async:  # the generator writes its last audit record as it closes: not on the event loop
            try:
                self._executor().submit(self._gen.close)
                return
            except RuntimeError:  # the process is stopping and the pool takes no more work
                pass
        self._gen.close()

    def _after_step(self, future):
        if not future.cancelled():
            future.exception()  # retrieved: nobody is left to receive it
        self._step = None
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
