"""Storage port and in-memory reference store. Every call carries tenant and user; an entry of another tenant or
user is indistinguishable from a missing one. The store also re-checks the owner on every read (defence in depth)."""
from __future__ import annotations

import threading
from typing import Protocol

from .models import MemoryEntry, Scope


class MemoryStore(Protocol):
    def put(self, entry: MemoryEntry) -> None: ...
    def get(self, scope: Scope, entry_id: str): ...
    def list(self, scope: Scope) -> list: ...
    def list_tenant(self, tenant_id: str) -> list: ...
    def count_rows(self, tenant_id: str) -> int: ...
    def count_tenant(self, tenant_id: str, now: float, status: str) -> int: ...
    def expired_ids(self, tenant_id: str, now: float) -> set: ...
    def delete_expired(self, tenant_id: str, cutoff: float, only_ids) -> int: ...
    def replace(self, entry: MemoryEntry) -> None: ...
    def delete(self, scope: Scope, entry_id: str) -> bool: ...
    def delete_scope(self, scope: Scope) -> int: ...
    def delete_tenant(self, tenant_id: str) -> int: ...


class InMemoryStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._rows: dict = {}   # (tenant, user) -> {entry_id: MemoryEntry}

    def put(self, entry):
        with self._lock:
            self._rows.setdefault((entry.tenant_id, entry.user_id), {})[entry.entry_id] = entry

    replace = put

    def get(self, scope, entry_id):
        with self._lock:
            e = self._rows.get((scope.tenant_id, scope.user_id), {}).get(entry_id)
        return e if e and (e.tenant_id, e.user_id) == (scope.tenant_id, scope.user_id) else None

    def list(self, scope):
        with self._lock:
            rows = list(self._rows.get((scope.tenant_id, scope.user_id), {}).values())
        return [e for e in rows if (e.tenant_id, e.user_id) == (scope.tenant_id, scope.user_id)]

    def list_tenant(self, tenant_id):
        with self._lock:
            return [e for (t, _), v in self._rows.items() if t == tenant_id for e in v.values() if e.tenant_id == t]

    def count_rows(self, tenant_id):
        """All rows of one tenant, expired ones included (the base for the purge cap)."""
        with self._lock:
            return sum(len(v) for (t, _), v in self._rows.items() if t == tenant_id)

    def count_tenant(self, tenant_id, now, status):
        """Live (unexpired) rows of one status only: expired data and the other status never count."""
        with self._lock:
            return sum(1 for (t, _), v in self._rows.items() if t == tenant_id
                       for e in v.values() if e.expires_at > now and e.status == status)

    def expired_ids(self, tenant_id, now):
        with self._lock:
            return {k for (t, _), v in self._rows.items() if t == tenant_id
                    for k, e in v.items() if e.expires_at <= now}

    def delete_expired(self, tenant_id, cutoff, only_ids):
        """Hard-delete rows of one tenant that are expired at `cutoff` (the earlier of the service and store clock
        readings, so the store's own clock must call the row expired too) and named in `only_ids`. Returns the count."""
        n = 0
        with self._lock:
            for (t, _), v in self._rows.items():
                if t == tenant_id:
                    for k in [k for k, e in v.items() if e.expires_at <= cutoff and k in only_ids]:
                        del v[k]
                        n += 1
        return n

    def delete(self, scope, entry_id):
        with self._lock:
            return self._rows.get((scope.tenant_id, scope.user_id), {}).pop(entry_id, None) is not None

    def delete_scope(self, scope):
        with self._lock:
            return len(self._rows.pop((scope.tenant_id, scope.user_id), {}))

    def delete_tenant(self, tenant_id):
        with self._lock:
            keys = [k for k in self._rows if k[0] == tenant_id]
            return sum(len(self._rows.pop(k)) for k in keys)
