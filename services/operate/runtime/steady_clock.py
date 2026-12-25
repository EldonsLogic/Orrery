"""The scheduler's clock in a real process (OPR-013, ADR-0173 Proposed).

The date comes from the machine's clock, which somebody or something can set. How much time passes comes from a second
source that nobody can set (`time.monotonic`). While a tick runs only the second one is read, so a wrong reading of the
machine's clock neither ends its runs nor holds back their drafts. Before each tick `agree` compares the two."""
from __future__ import annotations

import math
import time

AGREE_S = 2.0               # how far apart the two may be: small corrections of the machine's clock are normal
FOLLOW_AFTER = 3            # looks in a row in which a clock that was set tells one and the same new time
DRIFT_S = 60.0              # how far small corrections may move the machine's time altogether before somebody is told


class SteadyClock:
    def __init__(self, wall=time.time, steady=time.monotonic):
        self._wall, self.steady = wall, steady
        self._base = self._new = None       # (machine's time, second source) when they agreed; of a time not yet followed
        self._seen = 0                      # looks at that new time
        self._first = None                  # as `_base`, from the start, the last jump or the last `drifted`
        self.drifted = False                # at the last `agree`: DRIFT_S since `_first`. The time is followed all the
                                            # same, because nobody can tell here which of the two sources is wrong
        self.last_read = steady()           # by the second source: when somebody last asked for the time

    def __call__(self) -> float:
        """Epoch seconds, or nan (which the scheduler takes for unknown) before the first `agree`."""
        now = self.last_read = self.steady()
        return math.nan if self._base is None else self._base[0] + now - self._base[1]

    def agree(self) -> bool:
        """Between two ticks only. False: the machine's clock was set, or cannot be read, and nothing may run. A new time
        that stays the same for FOLLOW_AFTER looks is followed; what that means for slots and spend, the scheduler
        decides (ADR-0064 item 7)."""
        now, self.drifted = self.steady(), False
        try:
            wall = float(self._wall())
        except Exception:
            wall = math.nan
        if self._base is None and math.isfinite(wall) or self._near(self._base, wall, now):
            self._base, self._new, self._seen = (wall, now), None, 0
            self._first = self._first or self._base
            self.drifted = not self._near(self._first, wall, now, DRIFT_S)
            if self.drifted:
                self._first = self._base
            return True
        self._seen = self._seen + 1 if self._near(self._new, wall, now) else 1
        self._new = (wall, now)
        if self._seen < FOLLOW_AFTER or not math.isfinite(wall):
            return False
        self._base = self._first = wall, now
        self._new, self._seen = None, 0
        return True

    @staticmethod
    def _near(point, wall: float, now: float, by: float = AGREE_S) -> bool:
        return point is not None and abs(wall - (point[0] + now - point[1])) <= by            # nan compares False
