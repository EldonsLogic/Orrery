"""Conformance suite every `AuditStore` must pass (SEC-030), the fake now and the real SEC-008 store later.

Standard library only, so it ships with the package. Use it from pytest by subclassing:

    class TestMyStore(AuditStoreConformance):
        def make_store(self):
            return MyStore(...), MyTamperer(...)

`make_store` returns a fresh, empty store and a `Tamperer` that edits the store's event storage directly,
the way an attacker or a bad migration with database access would, without touching the head anchor.
"""
from __future__ import annotations

import threading
from typing import Callable, Protocol

from .ports import (
    GENESIS_HASH,
    AuditEvent,
    AuditInputError,
    AuditIntegrityError,
    AuditStore,
    AuditStoreError,
    event_hash,
)


class Tamperer(Protocol):
    """Test-only: edits stored events below the port, never the separately kept head anchor."""

    def replace(self, tenant_id: str, index: int, event: AuditEvent) -> None: ...
    def remove(self, tenant_id: str, index: int) -> None: ...
    def swap(self, tenant_id: str, i: int, j: int) -> None: ...
    def move(self, from_tenant: str, index: int, to_tenant: str) -> None:
        """Remove the event from one tenant's storage and append it, unchanged, to another's."""


def _raises(exc: type[BaseException], fn: Callable[[], object]) -> BaseException:
    try:
        fn()
    except exc as err:  # noqa: PERF203
        return err
    except BaseException as err:  # pragma: no cover - reported as a failure
        raise AssertionError(f"expected {exc.__name__}, got {type(err).__name__}: {err}") from err
    raise AssertionError(f"expected {exc.__name__}, nothing was raised")


