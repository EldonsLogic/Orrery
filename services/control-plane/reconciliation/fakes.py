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
