"""Conformance suite every `AuditStore` must pass (SEC-030), the fake now and the real SEC-008 store later.

Standard library only, so it ships with the package. Use it from pytest by subclassing:

    class TestMyStore(AuditStoreConformance):
        def make_store(self):
            return MyStore(...), MyTamperer(...)

`make_store` returns a fresh, empty store and a `Tamperer` that edits the store's event storage directly,
the way an attacker or a bad migration with database access would. Its edits leave the head anchor alone, except
`set_anchor` and `drop_anchor`, which rewrite or delete it on purpose. The tamperer also injects write faults at the two points a real store can fail mid-append (`WRITE_FAULT_POINTS`).
"""
from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from typing import Callable, Protocol

from .ports import (
    GENESIS_HASH,
    AuditWriteError,
    AuditEvent,
    AuditInputError,
    AuditIntegrityError,
    AuditStore,
    AuditStoreError,
    canonical_payload,
    event_hash,
    verify_chain,
)


class Tamperer(Protocol):
    """Test-only: edits stored events below the port. It touches the separately kept head anchor only through
    `set_anchor` and `drop_anchor`."""

    def replace(self, tenant_id: str, index: int, event: AuditEvent) -> None: ...
    def remove(self, tenant_id: str, index: int) -> None: ...
    def swap(self, tenant_id: str, i: int, j: int) -> None: ...
    def move(self, from_tenant: str, index: int, to_tenant: str) -> None:
        """Remove the event from one tenant's storage and append it, unchanged, to another's."""
    def append_row(self, tenant_id: str, event: AuditEvent) -> None:
        """Add an event row after the last stored row, without moving the head anchor."""
    def drop_anchor(self, tenant_id: str) -> None:
        """Delete the tenant's head anchor, leaving its event rows in place."""
    def set_anchor(self, tenant_id: str, count: int, head_hash: str) -> None:
        """Rewrite the tenant's head anchor, as an attacker who also controls it would."""
    def fail_next_append(self, point: str) -> None:
        """Make the next append fail at `point` (one of `WRITE_FAULT_POINTS`), as a crash or I/O error would."""


# "before_row": nothing written yet. "after_row": the event row is written, the head anchor not yet.
WRITE_FAULT_POINTS = ("before_row", "after_row")

def _nested(levels: int) -> dict:
    """`levels` objects deep below the root: the root plus `levels - 1` more, the innermost holding {"v": 0}."""
    node: dict = {"v": 0}
    for _ in range(levels - 1):
        node = {"n": node}
    return node


# Known-answer vectors for seshna.audit.v1 (see `ports.py`). The off-box verifier must reproduce these bytes.
# Each: (tenant_id, seq, prev_hash, payload as given, canonical payload_json, event_hash).
KNOWN_ANSWERS = (
    ("t_acme", 0, GENESIS_HASH, {"b": 1, "a": "x"}, '{"a":"x","b":1}',
     "71bbb9cf56733b79a0b2e090d70d30620ab20d36a3a73eefa327374b9bcce1c0"),
    ("t_tenant_sa_01", 7, "ab" * 32, {"ملاحظة": "فاتورة ١٢", "amount": "1.5", "z": [True, None], "A": {"y": 2, "x": 1}},
     '{"A":{"x":1,"y":2},"amount":"1.5","z":[true,null],"ملاحظة":"فاتورة ١٢"}',
     "3af13132359b74bced9323a54286b102c002c01f5797f13dcf21ae376d4ae421"),
    ("t_vectors", 1, "0" * 63 + "1", {}, "{}", "f5c8430a3b456199c3eb80051289ea3f7b7ff49066cf70ca7167c7b2f2e9070b"),
    # ADR-0092 2.6: the five vectors for the cases 2.4 and 2.5 name (written with escapes, no raw special characters).
    ("t_vectors", 0, GENESIS_HASH, {"\U0001F600": "astral", "\uffff": "bmp", "a": 1},
     '{"a":1,"\uffff":"bmp","\U0001F600":"astral"}',
     "2f1080baa76101dfa11c5d276c7babcd506c8d1d3b4a601eef55bb8d0dd1260c"),
    ("t_vectors", 1, "cd" * 32, {"big": 2**53 + 1, "neg": -(2**63)}, '{"big":9007199254740993,"neg":-9223372036854775808}',
     "02adc27ab673600003ce801626fe91251d86c1ecff72c63be118f725a064bfd9"),
    ("t_vectors", 2, "ef" * 32, {"k": "\b\t\n\f\r\x00\x1f\x7f/\u2028\"\\"},
     '{"k":"\\b\\t\\n\\f\\r\\u0000\\u001f\x7f/\u2028\\"\\\\"}',
     "94c73f591b11c4fcf028287f0b3933862ee3f9842329de0690d1f2a189e62966"),
    ("t_vectors", 10, "01" * 32, {"k": "\uff5e", "\U00010000": 1, "\uff5e": 2},
     '{"k":"\uff5e","\uff5e":2,"\U00010000":1}',
     "468ebe03ff21c8315d146aeb1a87d2be6481941bdaf282194aad99976da25ad3"),
    ("t_vectors", 11, "02" * 32, _nested(32), "{" + '"n":{' * 31 + '"v":0' + "}" * 32,
     "84213baded80c2a36fbeaca0489aa32c079a43bced550b7f19043cd2d8971fb3"),
)


