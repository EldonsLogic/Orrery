"""PLT-028 slice 6: the sign-in window of the `preauth` file (gateway-audit-spool.md 2.3, sections 3, 4.6 and 6.5).

A sign-in request is known only by its `SigninMark`, a static marker that route registration sets in code; never by
path, verb or request content. Which code registers it (the spool, the listener row or the route table) is open
(T82, T98); the spool checks the mark it is given, that the record names the same route, and that its
`param_count` is given and at most the mark's `max_params` (#1133 L1).

The window (Q-1025: the partner's answer of 2026-12-28, spec 4.6; Eldon said "Yes, let them in" the same day to signing
in during an outage, not shown the point of either file, #1133 Medium 1) opens for a cause of either file, the `tenant`
file passed to `start` or this `preauth` file: `key_missing`, a `store_mismatch`, `waiting_store`, or no report
confirmed for 30 s (counted from the run's start while there is none). A run is born with it open, quietly: after a
restart it stays open until each file has a report confirmed after that and both backlogs are within R. It closes only
when no cause holds, each file has a report confirmed after it opened, and path R would admit a record in both files
again (5.1). Inside it a sign-in that path R would refuse is served and counted once as `preauth_unrecorded`; outside
it, or with the `preauth` file failed, stopped or closing, it gets 429 like any other unverified request. Without a
`tenant_file` there is no window and a sign-in record is refused (README condition 8: the spool could see neither that
file's store nor whether the instance is ready). It never touches the limit on sign-in attempts per account and per
address (ADR-0047 section 6): the sign-in route applies that on its own, whatever this answers. Our readings,
provisional (P), not the spec owner's: `stopping` refuses; a `tenant` file that is not `ready` refuses the sign-in (the
instance refuses everything, README condition 7); a file that is not `serving` adds no cause but `key_missing` (a failed
`preauth` file refuses sign-in anyway); the `tenant` file's backlog counts for closing as the `preauth` file's does;
only an opening with a cause is counted and paged, so a healthy restart neither counts nor pages; the window's openings
and closings are counts in `refusal_counts()` and the aggregate (`signin_window_opened`, `signin_window_closed`) though
they refuse nothing (Q-634 owns the aggregate's fields).
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Mapping

from .admission import ordinary_refusal
from .constants import STATE_KEY_MISSING, STATE_SERVING, UNCONFIRMED_ALERT_SECONDS
from .errors import RecordRefused, SpoolNotServing
from .store import MISMATCH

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
        self._signin_opened_at: float | None = self._run_began  # born open (Q-1025): None is closed
        self._signin_why = ""  # the causes it was counted for; "" while only the restart holds it open
        self._signin_told = False  # the state the last page told; the flusher thread only

    @property
    def signin_window_open(self) -> bool:
        """4.6, as a metric; also moves the window (only a `preauth` file started with `tenant_file` has one)."""
        with self._ledger.mutex:
            return self._signin_now()

    def record_signin(self, audit_id: str, tenant_id: str, fields: Mapping[str, Any], outcome: Mapping[str, Any],
                      mark: SigninMark) -> bool:
        """Path R for a request on a route with the `signin` marker (4.6). True: serve it (buffered, or counted as
        `preauth_unrecorded` inside the window). A record over 4,096 bytes gets the answer a normal sign-in gets at
        that moment, and pages; served, it is counted (Q-914 (b), #1178 A). False: answer 429 `rate_limited`. Raises
        as `buffer_record` does, and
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
        elif tenant is None:  # README condition 8: without it the window and the readiness check cannot be read
            error = RecordRefused("a sign-in record needs the preauth file started with its tenant_file")
        elif not tenant.ready:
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
        as the guard's does (README conditions 8 and 10): `signin_window_open` with the file and cause it opened for,
        `signin_window_closed` (#1133 L3, Medium 1). A window that opens and closes between two rounds, or one only a
        restart holds open, is in the counts only, or nowhere."""
        if self.stream != "preauth":
            return
        with self._ledger.mutex:
            now = self._signin_now() and self._signin_why != ""
            why = self._signin_why
        if tell and now != self._signin_told:
            self._signin_told = now
            closed = "each file has a report confirmed and its backlog within R"
            event = "signin_window_open" if now else "signin_window_closed"
            self._page(event, f"{self.stream}: {why if now else closed}")

    def _signin_files(self) -> list:
        """With the `preauth` buffer mutex held: per file, (its causes, its last confirmed report, its backlog refusal),
        the `tenant` file's read under its own mutex, taken inside (never the other way round)."""
        tenant, now = self._tenant_file, _monotonic()
        with tenant._ledger.mutex:
            seen = [tenant._signin_causes(now)]
        return seen + [self._signin_causes(now)]  # outside it: the `preauth` guard takes it for `held_rows`

    def _signin_causes(self, now: float) -> tuple[list[str], float | None, str | None]:
        """This file's part (its own buffer mutex held): the causes that hold, its confirmed report, its path R."""
        confirmed, causes = self._confirmed_at, []
        if self.state == STATE_KEY_MISSING:
            causes.append(STATE_KEY_MISSING)
        elif self.state == STATE_SERVING:  # (P) another state adds no cause; a failed `preauth` file refuses anyway
            if MISMATCH in self._ledger.stop_reasons:  # no report can be confirmed again in this run
                causes.append(MISMATCH)
            elif self.waiting_store:  # steps 5 and 7 not both done
                causes.append("waiting_store")
            since = self._run_began if confirmed is None else confirmed
            if now - since >= UNCONFIRMED_ALERT_SECONDS:
                causes.append(f"no report confirmed for {UNCONFIRMED_ALERT_SECONDS:g} s")
        causes = [f"{self.stream} file {cause}" for cause in causes]
        return causes, confirmed, ordinary_refusal(self.stream, "", self._guard, self._ledger)

    def _signin_now(self) -> bool:
        """With the `preauth` buffer mutex held: open or close the window as 4.6 and Q-1025 say, and return whether it
        is open. Each opening with a cause and its closing are counted (`signin_window_opened`, `signin_window_closed`),
        so the aggregate of that minute says it (P, Q-634)."""
        if self.stream != "preauth" or self._tenant_file is None:  # no window without the `tenant` file
            return False
        files, opened = self._signin_files(), self._signin_opened_at
        causes = [cause for held, _, _ in files for cause in held]
        if causes:
            if opened is None:
                self._signin_opened_at = _monotonic()
            if self._signin_why == "":
                self._signin_why = ", ".join(causes)
                self._ledger.refused[("", "R", "signin_window_opened")] += 1
            return True
        if opened is None:
            return False
        # Closing is not the end of the causes: each file has a report confirmed after the window opened (after a
        # restart, the first one of the run), and path R would admit a record in each file again (the old backlog).
        if any(confirmed is None or confirmed <= opened or refusal is not None for _, confirmed, refusal in files):
            return True
        self._signin_opened_at = None
        if self._signin_why != "":
            self._signin_why = ""
            self._ledger.refused[("", "R", "signin_window_closed")] += 1
        return False
