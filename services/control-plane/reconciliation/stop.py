"""The stop of the check host (`host.serve`, PLT-038). The signal handler raises KeyboardInterrupt in the main thread,
wherever that is, and the exception alone can get lost or come at a bad moment:
- a signal that lands just before a wait begins does not wake it, and Python runs the handler only after the wait;
- raised inside `Condition.wait` or `Thread.start` it can turn into a RuntimeError, and a store or an alert channel may
  turn it into an error of its own, which then looks like a job that failed;
- raised while a lease is taken or given back it would leave the lease held.
So the request is kept in `STOP` as well. Every wait of the host is cut into slices with a `check` after each. An error
is asked whether the stop `caused` it before it counts as one; any other error is a real failure and is reported also
beside a stop. That holds on purpose for a store that swallows the stop and then fails with an error of its own, and for
a lease that could not be given back.
`held` puts the exception off while a lease is taken or given back and while a failure is recorded and reported. So a
stop waits for up to three calls in a row: `close_attempt`, `release` and the alert. No signal cuts them off, so the run
ledger, the lease store and the alert channel each need a time limit of their own.
Apart from that report no alert is started after a stop. Those not sent come at the next start: `check_missed` alerts
on every missed job again, and a job that was cut off runs once more and alerts on all it finds. Cut off in that second
run too, it is alerted as missed (`run_missed`), and its next slot alerts on what is still open.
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

    def caused(self, exc: BaseException | None) -> bool:
        """The error comes from the stop: Python keeps the exception that was being handled when another was raised."""
        seen: set[int] = set()
        while self.asked and exc is not None and id(exc) not in seen:
            if isinstance(exc, KeyboardInterrupt):
                return True
            seen.add(id(exc))
            exc = exc.__context__
        return False


STOP = Stop()
