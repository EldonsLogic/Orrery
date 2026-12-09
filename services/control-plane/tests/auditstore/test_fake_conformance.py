"""SEC-030: the shared conformance suite run against the in-memory fake, plus fake-only checks."""
from __future__ import annotations

import pytest

from auditstore import ports
from auditstore import AuditInputError, AuditIntegrityError, AuditStoreError, AuditWriteError, FakeAuditStore
from auditstore.conformance import AuditStoreConformance
from auditstore.fake import FakeTamperer


class TestFakeAuditStoreConformance(AuditStoreConformance):
    def make_store(self):
        store = FakeAuditStore()
        return store, FakeTamperer(store)


def test_injected_write_failure_refuses_and_leaves_no_trace():
    store = FakeAuditStore()
    store.append("t_acme", {"n": 1})
    store.fail_next_write()
    with pytest.raises(AuditWriteError):
        store.append("t_acme", {"n": 2})
    assert [e.seq for e in store.read("t_acme")] == [0]
    assert store.verify("t_acme") == 1
    assert store.append("t_acme", {"n": 3}).seq == 1


def test_errors_share_one_base():
    assert issubclass(AuditWriteError, AuditStoreError)


def test_armed_fault_applies_to_exactly_one_append():
    # A refused append (bad input) still consumes the armed fault, so it never fires on a later call.
    store = FakeAuditStore()
    store.fail_next_write()
    with pytest.raises(AuditInputError):
        store.append("t_acme", {"x": float("nan")})
    assert store.append("t_beta", {"n": 1}).seq == 0
    assert store.verify("t_beta") == 1


def _boom(*_args, **_kwargs):
    raise RecursionError("forced")


def test_recursion_error_while_checking_a_stored_body_is_an_integrity_error(monkeypatch):
    # Newer Pythons parse 100,000-deep JSON without RecursionError, so the deep-body test no longer reaches the
    # `except RecursionError` in verify_chain there. Force the error so the guard is exercised on every version.
    store = FakeAuditStore()
    store.append("t_acme", {"n": 1})
    monkeypatch.setattr(ports.json, "loads", _boom)
    with pytest.raises(AuditIntegrityError):
        store.verify("t_acme")


def test_recursion_error_while_encoding_a_payload_is_an_input_error(monkeypatch):
    store = FakeAuditStore()
    monkeypatch.setattr(ports.json, "dumps", _boom)
    with pytest.raises(AuditInputError):
        store.append("t_acme", {"n": 1})
    monkeypatch.undo()
    assert store.read("t_acme") == ()
