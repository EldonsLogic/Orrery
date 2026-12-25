"""Where the reminder drafts wait for a person (OPR-016). In memory, for made-up companies: the approval inbox with its
decisions is OPR-007. A draft can be put in and looked at here; there is no way to approve, send or change one.

Company, person and agent come from the schedule, never from a draft. One invoice of a company gets one draft within
the cooldown, whichever agent or run wrote it: that is checked in the same step that stores it."""
from __future__ import annotations

import copy
import threading
from datetime import date


class DraftInbox:
    def __init__(self):
        self._items: list = []
        self._last: dict = {}                 # tenant -> {invoice: date of its latest draft}
        self._lock = threading.Lock()

    def last_drafted(self, tenant_id: str) -> dict:
        with self._lock:
            return dict(self._last.get(tenant_id, {}))

    def put(self, tenant_id: str, owner_id: str, schedule_id: str, run_id: str, drafts, day: date,
            cooldown_days: int) -> int:
        """Stores the drafts of one run and returns how many were new."""
        with self._lock:
            last, new = self._last.setdefault(tenant_id, {}), 0
            for d in drafts:
                before = last.get(d["invoice"])
                if before is not None and (day - before).days < cooldown_days:
                    continue
                last[d["invoice"]] = day
                self._items.append(copy.deepcopy(d) | {
                    "item_id": f"{run_id}:{d['invoice']}", "tenant_id": tenant_id, "owner_id": owner_id,
                    "schedule_id": schedule_id, "run_id": run_id, "state": "draft", "requires_approval": True,
                    "tainted": True})
                new += 1
            return new

    def items(self, sch) -> list:
        """The drafts that this schedule's runs left for its owner."""
        with self._lock:
            return copy.deepcopy([i for i in self._items if (i["tenant_id"], i["owner_id"], i["schedule_id"])
                                  == (sch.tenant_id, sch.owner_id, sch.id)])
