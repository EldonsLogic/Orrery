"""The stop of the check host (`host.serve`, PLT-038). The signal handler raises KeyboardInterrupt in the main thread,
wherever that is, and the exception alone can get lost or come at a bad moment:
- a signal that lands just before a wait begins does not wake it, and Python runs the handler only after the wait;
- raised inside `Condition.wait` or `Thread.start` it can turn into a RuntimeError, and a store or an alert channel may
  turn it into an error of its own, which then looks like a job that failed;
- raised while a lease is taken or given back it would leave the lease held.
So the request is kept in `STOP` as well: every wait of the host is cut into slices with a `check` after each, every
error is checked before it counts as one, and `held` puts the exception off until the lease call is over.
One per process, like the signal handlers it belongs to: for a process whose runs are all in the main thread, as `serve`
has it."""
from __future__ import annotations

SLICE_SECONDS = 1.0  # the longest single wait: a stop that did not wake the main thread is seen after it


class Stop:
    def __init__(self) -> None:
        self.asked = False  # a stop signal came
        self.held = False  # the exception waits; whoever sets this clears it and calls `check`

    def handler(self, *_: object) -> None:
        """Raises for the first signal only: a second one does not cut off the cleaning up."""
        first, self.asked = not self.asked, True
        if first and not self.held:
            raise KeyboardInterrupt

    def check(self) -> None:
        if self.asked and not self.held:
            raise KeyboardInterrupt


STOP = Stop()