class AuditStoreConformance:
    """Mixin of conformance tests. Not collected on its own (name does not start with Test)."""

    def make_store(self) -> tuple[AuditStore, Tamperer]:  # pragma: no cover - overridden
        raise NotImplementedError

    def _filled(self, tenant: str = "t-a", n: int = 4) -> tuple[AuditStore, Tamperer]:
        store, tamper = self.make_store()
        for i in range(n):
            store.append(tenant, {"action": "test.event", "n": i})
        return store, tamper

    # --- append and read -------------------------------------------------------------------------------

    def test_empty_tenant_reads_empty_and_verifies(self):
        store, _ = self.make_store()
        assert store.read("t-a") == ()
        assert store.verify("t-a") == 0

    def test_append_returns_chained_event(self):
        store, _ = self.make_store()
        first = store.append("t-a", {"action": "a"})
        second = store.append("t-a", {"action": "b"})
        assert (first.seq, second.seq) == (0, 1)
        assert first.tenant_id == "t-a"
        assert first.prev_hash == GENESIS_HASH
        assert second.prev_hash == first.event_hash
        assert first.event_hash == event_hash("t-a", 0, GENESIS_HASH, first.payload_json)
        assert len(first.event_hash) == 64

    def test_read_back_in_append_order_with_payloads(self):
        store, _ = self._filled(n=5)
        events = store.read("t-a")
        assert [e.seq for e in events] == [0, 1, 2, 3, 4]
        assert [e.payload()["n"] for e in events] == [0, 1, 2, 3, 4]
        assert store.verify("t-a") == 5

    def test_payload_is_copied_not_shared(self):
        store, _ = self.make_store()
        payload = {"action": "a", "items": [1, 2]}
        store.append("t-a", payload)
        payload["items"].append(3)
        got = store.read("t-a")[0].payload()
        got["items"].append(99)
        assert store.read("t-a")[0].payload() == {"action": "a", "items": [1, 2]}
        assert store.verify("t-a") == 1

    def test_events_are_immutable(self):
        store, _ = self.make_store()
        event = store.append("t-a", {"action": "a"})
        _raises(AttributeError, lambda: setattr(event, "payload_json", "{}"))
        _raises(AttributeError, lambda: setattr(event, "seq", 7))

    # --- append-only -----------------------------------------------------------------------------------

    def test_no_update_or_delete_operations(self):
        store, _ = self.make_store()
        for name in ("update", "delete", "remove", "replace", "truncate", "clear", "pop", "edit", "put",
                     "set", "overwrite", "rewrite", "purge", "__setitem__", "__delitem__"):
            assert not hasattr(store, name), f"append-only store exposes {name!r}"

    # --- tenant isolation ------------------------------------------------------------------------------

    def test_tenants_have_separate_chains(self):
        store, _ = self.make_store()
        store.append("t-a", {"who": "a0"})
        store.append("t-b", {"who": "b0"})
        store.append("t-a", {"who": "a1"})
        assert [e.payload()["who"] for e in store.read("t-a")] == ["a0", "a1"]
        assert [e.payload()["who"] for e in store.read("t-b")] == ["b0"]
        assert all(e.tenant_id == "t-a" for e in store.read("t-a"))
        assert store.read("t-b")[0].seq == 0
        assert store.read("t-b")[0].prev_hash == GENESIS_HASH
        assert store.verify("t-a") == 2 and store.verify("t-b") == 1

    def test_same_payload_in_two_tenants_hashes_differently(self):
        store, _ = self.make_store()
        a = store.append("t-a", {"x": 1})
        b = store.append("t-b", {"x": 1})
        assert a.event_hash != b.event_hash

    def test_event_moved_to_another_tenant_fails_both(self):
        store, tamper = self._filled("t-a", 3)
        store.append("t-b", {"x": 1})
        tamper.move("t-a", 2, "t-b")
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))
        _raises(AuditIntegrityError, lambda: store.verify("t-b"))

    def test_bad_tenant_ids_refused(self):
        store, _ = self.make_store()
        for bad in ("", " ", "t a", "a/b", "../x", "t‮a", "x" * 129, None, 7, b"t-a"):
            _raises(AuditInputError, lambda bad=bad: store.append(bad, {"x": 1}))
            _raises(AuditInputError, lambda bad=bad: store.read(bad))
            _raises(AuditInputError, lambda bad=bad: store.verify(bad))
        assert store.read("t-a") == ()

    # --- input refused, nothing written ----------------------------------------------------------------

    def test_bad_payloads_refused_and_nothing_written(self):
        store, _ = self.make_store()
        bad_payloads = (
            None, [], "text", 3,
            {"x": float("nan")}, {"x": float("inf")},
            {1: "non-string key"}, {"x": object()}, {"x": {1, 2}}, {"x": b"bytes"},
            {"x": "y" * 70_000},
        )
        for bad in bad_payloads:
            _raises(AuditInputError, lambda bad=bad: store.append("t-a", bad))
        assert store.read("t-a") == ()
        assert store.append("t-a", {"ok": True}).seq == 0

    def test_errors_share_the_port_base(self):
        assert issubclass(AuditInputError, AuditStoreError)
        assert issubclass(AuditIntegrityError, AuditStoreError)

    # --- integrity: fail closed ------------------------------------------------------------------------

    def _tampered_payload(self, store: AuditStore, tamper: Tamperer, recompute: bool) -> None:
        old = store.read("t-a")[1]
        body = '{"action":"test.event","n":999}'
        new_hash = event_hash(old.tenant_id, old.seq, old.prev_hash, body) if recompute else old.event_hash
        tamper.replace("t-a", 1, AuditEvent(old.tenant_id, old.seq, old.prev_hash, body, new_hash))

    def test_tampered_payload_fails_verification(self):
        store, tamper = self._filled()
        self._tampered_payload(store, tamper, recompute=False)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_tampered_payload_with_recomputed_hash_breaks_the_next_link(self):
        store, tamper = self._filled()
        self._tampered_payload(store, tamper, recompute=True)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_removed_middle_event_fails(self):
        store, tamper = self._filled()
        tamper.remove("t-a", 1)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_removed_first_event_fails(self):
        store, tamper = self._filled()
        tamper.remove("t-a", 0)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_removed_last_event_fails_against_head_anchor(self):
        store, tamper = self._filled()
        tamper.remove("t-a", 3)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_reordered_events_fail(self):
        store, tamper = self._filled()
        tamper.swap("t-a", 1, 2)
        _raises(AuditIntegrityError, lambda: store.verify("t-a"))

    def test_broken_chain_refuses_read_and_append(self):
        store, tamper = self._filled()
        tamper.remove("t-a", 1)
        _raises(AuditIntegrityError, lambda: store.read("t-a"))
        _raises(AuditIntegrityError, lambda: store.append("t-a", {"after": "tamper"}))

    def test_broken_tenant_does_not_affect_another(self):
        store, tamper = self._filled("t-a")
        store.append("t-b", {"x": 1})
        tamper.remove("t-a", 1)
        assert store.verify("t-b") == 1
        assert store.append("t-b", {"x": 2}).seq == 1

    # --- concurrency -----------------------------------------------------------------------------------

    def test_concurrent_appends_keep_one_contiguous_chain(self):
        store, _ = self.make_store()
        errors: list[BaseException] = []

        def worker(k: int) -> None:
            try:
                for i in range(25):
                    store.append("t-a", {"k": k, "i": i})
            except BaseException as err:  # pragma: no cover - reported below
                errors.append(err)

        threads = [threading.Thread(target=worker, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        assert [e.seq for e in store.read("t-a")] == list(range(200))
        assert store.verify("t-a") == 200