# A chain appended through the store and pinned (SEC-030 review item 13): a tenant id with interior `_`, Arabic payloads,
# seq 0 to 2. Hashes computed by a separate hashlib + json script from the documented format, not by this package.
KNOWN_CHAIN_TENANT = "t_sa_chain_01"
KNOWN_CHAIN = (
    ({"حدث": "إنشاء فاتورة", "رقم": "١٢٣"},
     '{"حدث":"إنشاء فاتورة","رقم":"١٢٣"}',
     "ec1225d8d925f41f93f70d93722a19b53c3920567bd98bb506bf25c269fba724"),
    ({"حدث": "اعتماد", "المبلغ": "250.75", "ملاحظات": ["نعم", None]},
     '{"المبلغ":"250.75","حدث":"اعتماد","ملاحظات":["نعم",null]}',
     "711ca161adb1e330958d29069875cc3619258bbea6b5079b7b14010403c8dfb7"),
    ({"حدث": "إرسال", "إلى": {"اسم": "شركة", "بلد": "SA"}},
     '{"إلى":{"اسم":"شركة","بلد":"SA"},"حدث":"إرسال"}',
     "10d9bd9937958c9376d7cc886b535be899f3292f4a62b2756e5ab7297d9e5283"),
)

# Stored body nested far past any recursion limit (SEC-030 review item 7).
DEEP_BODY = "[" * 100_000 + "]" * 100_000
# One level past the accepted 32: a mapping body in canonical form, so only the depth check can refuse it
# (DEEP_BODY above is an array, which the body check also refuses for not being a mapping).
TOO_DEEP_OBJECT = "{" + '"n":{' * 32 + '"v":0' + "}" * 33


class _FloatSub(float):
    """A float subclass: refused like a float."""


