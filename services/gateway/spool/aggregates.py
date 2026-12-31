"""PLT-028 slice 2b-3: the 60 s aggregate loop (gateway-audit-spool.md 2.3, sections 3, 4.6 and 5.2 step 5).

Each refusal is counted once, in `Ledger.refused`. What an aggregate has recorded is added to `Ledger.written` as its
TX4 commits; the difference is what still has to be written, so nothing is written twice and a refused TX4 loses
nothing. Slice 6 (4.6): when the `preauth` aggregate is refused, or the file does not serve, its counts also go to the
platform stream as a state event (`preauth_counts`), outside every lock; they stay to be written, so each event holds
every count still unwritten (the events are cumulative: never add them up). With no platform stream, or one that
raises, `preauth_counts_unsent` pages. The flusher thread sends it, so the stream must return promptly.
"""
from __future__ import annotations

from collections import Counter
import time

from .constants import AGGREGATE_INTERVAL_SECONDS, AGGREGATE_SOURCES_MAX, PLATFORM_ONLY_PATHS
from .errors import SpoolError, SpoolNotServing, short_error

_monotonic = time.monotonic


class AggregateLoop:
    """Mixed into `SpoolFile`; called by the flusher thread."""

    def _write_due_aggregates(self) -> None:
        now = _monotonic()
        if now - self._aggregated_at >= AGGREGATE_INTERVAL_SECONDS:
            self._aggregated_at = now
            refused = self.write_aggregates()
            if refused:  # #1191 M1: a count the store refused stays in memory and pages, once a round (60 s)
                self._page("aggregates_failing", f"{self.stream}: {', '.join(sorted(refused))}")

    def write_aggregates(self) -> set[str]:
        """One TX4 per tenant with a count not yet written. S counts go only into the platform's (`tenant_id = ''`),
        with the sources that have the most; `preauth` writes one aggregate for everything (4.6). If TX4 is refused,
        the counts stay and that tenant's window keeps its start. A crash loses what is not written (9).

        #1114 N1 of fix round 1: once `close()` has begun, no TX4 starts until its drain asks for the last counts
        (`_last_counts`); the tenants not reached keep their window start, and the drain's call writes their counts.

        One call at a time: two would both write the same counts. Never call it with the writer lock held.

        Returns the short names of the refusals (`short_error`, never a tenant or the error's text), empty when every
        count was written. #1191 M1: the flusher pages them as `aggregates_failing`; `close()` pages what is left as
        `refusal_counts_lost` instead.
        """
        unsent: list[tuple[str, str, dict]] = []
        try:
            with self._aggregates_lock:
                return self._write_pending_aggregates(unsent)
        finally:
            for start, end, counts in unsent:
                self._counts_to_platform(start, end, counts)

    def _counts_to_platform(self, start: str, end: str, counts: dict) -> None:
        detail = {"instance_id": self.instance_id, "stream": self.stream, "window_start": start, "window_end": end,
                  "counts": {path: dict(reasons) for path, reasons in counts.items()}, "ts": self._clock()}
        try:
            if self._platform_stream is None:
                raise SpoolError("no platform stream")
            self._platform_stream("preauth_counts", detail)
        except Exception as exc:  # noqa: BLE001 - the counts stay; the next round sends them again
            self._page("preauth_counts_unsent", f"{self.stream}: {type(exc).__name__}")

    def _write_pending_aggregates(self, unsent: list) -> set[str]:
        ledger, refused = self._ledger, set()
        with ledger.mutex:
            end = self._clock()
            pending, sources = ledger.refused - ledger.written, Counter(ledger.sources)
        owners: dict[str, Counter] = {}
        for key, count in pending.items():
            tenant_id = "" if self.stream == "preauth" or key[1] in PLATFORM_ONLY_PATHS else key[0]
            owners.setdefault(tenant_id, Counter())[key] = count
        for tenant_id, part in sorted(owners.items()):
            start = self._windows.get(tenant_id, self._window_start)
            if self._stopping and not self._last_counts:  # the window ends below: this one keeps its start
                self._windows[tenant_id] = start
                continue
            counts: dict[str, Counter] = {}
            for (_, path, reason), count in part.items():
                counts.setdefault(path, Counter())[reason] += count
            extra = _named_sources(sources, sum(counts["S"].values())) if "S" in counts else {}

            def settle(part: Counter = part, named: bool = bool(extra)) -> None:
                ledger.written.update(part)
                if named:
                    ledger.sources -= sources  # a Counter drops what reaches 0

            try:
                self._write_aggregate(tenant_id, start, end, counts, extra, settle)
                self._windows.pop(tenant_id, None)
            except SpoolError as exc:
                if self.stream == "preauth":  # 4.6: refused, or the file does not serve
                    unsent.append((start, end, counts))
                if isinstance(exc, SpoolNotServing):
                    raise
                refused.add(short_error(exc))  # 16 MiB guard, the band, the 8-row cap: the count stays (#1191 M1)
                self._windows[tenant_id] = start
        self._window_start = end
        return refused


def _named_sources(sources: Counter, total: int) -> dict:
    """Section 3: at most 16 pairs of tenant and source digest, the highest counts, and the total of all others."""
    top = sorted(sources.items(), key=lambda item: (-item[1], item[0]))[:AGGREGATE_SOURCES_MAX]
    return {"sources": [{"tenant_id": t, "source": s, "count": n} for (t, s), n in top],
            "sources_other": total - sum(n for _, n in top)}
