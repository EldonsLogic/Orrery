"""In-memory journal and approval port for tests (PLT-038). The journal is a SHA-256 chain per tenant and
provider account with compare-and-append; the per-tenant HMAC, `seshna.audit.v1` encoding, external head anchor
and restore re-anchor (ADR-0092, SEC-040) are not built here."""
from __future__ import annotations

import hashlib
import json
import threading

from .reconcile import ReconcileError

GENESIS = "0" * 64


def _mac(prev: str, tenant_id: str, account: str, seq: int, entry: dict) -> str:
    body = json.dumps([prev, tenant_id, account, seq, entry], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


class FakeJournal:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.rows: dict[tuple[str, str], list[dict]] = {}

    def entries(self, tenant_id: str, account: str) -> list[dict]:
        self.verify(tenant_id, account)
        return [dict(r["entry"]) for r in self.rows.get((tenant_id, account), [])]

    def verify(self, tenant_id: str, account: str) -> int:
        prev = GENESIS
        for i, r in enumerate(self.rows.get((tenant_id, account), []), start=1):
            if r["seq"] != i or r["mac"] != _mac(prev, tenant_id, account, i, r["entry"]):
                raise ReconcileError("journal chain broken")
            prev = r["mac"]
        return len(self.rows.get((tenant_id, account), []))

    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int:
        with self._lock:
            rows = self.rows.setdefault((tenant_id, account), [])
            if len(rows) != expected_head:
                raise ReconcileError("journal head moved")  # another run appended: this one stops
            seq = expected_head + 1
            prev = rows[-1]["mac"] if rows else GENESIS
            rows.append({"seq": seq, "entry": dict(entry), "mac": _mac(prev, tenant_id, account, seq, entry)})
            return seq


class FakeApprovals:
    def __init__(self) -> None:
        self.proposals: dict[tuple[str, str], dict] = {}

    def propose(self, tenant_id: str, proposal_id: str, detail: dict) -> None:
        self.proposals.setdefault((tenant_id, proposal_id), dict(detail))


class FakeLease:
    """In-memory lease per (tenant, provider account) with an expiry against the caller's clock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: dict[tuple[str, str], tuple[str, int]] = {}
        self._n = 0

    def acquire(self, tenant_id: str, account: str, now: int, ttl: int) -> str | None:
        with self._lock:
            cur = self._held.get((tenant_id, account))
            if cur is not None and now < cur[1]:
                return None
            self._n += 1
            token = f"lease_{self._n}"
            self._held[(tenant_id, account)] = (token, now + ttl)
            return token

    def holds(self, tenant_id: str, account: str, token: str, now: int) -> bool:
        cur = self._held.get((tenant_id, account))
        return cur is not None and cur[0] == token and now < cur[1]

    def release(self, tenant_id: str, account: str, token: str) -> None:
        with self._lock:
            cur = self._held.get((tenant_id, account))
            if cur is not None and cur[0] == token:
                del self._held[(tenant_id, account)]


class FakeRunLedger:
    """In-memory per-job record of enrolment, last attempt, whether it is still open, and last success."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], dict] = {}

    def enrol(self, key: tuple[str, str, str], at: int) -> None:
        self.rows.setdefault(key, {"enrolled_at": at, "attempt": None, "open": False, "success": None})

    def keys(self) -> list[tuple[str, str, str]]:
        return list(self.rows)

    def enrolled_at(self, key: tuple[str, str, str]) -> int:
        return self.rows[key]["enrolled_at"]

    def record_attempt(self, key: tuple[str, str, str], at: int) -> None:
        self.rows[key].update(attempt=at, open=True)

    def close_attempt(self, key: tuple[str, str, str]) -> None:
        self.rows[key]["open"] = False

    def record_success(self, key: tuple[str, str, str], at: int) -> None:
        self.rows[key].update(success=at, open=False)

    def last_attempt(self, key: tuple[str, str, str]) -> int | None:
        return self.rows[key]["attempt"]

    def attempt_open(self, key: tuple[str, str, str]) -> bool:
        return self.rows[key]["open"]

    def last_success(self, key: tuple[str, str, str]) -> int | None:
        return self.rows[key]["success"]