class HostileMapping(Mapping):
    """A mapping whose item access raises: it must be refused as `AuditInputError`, never leak `KeyError`."""

    def __getitem__(self, key: str) -> object:
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(("x",))

    def __len__(self) -> int:
        return 1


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

    def _filled(self, tenant: str = "t_acme", n: int = 4) -> tuple[AuditStore, Tamperer]:
        store, tamper = self.make_store()
        for i in range(n):
            store.append(tenant, {"action": "test.event", "n": i})
        return store, tamper

    # --- append and read -------------------------------------------------------------------------------

    def test_empty_tenant_reads_empty_and_verifies(self):
        store, _ = self.make_store()
        assert store.read("t_acme") == ()
        assert store.verify("t_acme") == 0

    def test_append_returns_chained_event(self):
        store, _ = self.make_store()
        first = store.append("t_acme", {"action": "a"})
        second = store.append("t_acme", {"action": "b"})
        assert (first.seq, second.seq) == (0, 1)
        assert first.tenant_id == "t_acme"
        assert first.prev_hash == GENESIS_HASH
        assert second.prev_hash == first.event_hash
        assert first.event_hash == event_hash("t_acme", 0, GENESIS_HASH, first.payload_json)
        assert len(first.event_hash) == 64

    def test_read_back_in_append_order_with_payloads(self):
        store, _ = self._filled(n=5)
        events = store.read("t_acme")
        assert [e.seq for e in events] == [0, 1, 2, 3, 4]
        assert [e.payload()["n"] for e in events] == [0, 1, 2, 3, 4]
        assert store.verify("t_acme") == 5

    def test_payload_is_copied_not_shared(self):
        store, _ = self.make_store()
        payload = {"action": "a", "items": [1, 2]}
        store.append("t_acme", payload)
        payload["items"].append(3)
        got = store.read("t_acme")[0].payload()
        got["items"].append(99)
        assert store.read("t_acme")[0].payload() == {"action": "a", "items": [1, 2]}
        assert store.verify("t_acme") == 1

    def test_events_are_immutable(self):
        store, _ = self.make_store()
        event = store.append("t_acme", {"action": "a"})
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
        store.append("t_acme", {"who": "a0"})
        store.append("t_beta", {"who": "b0"})
        store.append("t_acme", {"who": "a1"})
        assert [e.payload()["who"] for e in store.read("t_acme")] == ["a0", "a1"]
        assert [e.payload()["who"] for e in store.read("t_beta")] == ["b0"]
        assert all(e.tenant_id == "t_acme" for e in store.read("t_acme"))
        assert store.read("t_beta")[0].seq == 0
        assert store.read("t_beta")[0].prev_hash == GENESIS_HASH
        assert store.verify("t_acme") == 2 and store.verify("t_beta") == 1

    def test_same_payload_in_two_tenants_hashes_differently(self):
        store, _ = self.make_store()
        a = store.append("t_acme", {"x": 1})
        b = store.append("t_beta", {"x": 1})
        assert a.event_hash != b.event_hash

    def test_event_moved_to_another_tenant_fails_both(self):
        store, tamper = self._filled("t_acme", 3)
        store.append("t_beta", {"x": 1})
        tamper.move("t_acme", 2, "t_beta")
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))
        _raises(AuditIntegrityError, lambda: store.verify("t_beta"))

    def test_bad_tenant_ids_refused(self):
        store, _ = self.make_store()
        for bad in ("", " ", "t a", "a/b", "../x", "t\u202ea", "x" * 129, None, 7, b"t_acme",
                    # ADR-0099 1.1 to 1.3: upper case, no `t_`, trailing `_`, `.` `:` `-`, too short or too long,
                    # surrounding space and the reserved platform name are refused, never normalised
                    "T_ACME", "t_Acme", "acme", "t_acme_", "t-acme", "t_ac.me", "t_ac:me", "t_ac-me", "t_ab",
                    "t_" + "a" * 62, " t_acme", "t_acme ", "platform", "t__acme", "t_acme\n"):
            _raises(AuditInputError, lambda bad=bad: store.append(bad, {"x": 1}))
            _raises(AuditInputError, lambda bad=bad: store.read(bad))
            _raises(AuditInputError, lambda bad=bad: store.verify(bad))
        assert store.read("t_acme") == ()

    # --- input refused, nothing written ----------------------------------------------------------------

    def test_bad_payloads_refused_and_nothing_written(self):
        store, _ = self.make_store()
        bad_payloads = (
            None, [], "text", 3,
            {"x": float("nan")}, {"x": float("inf")}, {"x": -float("inf")},
            {"x": 1.5}, {"x": 0.0}, {"x": [1.0]}, {"x": {"y": 2.5}}, {"x": _FloatSub(1.5)},
            {1: "non-string key"}, {"x": object()}, {"x": {1, 2}}, {"x": b"bytes"},
            {"x": "y" * 70_000},
            {"x": "\ud800"}, {"\udfff": 1}, {"x": 10 ** 5000}, {"x": -(10 ** 5000)},
            HostileMapping(),
        )
        for bad in bad_payloads:
            _raises(AuditInputError, lambda bad=bad: store.append("t_acme", bad))
        assert store.read("t_acme") == ()
        assert store.append("t_acme", {"ok": True}).seq == 0

    def test_float_refusal_names_the_fix(self):
        store, _ = self.make_store()
        err = _raises(AuditInputError, lambda: store.append("t_acme", {"amount": 1.5}))
        assert "decimal strings or integer minor units" in str(err)
        assert store.append("t_acme", {"amount": "1.5", "minor": 150}).seq == 0

    def test_stored_body_with_a_float_fails_as_integrity_error(self):
        # A row whose canonical-looking text holds a float is refused even with a recomputed hash (ADR-0092 2.2, 2.3).
        store, tamper = self._filled()
        self._replace_last_body(store, tamper, '{"amount":1.5}')
        self._refused_everywhere(store)

    def test_errors_share_the_port_base(self):
        assert issubclass(AuditInputError, AuditStoreError)
        assert issubclass(AuditIntegrityError, AuditStoreError)

    # --- integrity: fail closed ------------------------------------------------------------------------

    def _tampered_payload(self, store: AuditStore, tamper: Tamperer, recompute: bool) -> None:
        old = store.read("t_acme")[1]
        body = '{"action":"test.event","n":999}'
        new_hash = event_hash(old.tenant_id, old.seq, old.prev_hash, body) if recompute else old.event_hash
        tamper.replace("t_acme", 1, AuditEvent(old.tenant_id, old.seq, old.prev_hash, body, new_hash))

    def test_tampered_payload_fails_verification(self):
        store, tamper = self._filled()
        self._tampered_payload(store, tamper, recompute=False)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_tampered_payload_with_recomputed_hash_breaks_the_next_link(self):
        store, tamper = self._filled()
        self._tampered_payload(store, tamper, recompute=True)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_removed_middle_event_fails(self):
        store, tamper = self._filled()
        tamper.remove("t_acme", 1)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_removed_first_event_fails(self):
        store, tamper = self._filled()
        tamper.remove("t_acme", 0)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_removed_last_event_fails_against_head_anchor(self):
        store, tamper = self._filled()
        tamper.remove("t_acme", 3)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_reordered_events_fail(self):
        store, tamper = self._filled()
        tamper.swap("t_acme", 1, 2)
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_broken_chain_refuses_read_and_append(self):
        store, tamper = self._filled()
        tamper.remove("t_acme", 1)
        _raises(AuditIntegrityError, lambda: store.read("t_acme"))
        _raises(AuditIntegrityError, lambda: store.append("t_acme", {"after": "tamper"}))

    def test_broken_tenant_does_not_affect_another(self):
        store, tamper = self._filled("t_acme")
        store.append("t_beta", {"x": 1})
        tamper.remove("t_acme", 1)
        assert store.verify("t_beta") == 1
        assert store.append("t_beta", {"x": 2}).seq == 1

    def test_removed_last_event_refuses_read_and_append_and_stays_broken(self):
        store, tamper = self._filled()
        tamper.remove("t_acme", 3)
        _raises(AuditIntegrityError, lambda: store.read("t_acme"))
        _raises(AuditIntegrityError, lambda: store.append("t_acme", {"after": "truncate"}))
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))

    def test_rewritten_last_event_with_valid_link_and_hash_fails_against_head_hash(self):
        store, tamper = self._filled()
        old = store.read("t_acme")[-1]
        body = '{"action":"test.event","n":999}'
        tamper.replace("t_acme", old.seq, AuditEvent(old.tenant_id, old.seq, old.prev_hash, body,
                                                  event_hash(old.tenant_id, old.seq, old.prev_hash, body)))
        _raises(AuditIntegrityError, lambda: store.verify("t_acme"))
        _raises(AuditIntegrityError, lambda: store.read("t_acme"))
        _raises(AuditIntegrityError, lambda: store.append("t_acme", {"after": "rewrite"}))

    def _refused_everywhere(self, store: AuditStore, tenant: str = "t_acme") -> None:
        _raises(AuditIntegrityError, lambda: store.verify(tenant))
        _raises(AuditIntegrityError, lambda: store.read(tenant))
        _raises(AuditIntegrityError, lambda: store.append(tenant, {"after": "tamper"}))

    def _replace_last_body(self, store: AuditStore, tamper: Tamperer, body: str) -> None:
        # Recompute the row hash AND move the anchor to it, so only the body check can refuse the row.
        old = store.read("t_acme")[-1]
        new_hash = event_hash(old.tenant_id, old.seq, old.prev_hash, body)
        tamper.replace("t_acme", old.seq, AuditEvent(old.tenant_id, old.seq, old.prev_hash, body, new_hash))
        tamper.set_anchor("t_acme", old.seq + 1, new_hash)

    def test_valid_extra_row_past_the_anchor_fails(self):
        store, tamper = self._filled()
        last = store.read("t_acme")[-1]
        body = '{"n":4}'
        tamper.append_row("t_acme", AuditEvent("t_acme", last.seq + 1, last.event_hash, body,
                                            event_hash("t_acme", last.seq + 1, last.event_hash, body)))
        self._refused_everywhere(store)

    def test_a_malformed_anchor_fails_closed(self):
        # The anchor is written below the port; a wrong type must be refused, not equal an int by Python's rules.
        for bad_count in (1.0, True, "1", None):
            store, tamper = self._filled(n=1)
            tamper.set_anchor("t_acme", bad_count, store.read("t_acme")[-1].event_hash)
            self._refused_everywhere(store)
        store, tamper = self._filled(n=1)
        tamper.set_anchor("t_acme", 1, "not-a-hash")
        self._refused_everywhere(store)

    def test_anchor_deleted_with_rows_present_fails(self):
        store, tamper = self._filled()
        tamper.drop_anchor("t_acme")
        self._refused_everywhere(store)

    def test_non_canonical_body_with_recomputed_hash_fails(self):
        store, tamper = self._filled()
        self._replace_last_body(store, tamper, '{"a": 1}')
        self._refused_everywhere(store)

    def test_deeply_nested_stored_body_fails_as_integrity_error(self):
        for body in (DEEP_BODY, TOO_DEEP_OBJECT):
            store, tamper = self._filled()
            self._replace_last_body(store, tamper, body)
            self._refused_everywhere(store)

    def test_verify_chain_checks_body_form_itself(self):
        # The anchor matches, so only the body checks can catch these: non-canonical text and deep nesting.
        for body in ('{"a": 1}', '{"b":1,"a":2}', DEEP_BODY, TOO_DEEP_OBJECT):
            ev = AuditEvent("t_acme", 0, GENESIS_HASH, body, event_hash("t_acme", 0, GENESIS_HASH, body))
            _raises(AuditIntegrityError, lambda ev=ev: verify_chain("t_acme", [ev], (1, ev.event_hash)))

    # --- write failures: refuse and leave nothing behind ------------------------------------------------

    def test_write_fault_refuses_and_leaves_no_trace(self):
        for point in WRITE_FAULT_POINTS:
            store, tamper = self._filled(n=2)
            before = store.read("t_acme")
            tamper.fail_next_append(point)
            _raises(AuditWriteError, lambda: store.append("t_acme", {"n": "lost"}))
            assert store.read("t_acme") == before, point
            assert store.verify("t_acme") == 2, point
            nxt = store.append("t_acme", {"n": "next"})
            assert (nxt.seq, nxt.prev_hash) == (2, before[-1].event_hash), point
            assert store.verify("t_acme") == 3, point

    # --- tenant ids are exact ---------------------------------------------------------------------------

    def test_tenant_ids_differing_by_case_or_suffix_are_separate(self):
        store, _ = self.make_store()
        store.append("t_acme", {"who": "lower"})
        for other in ("t_acme1", "t_acm", "t_acme_1", "t_acm_e"):
            assert store.read(other) == (), other
            assert store.verify(other) == 0, other
        for refused in ("T_ACME", "t_Acme", "t_acme_", "t-acme"):
            _raises(AuditInputError, lambda refused=refused: store.read(refused))
        assert [e.payload()["who"] for e in store.read("t_acme")] == ["lower"]

    def test_tenant_id_length_and_interior_underscore_bounds(self):
        store, _ = self.make_store()
        for good in ("t_abc", "t_" + "a" * 61, "t_a__b", "t_0_9"):
            assert store.append(good, {"x": 1}).tenant_id == good, good
            assert store.verify(good) == 1, good

    # --- pinned hash format (seshna.audit.v1) -----------------------------------------------------------

    def test_known_answer_vectors(self):
        for tenant, seq, prev, payload, canonical, digest in KNOWN_ANSWERS:
            assert canonical_payload(payload) == canonical
            assert event_hash(tenant, seq, prev, canonical) == digest

    def test_store_emits_known_answer_hashes(self):
        store, _ = self.make_store()
        tenant, _, _, payload, canonical, digest = KNOWN_ANSWERS[0]
        event = store.append(tenant, payload)
        assert (event.payload_json, event.event_hash) == (canonical, digest)
        prev = GENESIS_HASH
        for seq, (payload, canonical, digest) in enumerate(KNOWN_CHAIN):
            event = store.append(KNOWN_CHAIN_TENANT, payload)
            assert (event.seq, event.prev_hash, event.payload_json, event.event_hash) == (seq, prev, canonical, digest)
            prev = digest
        stored = store.read(KNOWN_CHAIN_TENANT)
        assert [e.event_hash for e in stored] == [d for _, _, d in KNOWN_CHAIN]
        assert store.verify(KNOWN_CHAIN_TENANT) == 3

    # --- concurrency -----------------------------------------------------------------------------------

    def test_concurrent_appends_keep_one_contiguous_chain(self):
        store, _ = self.make_store()
        errors: list[BaseException] = []

        def worker(k: int) -> None:
            try:
                for i in range(25):
                    store.append("t_acme", {"k": k, "i": i})
            except BaseException as err:  # pragma: no cover - reported below
                errors.append(err)

        threads = [threading.Thread(target=worker, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        assert [e.seq for e in store.read("t_acme")] == list(range(200))
        assert store.verify("t_acme") == 200
