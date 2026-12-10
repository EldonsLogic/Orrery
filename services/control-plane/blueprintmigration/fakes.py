"""In-memory stores for tests. A real store makes `put_new` and `transition` one atomic conditional write each."""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import threading


def content_sha256(doc) -> str:
    """The content hash the service records (canonical JSON, sorted keys)."""
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class InMemoryGrantRecords:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict = {}
        self._spent_step_ups: set = set()
        self._denials: set = set()
        self.fail_all = False  # test hook: every call raises, as a store outage would

    def _check(self) -> None:
        if self.fail_all:
            raise RuntimeError("grant record store unavailable")

    def put_new(self, record, step_up_key: tuple) -> bool:
        """Store a new record and spend its step-up in one step; False if either was already there."""
        self._check()
        with self._lock:
            if record.audit_ref in self._records or step_up_key in self._spent_step_ups:
                return False
            self._records[record.audit_ref] = record
            self._spent_step_ups.add(step_up_key)
            return True

    def step_up_spent(self, step_up_key: tuple) -> bool:
        self._check()
        with self._lock:
            return step_up_key in self._spent_step_ups

    def get(self, audit_ref: str):
        self._check()
        with self._lock:
            return self._records.get(audit_ref)

    def transition(self, audit_ref: str, from_status: str, to_status: str) -> bool:
        """Compare-and-set of the status only; False unless the record is in `from_status`."""
        self._check()
        with self._lock:
            rec = self._records.get(audit_ref)
            if rec is None or rec.status != from_status:
                return False
            self._records[audit_ref] = dataclasses.replace(rec, status=to_status)
            return True

    def note_denial(self, key) -> bool:
        """True the first time `key` (subject, sign-in time, code) is seen: one denial event per sign-in and code."""
        with self._lock:
            if self.fail_all:
                raise RuntimeError("grant store unavailable")
            if key in self._denials:
                return False
            self._denials.add(key)
            return True

    def count(self) -> int:
        with self._lock:
            return len(self._records)


class InMemoryDocumentStore:
    def __init__(self) -> None:
        self._docs: dict = {}
        self._lock = threading.Lock()
        self.fail_next = False  # test hook: the next save raises and stores nothing
        self.fail_next_get = False  # test hook: the next get raises

    def save(self, tenant_id: str, blueprint_id: str, revision: int, document: dict, *,
             expected_sha256: str | None = None) -> bool:
        """Store `document`. With `expected_sha256`, store only if the stored revision still has that content hash
        (one atomic conditional write in a real store) and return False otherwise."""
        with self._lock:
            if self.fail_next:
                self.fail_next = False
                raise RuntimeError("document store unavailable")
            key = (tenant_id, blueprint_id, revision)
            if expected_sha256 is not None:
                current = self._docs.get(key)
                if current is None or content_sha256(current) != expected_sha256:
                    return False
            self._docs[key] = copy.deepcopy(document)
            return True

    def get(self, tenant_id: str, blueprint_id: str, revision: int):
        if self.fail_next_get:
            self.fail_next_get = False
            raise RuntimeError("document store unavailable")
        doc = self._docs.get((tenant_id, blueprint_id, revision))
        return copy.deepcopy(doc) if doc is not None else None
