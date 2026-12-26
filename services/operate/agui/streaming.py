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


@dataclass(frozen=True)
class Pause:
    seconds: float


class UpdatesStream:
    def __init__(self, gen, release, sleep, executor):
        """`executor` is a callable returning where the steps run (`submit`); synchronous use never calls it."""
        self._gen, self._release, self._sleep, self._executor = gen, release, sleep, executor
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
        try:
            while not self._done:
                run = contextvars.copy_context().run
                self._step = loop.run_in_executor(self._executor(), run, next, self._gen, _END)
                item = await asyncio.shield(self._step)  # a cancel never abandons a step half way
                self._step = None
                if item is _END:
                    return
                if isinstance(item, Pause):
                    await asyncio.sleep(item.seconds)
                    continue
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
