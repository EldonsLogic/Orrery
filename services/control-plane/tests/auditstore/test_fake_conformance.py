"""SEC-030: the shared conformance suite run against the in-memory fake, plus fake-only checks."""
from __future__ import annotations

import pytest

from auditstore import AuditInputError, AuditStoreError, AuditWriteError, FakeAuditStore
from auditstore.conformance import AuditStoreConformance
from auditstore.fake import FakeTamperer


class TestFakeAuditStoreConformance(AuditStoreConformance):
    def make_store(self):
        store = FakeAuditStore()
        return store, FakeTamperer(store)


def test_injected_write_failure_refuses_and_leaves_no_trace():
    store = FakeAuditStore()
    store.append("t-a", {"n": 1})
    store.fail_next_write()
    with pytest.raises(AuditWriteError):
        store.append("t-a", {"n": 2})
    assert [e.seq for e in store.read("t-a")] == [0]
    assert store.verify("t-a") == 1
    assert store.append("t-a", {"n": 3}).seq == 1


def test_errors_share_one_base():
    assert issubclass(AuditWriteError, AuditStoreError)


def test_armed_fault_applies_to_exactly_one_append():
    # A refused append (bad input) still consumes the armed fault, so it never fires on a later call.
    store = FakeAuditStore()
    store.fail_next_write()
    with pytest.raises(AuditInputError):
        store.append("t-a", {"x": float("nan")})
    assert store.append("t-b", {"n": 1}).seq == 0
    assert store.verify("t-b") == 1
