"""In-memory `CounterStore` for tests. It passes `counter_store_contract.py`, as a real one must (SEC-009, Q-562).

One lock makes `take` one step for every server that shares the object. `Serving` puts it in its own process, so
two real worker processes can race on it."""
import threading
import time
from multiprocessing.managers import BaseManager

from runtime.sharedlimit import StoreReply


class MemoryCounterStore:
    def __init__(self, clock=time.monotonic, age_s=0.0):
        self._clock, self._lock = clock, threading.Lock()
        self._last = clock()
        self._born = self._last - age_s
        self._keys: dict = {}  # key -> (window_s, {hit id: time})
        self.calls: list = []  # what the servers sent: (windows, hit, owed)

    def _live(self, key, window_s, now) -> dict:
        hits = {h: t for h, t in self._keys.get(key, (0, {}))[1].items() if t > now - window_s}
        self._keys[key] = (window_s, hits)
        return hits

    def between(self) -> None:
        """Runs after the check and before the record: a race test waits here."""

    def _expire(self) -> float:
        now = self._last = max(self._last, self._clock())
        for key, (window_s, _) in list(self._keys.items()):  # a real cache expires a whole key by itself
            if not self._live(key, window_s, now):
                del self._keys[key]
        return now

    def take(self, windows, hit, owed, timeout_s):
        with self._lock:
            self.calls.append((windows, hit, owed))
            now = self._expire()
            for o in owed:
                if o.age_s < o.window_s:
                    self._live(o.key, o.window_s, now).setdefault(o.hit, now - o.age_s)
            live = [self._live(w.key, w.window_s, now) for w in windows]
            free = all(len(hits) < w.limit for w, hits in zip(windows, live))
            self.between()
            if free:
                for hits in live:
                    hits.setdefault(hit, now)
            counts = []
            for w, hits in zip(windows, live):
                times = sorted(hits.values())
                full = not free and len(times) >= w.limit
                counts.append((len(times), times[len(times) - w.limit] + w.window_s - now if full else 0.0))
            return StoreReply(free, now - self._born, tuple(counts))

    def holds(self, key) -> bool:
        with self._lock:
            self._expire()
            return key in self._keys

    def lose(self) -> None:
        with self._lock:
            self._keys.clear()
            self._born = self._expire()

    def total(self) -> list:
        """Hits per key, largest first."""
        with self._lock:
            return sorted((len(hits) for _, hits in self._keys.values()), reverse=True)


class Serving(BaseManager):
    """`with Serving() as s: store = s.Store()` runs the store in a process of its own."""


Serving.register("Store", MemoryCounterStore)
