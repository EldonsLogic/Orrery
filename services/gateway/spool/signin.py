"""PLT-028 slice 6: the sign-in window of the `preauth` file (gateway-audit-spool.md 2.3, sections 3, 4.6 and 6.5).

A sign-in request is known only by its `SigninMark`, a static marker that route registration sets in code; never by
path, verb or request content. Which code registers it (the spool, the listener row or the route table) is open
(T82, T98); the spool checks the mark it is given, that the record names the same route, and that its
`param_count` is given and at most the mark's `max_params` (#1133 L1).

The window opens while the `tenant` file is `waiting_store`, no report of the `tenant` file has been confirmed for
30 s, or either file is `key_missing`. It closes only when a report of the `tenant` file is confirmed after it opened,
is under 30 s old, neither of the other two holds, and path R would admit a record in `preauth` again (5.1). Inside
it a sign-in that path R would refuse is served and counted once as `preauth_unrecorded`; outside it, or with the
`preauth` file failed, stopped or closing, it gets 429 like any other unverified request. Our readings, provisional
(P), not the spec owner's: the 30 s are the `tenant` file's report (6.5 keeps one per file), `stopping` refuses, and
a `tenant` file that is not `ready` refuses the sign-in (the instance refuses everything, README condition 7); without
a `tenant` file only the `preauth` file's own `key_missing` opens the window; the window's openings and closings are
counts in `refusal_counts()` and the aggregate (`signin_window_opened`, `signin_window_closed`) though they refuse
nothing (Q-634 owns the aggregate's fields).
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Mapping

from .admission import ordinary_refusal
from .constants import STATE_KEY_MISSING, UNCONFIRMED_ALERT_SECONDS
from .errors import RecordRefused, SpoolNotServing

_monotonic = time.monotonic
SIGNIN_UNRECORDED = "preauth_unrecorded"  # 4.6: the reason a served sign-in is counted under
# Path R reasons that a sign-in inside the window is served through: the 5.1 limits, the 5.3 guard, a missing key.
# `not_serving` and `stopping` refuse (4.6: only a failed `preauth` file refuses sign-in; closing counts as one, (P)).
SIGNIN_SERVED_OVER = frozenset({"buffer_full", "file_limit", "file_cap", "volume_floor", "guard_unreadable",
                                "key_missing"})
_NOT_IN_A_STATIC_ROUTE = frozenset("{}<>:*?#%")


@dataclass(frozen=True)
class SigninMark:
    """The `signin` marker of one registered route (3, 4.6): its route template and how many identifier segments
    may follow it. A parametrised target is refused: a sign-in route is static."""

    route: str
    max_params: int = 0

    def __post_init__(self) -> None:
        route = self.route
        if not isinstance(route, str) or not route.startswith("/") or not route.isprintable() or \
                any(c.isspace() or c in _NOT_IN_A_STATIC_ROUTE for c in route):
            raise ValueError("a sign-in route is a static path template")
        if type(self.max_params) is not int or self.max_params != 0:
            raise ValueError("a sign-in route has no parametrised target (max_params must be 0)")


class SigninWindow:
    """Mixed into `SpoolFile`. The window's state changes only under the `preauth` buffer mutex; the `tenant` file's
    flags are read under its own mutex, taken inside (the order of `held_rows`, 5.3), never the other way round."""

    def _init_signin(self) -> None:
        self._tenant_file: Any = None  # `preauth` only: the `tenant` file passed to `start`
        self._signin_opened_at: float | None = None  # None: closed
        self._signin_why = ""  # why it opened last; under the `preauth` buffer mutex
        self._signin_told = False  # the state the last page told; the flusher thread only

    @property
    def signin_window_open(self) -> bool:
        """4.6, as a metric; also moves the window (only a `preauth` file started with `tenant_file` has one)."""
        with self._ledger.mutex:
            return self._signin_now()

    def record_signin(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any], outcome: Mapping[str, Any],
                      mark: SigninMark) -> bool:
        """Path R for a request on a route with the `signin` marker (4.6). True: serve it (buffered, or counted as
        `preauth_unrecorded` inside the window). False: answer 429 `rate_limited`. Raises as `buffer_record` does, and
        `SpoolNotServing` when the `tenant` file is not `ready`. After the id checks every refusal is counted (5.2
        step 3)."""
        self._check_ids(audit_id, tenant_id)  # first: no unchecked text becomes a counter key
        tenant, error = self._tenant_file, None
        if self.stream != "preauth":
            error = RecordRefused("sign-in records go to the preauth file")
        elif type(mark) is not SigninMark:  # never a flag, a string or a look-alike: the mark set at registration
            error = RecordRefused("a sign-in record needs the route's SigninMark")
        elif not isinstance(fields, Mapping) or fields.get("route") != mark.route:
            error = RecordRefused("the record's route is not the marked route")
        elif type(fields.get("param_count")) is not int or not 0 <= fields["param_count"] <= mark.max_params:
            error = RecordRefused("the record's parameter count is missing or above the mark's")  # #1133 L1
        elif tenant is not None and not tenant.ready:
            error = SpoolNotServing(f"tenant spool is {tenant.state}: the instance is not ready")
        if error is not None:
            with self._ledger.mutex:
                reason = "instance_not_ready" if isinstance(error, SpoolNotServing) else "signin_refused"
                self._ledger.refused[(tenant_id, "R", reason)] += 1
            raise error
        return self._path_r(audit_id, tenant_id, fields, outcome, signin=True)

    def _signin_tick(self, tell: bool = False) -> None:
        """The flusher's round: an outage with no sign-in still opens the window, and a drained backlog closes it.
        With `tell` (the flusher's round, never `start`) each change since the last round pages, outside the mutex,
        as the guard's does (README conditions 8 and 10): `signin_window_open` with why it opened, `signin_window_closed`
        (#1133 L3). A window that opens and closes between two rounds is in the counts only."""
        if self.stream != "preauth":
            return
        with self._ledger.mutex:
            now = self._signin_now()
            why = self._signin_why
        if tell and now != self._signin_told:
            self._signin_told = now
            closed = "a report confirmed and the backlog within R"
            event = "signin_window_open" if now else "signin_window_closed"
            self._page(event, f"{self.stream}: {why if now else closed}")

    def _signin_now(self) -> bool:
        """With the `preauth` buffer mutex held: open or close the window as 4.6 says, and return whether it is open.
        Each opening and closing is counted (`signin_window_opened`, `signin_window_closed`), so the aggregate of that
        minute says it (P, Q-634)."""
        if self.stream != "preauth":
            return False
        tenant, now = self._tenant_file, _monotonic()
        if tenant is None:  # only this file's own missing key is known (P)
            waiting = stale = False
            confirmed, key_missing = None, self.state == STATE_KEY_MISSING
        else:
            with tenant._ledger.mutex:
                waiting, confirmed, began = tenant.waiting_store, tenant._confirmed_at, tenant._run_began
                key_missing = STATE_KEY_MISSING in (tenant.state, self.state)
            stale = now - (began if confirmed is None else confirmed) >= UNCONFIRMED_ALERT_SECONDS
        opened = self._signin_opened_at
        if waiting or stale or key_missing:
            if opened is None:
                self._signin_opened_at = now
                self._signin_why = "key_missing" if key_missing else "waiting_store" if waiting else \
                    f"no report confirmed for {UNCONFIRMED_ALERT_SECONDS:g} s"
                self._ledger.refused[("", "R", "signin_window_opened")] += 1
            return True
        if opened is None:
            return False
        # Closing is not the end of opening: a report confirmed after the window opened (not the run's start), and a
        # sign-in record that path R would admit again.
        if confirmed is None or confirmed <= opened or ordinary_refusal(self.stream, "", self._guard, self._ledger):
            return True
        self._signin_opened_at = None
        self._ledger.refused[("", "R", "signin_window_closed")] += 1
        return False
