"""PLT-028 slice 1: gateway audit spool, standalone package (docs/specs/gateway-audit-spool.md revision 2.3).

Covers section 2 schema, pragmas read back, the SQLite version check, flock, TX0 fencing, the first key of a fresh
file, TX1 and TX2 (chain, open-row MAC, column binding, 4 KiB ceiling), recovery steps 1 to 4 and 6 (TX6) and the
4.7 comparison. GLB test ids in each docstring. Keys come from a fake derived from a fixed public seed; they are
not secrets. Chains and MACs are recomputed here from the section 1 formulas, not with the package's helpers.
"""
from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import os
from pathlib import Path
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway.spool import admission, security  # noqa: E402
from gateway.spool import (  # noqa: E402
    BodyTooLarge, EpochFenced, KeyUnavailable, LocalSnapshot, RecordRefused, SpoolFailedClosed, SpoolFile,
    SpoolLocked, SpoolNotServing, SpoolStartRefused, SqliteTooOld, StoreCheckpoint, compare_snapshot,
)

TS = "2026-12-17T00:00:00.000Z"
INSTANCE = "gw-test-1"
ZERO = bytes(32)


class FakeKeys:
    """Test fake for the secret store: key versions derived from a fixed public seed (not secrets)."""

    def __init__(self, current: str = "k1", unloadable: tuple[str, ...] = ()) -> None:
        self.current, self.unloadable = current, set(unloadable)

    def current_key_id(self) -> str:
        return self.current

    def load(self, key_id: str) -> bytes:
        if key_id in self.unloadable:
            raise KeyUnavailable(key_id)
        return hashlib.sha256(b"plt028-test-key-" + key_id.encode()).digest()


# --- independent section 1 formulas -------------------------------------------------------------------------
def _lp(x) -> bytes:
    data = x.encode("utf-8") if isinstance(x, str) else x
    return struct.pack(">I", len(data)) + data


def _derive(key_id: str) -> tuple[bytes, bytes]:
    k = FakeKeys().load(key_id)
    return (hmac.new(k, b"seshna.spool.chain.v1", hashlib.sha256).digest(),
            hmac.new(k, b"seshna.spool.rowmac.v1", hashlib.sha256).digest())


def _chain(key_id: str, prev: bytes, body: bytes) -> bytes:
    return hmac.new(_derive(key_id)[0], prev + body, hashlib.sha256).digest()


def _row_mac(row: dict) -> bytes:
    msg = (_lp("open") + _lp(INSTANCE) + _lp("tenant") + _lp(row["audit_id"]) + _lp(row["tenant_id"])
           + struct.pack(">Q", row["seq"]) + _lp(row["key_id"]) + struct.pack(">Q", row["reserved_units"])
           + row["chain"] + _lp(row["intent_body"]))
    return hmac.new(_derive(row["key_id"])[1], msg, hashlib.sha256).digest()


def _canon(d: dict) -> bytes:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


INTENT_FIELDS = {
    "identity": "verified", "memberRef": "m-17", "token_id": "tok-9", "realm": "tenant", "session_version": 3,
    "mfa_satisfied": True, "auth_time": TS, "route": "/api/v1/invoices", "method": "POST", "param_count": 0,
}


def roomy_volume():
    """The 5.3 guard reads an empty file on a roomy volume, so no suite depends on the space free on the real one."""
    return mock.patch.object(admission, "_measure", return_value=(0, 10**12))


def issue_on_use():
    """Q-925, option (a), in the suites written before it, which name their own ids: an id that a file has not seen in
    this run is put among its issued ids when it is first checked; the spool's own rules then use it up, so a second use
    in the same run is still refused, and a use after a restart still meets the file's own checks. The tests
    of issuance itself (`strict_ids = True`, test_plt_028_audit_spool_slice2b6c.py) run without it."""
    real = SpoolFile._check_issued

    def spend(self, audit_id: str) -> None:
        seen = self.__dict__.setdefault("_test_seen_ids", set())
        if audit_id not in seen:
            seen.add(audit_id)
            with self._ledger.mutex:
                self._ledger.issued.add(audit_id)
        real(self, audit_id)

    return mock.patch.object(SpoolFile, "_check_issued", spend)


def outside_writes(spools: list) -> type:
    """A connection whose statements other than reads count as the test's own outside writes (README 20 (a))."""

    class Outside(sqlite3.Connection):
        def execute(self, sql, *args):
            cursor = super().execute(sql, *args)
            if not sql.lstrip().upper().startswith("SELECT"):
                for s in spools:
                    s._seen = s._version = None
            return cursor

        def executemany(self, sql, *args):
            cursor = super().executemany(sql, *args)
            for s in spools:
                s._seen = s._version = None
            return cursor

    return Outside


class SpoolTestCase(unittest.TestCase):
    strict_ids = False  # True: only ids from `issue_audit_id` (Q-925 (a))

    def setUp(self) -> None:
        volume = roomy_volume()
        volume.start()
        self.addCleanup(volume.stop)
        if not self.strict_ids:
            ids = issue_on_use()
            ids.start()
            self.addCleanup(ids.stop)
        # Each reading of the bucket clock is a minute later, so no suite but the buckets' own meets a security bucket.
        clock = mock.patch.object(security, "_now_ns", itertools.count(0, 60 * 10**9).__next__)
        clock.start()
        self.addCleanup(clock.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.db = os.path.join(self.dir, "spool-tenant.db")
        self.spools: list[SpoolFile] = []

    def tearDown(self) -> None:
        for s in self.spools:
            s.close()
        self._tmp.cleanup()

    def start(self, keys: FakeKeys | None = None, **kw) -> SpoolFile:
        s = SpoolFile.start(self.dir, stream=kw.pop("stream", "tenant"), instance_id=kw.pop("instance_id", INSTANCE),
                            keys=keys or FakeKeys(), clock=lambda: TS, **kw)
        self.spools.append(s)
        return s

    def restart(self, s: SpoolFile, keys: FakeKeys | None = None) -> SpoolFile:
        s.close()
        return self.start(keys)

    def raw(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db, isolation_level=None, factory=outside_writes(self.spools))
        self.addCleanup(conn.close)
        return conn

    def outside_write_done(self) -> None:
        """README 20 (a): a test that writes the file through a second connection is, rightly, an outside change for
        the check of every write. The tests that do so check other guards, so each running writer records the files
        again, as after its own write."""
        for s in self.spools:
            s._seen = s._version = None

    def rows(self, sql: str, args=()) -> list[dict]:
        cur = self.raw().execute(sql, args)
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def usage(self) -> dict:
        return {(r["tenant_id"], r["audit_class"]): r["units"] for r in self.rows("SELECT * FROM usage")}

    def assert_failed_closed(self, s: SpoolFile, reason: str) -> None:
        self.assertEqual(s.state, "failed_closed", s.reason)
        self.assertTrue(s.reason.startswith(reason), s.reason)
        self.assertFalse(s.ready)
        self.assertTrue(os.path.exists(self.db + ".failed"))
        with self.assertRaises(SpoolNotServing):
            s.write_intent("after", "t1", INTENT_FIELDS)


class StartTests(SpoolTestCase):
    def test_sqlite_older_than_3_37_refused_before_any_file(self) -> None:
        with self.assertRaises(SqliteTooOld):
            self.start(sqlite_version=(3, 36, 9), environment="test")
        self.assertEqual(os.listdir(self.dir), [])

    def test_pragmas_read_back(self) -> None:
        """GLB-T79: every section 1 pragma is set and read back, synchronous=FULL and fullfsync included."""
        s = self.start()
        conn = s._conn
        expected = {"journal_mode": "wal", "synchronous": 2, "fullfsync": 1, "checkpoint_fullfsync": 1,
                    "foreign_keys": 1, "secure_delete": 1, "cell_size_check": 1, "trusted_schema": 0,
                    "busy_timeout": 5000, "journal_size_limit": 67108864, "wal_autocheckpoint": 1000}
        for name, value in expected.items():
            self.assertEqual(conn.execute(f"PRAGMA {name}").fetchone()[0], value, name)

    def test_pragma_read_back_mismatch_refuses_start(self) -> None:
        from gateway.spool import constants
        bad = constants.PRAGMAS[:1] + (("synchronous", "NORMAL", 2),) + constants.PRAGMAS[2:]
        with mock.patch("gateway.spool.spool.PRAGMAS", bad):
            with self.assertRaises(SpoolStartRefused):
                self.start()

    def test_fresh_file_first_key_and_schema(self) -> None:
        """GLB-T79 (F9): creation writes owner epoch 1 and checkpoint (head 0, zero chain, current key); then TX0."""
        s = self.start(FakeKeys(current="k7"))
        self.assertTrue(s.ready)
        owner = self.rows("SELECT * FROM owner")[0]
        self.assertEqual((owner["instance_id"], owner["stream"], owner["epoch"], owner["schema_version"]),
                         (INSTANCE, "tenant", 2, 2))  # schema 2: `used_keys` (Q-925, option (a))
        cp = self.rows("SELECT * FROM checkpoint")[0]
        self.assertEqual((cp["head_seq"], cp["head_chain"], cp["pruned_through"], cp["pruned_chain"],
                          cp["active_key_id"]), (0, ZERO, 0, ZERO, "k7"))
        self.assertEqual(self.rows("SELECT * FROM used_keys"), [{"key_id": "k7"}])
        tables = {r["name"] for r in self.rows("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"owner", "checkpoint", "records", "open_intents", "usage", "used_keys"})
        for sql in ("INSERT INTO records VALUES (1,'intent','a','t','k7','ordinary',zeroblob(32),'{}')",
                    "INSERT INTO records VALUES (1,'intent','a','t','k7','write_through',zeroblob(32),'{}')",
                    "INSERT INTO open_intents VALUES ('a',1,'','k7',zeroblob(32),x'7b7d',1,zeroblob(32))"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql):
                self.raw().execute(sql)  # CHECK or STRICT refuses

    def test_fresh_file_refused_when_first_key_does_not_load(self) -> None:
        with self.assertRaises(SpoolStartRefused):
            self.start(FakeKeys(current="k1", unloadable=("k1",)))
        self.assertFalse(os.path.exists(self.db))

    def test_tx0_increments_epoch_each_start(self) -> None:
        s = self.start()
        s = self.restart(s)
        self.assertEqual(s.epoch, 3)
        self.assertEqual(self.rows("SELECT epoch FROM owner")[0]["epoch"], 3)

    def test_second_spool_writer_refused(self) -> None:
        """GLB-T08 (4.4 step 1): a second writer on the same file is refused by flock."""
        self.start()
        with self.assertRaises(SpoolLocked):
            SpoolFile.start(self.dir, stream="tenant", instance_id=INSTANCE, keys=FakeKeys())

    def test_epoch_mismatch_stops_old_writer(self) -> None:
        """GLB-T08 (TX0): an epoch bumped under the writer stops it for good; the handler is never called."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.raw().execute("UPDATE owner SET epoch = epoch + 1")
        handler_called = False
        with self.assertRaises(EpochFenced):
            s.write_intent("a2", "t1", INTENT_FIELDS)
            handler_called = True
        self.assertFalse(handler_called)
        self.assertEqual(s.state, "fenced")
        with self.assertRaises(SpoolNotServing):
            s.write_outcome("a1", {"status": 200})
        self.assertEqual(len(self.rows("SELECT * FROM records")), 1)

    def test_test_hooks_refused_in_production(self) -> None:
        for env in ("production", "", "staging"):
            with self.assertRaises(SpoolStartRefused, msg=env):
                self.start(environment=env, test_hook=lambda p: None)
        self.start(environment="test", test_hook=lambda p: None)

    def test_corrupt_file_not_ready_and_preserved(self) -> None:
        """GLB-T64: a corrupt file is not ready and its bytes are left as they were."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        for name in os.listdir(self.dir):
            if name.endswith(("-wal", "-shm")):
                os.remove(os.path.join(self.dir, name))
        with open(self.db, "r+b") as f:
            f.write(b"not a sqlite file at all" * 4)
        before = Path(self.db).read_bytes()
        s = self.start()
        self.assertEqual(s.state, "corrupt")
        self.assertFalse(s.ready)
        self.assertEqual(Path(self.db).read_bytes(), before)
        s.close()
        self.assertEqual(Path(self.db).read_bytes(), before)

    def test_empty_existing_file_is_corrupt_not_reinitialised(self) -> None:
        Path(self.db).touch()
        s = self.start()
        self.assertEqual(s.state, "corrupt")
        self.assertEqual(os.path.getsize(self.db), 0)

    def test_other_instance_file_refused(self) -> None:
        self.start().close()
        self.assertEqual(self.start(instance_id="gw-other").state, "corrupt")

    def test_failed_marker_or_late_file_keeps_file_failed_closed(self) -> None:
        self.start().close()
        Path(self.db + ".failed").write_text("{}")
        self.assertEqual(self.start().state, "failed_closed")
        self.spools[-1].close()
        os.remove(self.db + ".failed")
        Path(self.dir, "spool-late.db").touch()  # 0644: not one TX10 made (slice 3; an empty file fails closed too)
        self.assert_failed_closed(self.start(), "late_file_not_ours")


class WriteTests(SpoolTestCase):
    def test_intent_and_outcome_chain_mac_binding_and_usage(self) -> None:
        """TX1 and TX2: chain, open-row MAC and column binding match section 1, recomputed independently."""
        s = self.start()
        self.assertEqual(s.write_intent("a1", "t1", INTENT_FIELDS), 1)
        (open_row,) = self.rows("SELECT * FROM open_intents")
        self.assertEqual(open_row["row_mac"], _row_mac(open_row))
        self.assertEqual(self.usage(), {("t1", "write_through"): 3, ("*", "write_through"): 3})
        self.assertEqual(s.write_outcome("a1", {"status": 201, "latency_ms": 12}), 2)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
        self.assertEqual(self.usage(), {("t1", "write_through"): 2, ("*", "write_through"): 2})
        prev = ZERO
        for row in self.rows("SELECT * FROM records ORDER BY seq"):
            self.assertEqual(row["chain"], _chain(row["key_id"], prev, row["body"]))
            body = json.loads(row["body"])
            self.assertEqual(_canon(body), row["body"])
            self.assertNotIn("chain", body)
            for col in ("seq", "phase", "audit_id", "tenant_id", "key_id", "audit_class"):
                self.assertEqual(body[col], row[col])
            prev = row["chain"]
        cp = self.rows("SELECT head_seq, head_chain FROM checkpoint")[0]
        self.assertEqual((cp["head_seq"], cp["head_chain"]), (2, prev))
        outcome = json.loads(self.rows("SELECT body FROM records WHERE seq = 2")[0]["body"])
        self.assertEqual((outcome["memberRef"], outcome["token_id"], outcome["status"], outcome["tenant_id"]),
                         ("m-17", "tok-9", 201, "t1"))
        self.assertNotIn("user_id", outcome)

    def test_record_over_ceiling_is_write_failure_not_truncated(self) -> None:
        """GLB-T50: 4,096 bytes are accepted; 4,097 fail, nothing is written, the file keeps serving.

        Every field TX1 accepts is copied into the outcome (review M6 allow list), so no intent reaches 4,096 bytes
        through TX1; the exact boundary is checked on the encoder, and TX1 one byte over its own limit is in
        `test_intent_whose_recovery_outcome_exceeds_ceiling_refused`.
        """
        s = self.start()
        probe = s._encode(dict(INTENT_FIELDS, route="", **s._spool_fields(1, "k1", "intent", "a1", "t1")))
        pad = "x" * (4096 - len(probe))
        with self.assertRaises(BodyTooLarge):
            s.write_intent("a1", "t1", dict(INTENT_FIELDS, route=pad + "x"))
        self.assertEqual((self.rows("SELECT * FROM records"), self.usage()), ([], {}))
        self.assertEqual(self.rows("SELECT head_seq FROM checkpoint")[0]["head_seq"], 0)
        self.assertTrue(s.ready)
        record = dict(INTENT_FIELDS, route=pad, **s._spool_fields(1, "k1", "intent", "a1", "t1"))
        self.assertEqual(len(s._encode(record)), 4096)
        with self.assertRaises(BodyTooLarge):
            s._encode(dict(record, route=pad + "x"))

    def test_caller_cannot_set_spool_fields_or_subject(self) -> None:
        s = self.start()
        for bad in ({"tenant_id": "t2"}, {"seq": 9}, {"user_id": "u"}, {"chain": "x"}, {"status": 200}):
            with self.assertRaises(RecordRefused, msg=bad):
                s.write_intent("a1", "t1", dict(INTENT_FIELDS, **bad))
        for tenant in ("", "*"):
            with self.assertRaises(RecordRefused):
                s.write_intent("a1", tenant, INTENT_FIELDS)

    def test_outcome_refuses_null_status_unknown_reason_and_identity_fields(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        for bad in ({"status": None}, {"status": 200, "reason": "unknown_after_restart"},
                    {"status": 200, "tenant_id": "t2"}, {"status": 200, "memberRef": "m-x"}):
            with self.assertRaises(RecordRefused, msg=bad):
                s.write_outcome("a1", bad)
        self.assertTrue(s.ready)
        self.assertEqual(len(self.rows("SELECT * FROM open_intents")), 1)

    def test_outcome_bad_mac_fails_closed(self) -> None:
        """GLB-T46 at TX2 (F4): a bad row_mac fails the file closed and writes the marker."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.raw().execute("UPDATE open_intents SET row_mac = zeroblob(32)")
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_mac:a1")
        self.assertEqual(self.restart(s).state, "failed_closed")

    def test_open_row_tenant_swap_detected_at_outcome(self) -> None:
        """GLB-T72: an open row whose tenant column differs from its intent body fails closed at TX2."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        self.raw().execute("UPDATE open_intents SET tenant_id = 't2'")
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_binding:a1:tenant_id")

    def test_absent_open_row_fails_closed(self) -> None:
        s = self.start()
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("nope", {"status": 200})
        self.assert_failed_closed(s, "open_row_absent:nope")

    def test_commit_io_error_fails_closed(self) -> None:
        """GLB-T76 (F7): an I/O error raised by COMMIT itself fails the file closed and writes the `.failed` marker
        (`assert_failed_closed`); TX1 raises, so it never reaches its handler."""
        s = self.start()
        real = s._conn

        class Proxy:
            def __getattr__(self, name):
                return getattr(real, name)

            def execute(self, sql, *args):
                if sql == "COMMIT":
                    exc = sqlite3.OperationalError("disk I/O error")
                    exc.sqlite_errorname = "SQLITE_IOERR_FSYNC"
                    raise exc
                return real.execute(sql, *args)

        s._conn = Proxy()
        with self.assertRaises(SpoolFailedClosed):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        self.assert_failed_closed(s, "tx1_commit_io_error")
        real.close()


class RecoveryTests(SpoolTestCase):
    def test_restart_closes_open_intent_as_unknown(self) -> None:
        """GLB-T02 (TX6): an open row becomes an `unknown_after_restart` outcome with fields from its intent."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s = self.restart(s, FakeKeys(current="k1"))
        self.assertTrue(s.ready)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
        out = json.loads(self.rows("SELECT body FROM records WHERE phase = 'outcome'")[0]["body"])
        self.assertEqual(out["reason"], "unknown_after_restart")
        for name in ("status", "error_code", "latency_ms", "upstream_correlation"):
            self.assertIsNone(out[name])
        self.assertEqual((out["memberRef"], out["route"], out["key_id"]), ("m-17", "/api/v1/invoices", "k1"))
        self.assertEqual(self.usage(), {("t1", "write_through"): 2, ("*", "write_through"): 2})

    def test_pruned_intent_recovered_with_identity_fields_from_open_row(self) -> None:
        """GLB-T30: with the intent record pruned (as TX5 would), TX6 takes identity from the open row."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_intent("a2", "t2", INTENT_FIELDS)
        s.write_outcome("a2", {"status": 200})
        s.close()
        conn = self.raw()
        chain1 = conn.execute("SELECT chain FROM records WHERE seq = 1").fetchone()[0]
        conn.execute("BEGIN")
        conn.execute("DELETE FROM records WHERE seq = 1")
        conn.execute("UPDATE checkpoint SET pruned_through = 1, pruned_chain = ?", (chain1,))
        conn.execute("UPDATE usage SET units = units - 1 WHERE tenant_id IN ('t1', '*')")
        conn.execute("COMMIT")
        s = self.start()
        self.assertTrue(s.ready, s.reason)
        self.assertEqual(s.pages, [])
        out = json.loads(self.rows("SELECT body FROM records WHERE audit_id = 'a1'")[0]["body"])
        self.assertEqual((out["phase"], out["tenant_id"], out["memberRef"], out["token_id"]),
                         ("outcome", "t1", "m-17", "tok-9"))

    def test_usage_counters_recomputed_and_checked_at_start(self) -> None:
        """GLB-T58: a usage mismatch alone is rewritten and paged; the file serves."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_outcome("a1", {"status": 200})
        s.close()
        self.raw().execute("UPDATE usage SET units = 99 WHERE tenant_id = 't1'")
        s = self.start()
        self.assertTrue(s.ready)
        self.assertIn("usage_mismatch_rewritten", [p[0] for p in s.pages])
        self.assertEqual(self.usage(), {("t1", "write_through"): 2, ("*", "write_through"): 2})

    def test_deleted_open_row_fails_closed_not_usage_rewrite(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("DELETE FROM open_intents")
        self.assert_failed_closed(self.start(), "open_row_missing:a1")

    def test_missing_or_bad_mac_open_row_detected_at_recovery(self) -> None:
        """GLB-T46: a bad row_mac at start fails closed and leaves the row in the preserved file."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("UPDATE open_intents SET row_mac = zeroblob(32)")
        self.assert_failed_closed(self.start(), "open_row_mac:a1")
        self.assertEqual(len(self.rows("SELECT * FROM open_intents")), 1)

    def test_open_row_with_existing_outcome_fails_closed(self) -> None:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        (row,) = self.rows("SELECT * FROM open_intents")
        s.write_outcome("a1", {"status": 200})
        s.close()
        self.raw().execute("INSERT INTO open_intents VALUES (?,?,?,?,?,?,?,?)", tuple(row.values()))
        self.assert_failed_closed(self.start(), "open_row_has_outcome:a1")

    def _body(self, seq: int, **changes) -> bytes:
        body = json.loads(self.rows("SELECT body FROM records WHERE seq = ?", (seq,))[0]["body"])
        body.update(changes)
        return _canon(body)

    def test_local_chain_binding_and_key_sequence_tampering_detected(self) -> None:
        """GLB-T65 and N7: chain, binding and key-sequence edits fail closed, even when the edit names a missing key."""
        cases = {  # name: (expected reason, tamper statements)
            "chain": ("chain:1", lambda: [("UPDATE records SET chain = zeroblob(32) WHERE seq = 1", ())]),
            "binding": ("record_binding:2:tenant_id",
                        lambda: [("UPDATE records SET tenant_id = 't2' WHERE seq = 2", ())]),
            "consistent_edit": ("chain:2", lambda: [("UPDATE records SET tenant_id = 't2', body = ? WHERE seq = 2",
                                                     (self._body(2, tenant_id="t2"),))]),
            "key_sequence_to_missing_key": ("key_sequence:2", lambda: [
                ("UPDATE records SET key_id = 'k9', body = ? WHERE seq = 2", (self._body(2, key_id="k9"),))]),
            "truncated_suffix": ("seq_not_contiguous", lambda: [("DELETE FROM records WHERE seq = 2", ())]),
            "non_canonical_body": ("record_body_not_canonical:2", lambda: [
                ("UPDATE records SET body = ? WHERE seq = 2", (self._body(2) + b" ",))]),
        }
        for name, (reason, sql) in cases.items():
            with self.subTest(name):
                for s in self.spools:
                    s.close()
                for f in os.listdir(self.dir):
                    os.remove(os.path.join(self.dir, f))
                s = self.start()
                s.write_intent("a1", "t1", INTENT_FIELDS)
                s.write_outcome("a1", {"status": 200})
                s.close()
                conn = self.raw()
                for statement, args in sql():
                    conn.execute(statement, args)
                conn.close()
                self.assert_failed_closed(self.start(FakeKeys(unloadable=("k9",))), reason)

    def test_only_fault_a_missing_key_gives_key_missing(self) -> None:
        """N7 and 4.8: a file whose only fault is an unloadable key gets key_missing; open rows stay open."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s = self.restart(s, FakeKeys(unloadable=("k1",)))
        self.assertEqual(s.state, "key_missing")
        self.assertFalse(os.path.exists(self.db + ".failed"))
        self.assertEqual(len(self.rows("SELECT * FROM open_intents")), 1)
        with self.assertRaises(SpoolNotServing):
            s.write_intent("a2", "t1", INTENT_FIELDS)
        self.assertTrue(self.restart(s).ready)


class CoverageTests(SpoolTestCase):
    def test_intent_whose_recovery_outcome_exceeds_ceiling_refused(self) -> None:
        """GLB-T50, copied fields: TX1 refuses an intent whose outcome could not fit, so recovery never bricks.

        The reservation is the outcome with every field at its bound, the widest seq and a 64-byte key id (M5, L1).
        """
        probe = dict(INTENT_FIELDS, route="", status=599, error_code="e" * 62, latency_ms=2**31 - 1,
                     upstream_correlation="u" * 254, reason="r" * 254, instance_id=INSTANCE, stream="tenant",
                     seq=2**63 - 1, key_id="k" * 64, phase="outcome", audit_id="a1", tenant_id="t1",
                     audit_class="write_through", ts=TS)
        longest = 4096 - len(_canon(probe))
        s = self.start()
        with self.assertRaises(BodyTooLarge):
            s.write_intent("a1", "t1", dict(INTENT_FIELDS, route="r" * (longest + 1)))
        self.assertEqual((self.rows("SELECT * FROM records"), self.usage(), s.ready), ([], {}, True))
        s.write_intent("a1", "t1", dict(INTENT_FIELDS, route="r" * longest))
        s = self.restart(s)
        self.assertTrue(s.ready, s.reason)
        out = self.rows("SELECT body FROM records WHERE phase = 'outcome'")[0]["body"]
        self.assertLessEqual(len(out), 4096)
        self.assertEqual(json.loads(out)["reason"], "unknown_after_restart")

    def _two_open_rows_swapped(self) -> SpoolFile:
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_intent("a2", "t1", INTENT_FIELDS)
        conn = self.raw()
        conn.execute("BEGIN")
        conn.execute("UPDATE open_intents SET audit_id = 'tmp' WHERE audit_id = 'a1'")
        conn.execute("UPDATE open_intents SET audit_id = 'a1' WHERE audit_id = 'a2'")
        conn.execute("UPDATE open_intents SET audit_id = 'a2' WHERE audit_id = 'tmp'")
        conn.execute("COMMIT")
        return s

    def test_open_row_audit_id_swap_detected_at_outcome_and_recovery(self) -> None:
        """GLB-T72: swapped audit_id columns fail closed at TX2 and at start."""
        s = self._two_open_rows_swapped()
        with self.assertRaises(SpoolFailedClosed):
            s.write_outcome("a1", {"status": 200})
        self.assert_failed_closed(s, "open_row_binding:a1:audit_id")
        s.close()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        self._two_open_rows_swapped().close()
        # Recovery checks open rows in seq order: seq 1 now carries the audit_id `a2`.
        self.assert_failed_closed(self.start(), "open_row_binding:a2:audit_id")

    def test_open_row_tenant_swap_detected_at_recovery(self) -> None:
        """GLB-T72 at start."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute("UPDATE open_intents SET tenant_id = 't2'")
        self.assert_failed_closed(self.start(), "open_row_binding:a1:tenant_id")

    def _rotate(self, new_key_field: bool = True) -> None:
        """Hand-build a TX7 `key_rotation` record k1 -> k2 from the section 1 formulas (TX7 itself is slice 2)."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_outcome("a1", {"status": 200})
        s.close()
        conn = self.raw()
        head = conn.execute("SELECT chain FROM records WHERE seq = 2").fetchone()[0]
        body = {"audit_id": None, "audit_class": "band", "instance_id": INSTANCE, "key_id": "k1",
                "phase": "key_rotation", "seq": 3, "stream": "tenant", "tenant_id": "", "ts": TS}
        if new_key_field:
            body["new_key_id"] = "k2"
        body = _canon(body)
        chain = _chain("k1", head, body)
        conn.execute("BEGIN")
        conn.execute("INSERT INTO records VALUES (3, 'key_rotation', NULL, '', 'k1', 'band', ?, ?)", (chain, body))
        conn.execute("UPDATE checkpoint SET head_seq = 3, head_chain = ?, active_key_id = ?",
                     (chain, "k2" if new_key_field else "k1"))
        conn.execute("INSERT INTO usage VALUES ('', 'band', 1), ('*', 'band', 1)")
        if new_key_field:  # TX7 records the new key as used (Q-925, option (a))
            conn.execute("INSERT INTO used_keys VALUES ('k2')")
        conn.execute("COMMIT")

    def test_key_rotation_then_writes_under_new_key(self) -> None:
        """4.4 step 4 key sequence across a `key_rotation` record; TX1 then chains under the new key."""
        self._rotate()
        s = self.start(FakeKeys(current="k2"))
        self.assertTrue(s.ready, s.reason)
        s.write_intent("a2", "t1", INTENT_FIELDS)
        row = self.rows("SELECT * FROM records WHERE seq = 4")[0]
        prev = self.rows("SELECT chain FROM records WHERE seq = 3")[0]["chain"]
        self.assertEqual((row["key_id"], row["chain"]), ("k2", _chain("k2", prev, row["body"])))

    def test_missing_old_key_runs_loaded_key_checks_first(self) -> None:
        """GLB-T101 (N7): with k1 unloadable, the file alone gets key_missing; a k2 chain edit fails closed."""
        self._rotate()
        s = self.start(FakeKeys(current="k2"))
        s.write_intent("a2", "t1", INTENT_FIELDS)
        s.write_outcome("a2", {"status": 200})
        s = self.restart(s, FakeKeys(current="k2", unloadable=("k1",)))
        self.assertEqual((s.state, s.missing_keys), ("key_missing", ("k1",)))
        s.close()
        self.raw().execute("UPDATE records SET chain = zeroblob(32) WHERE seq = 4")
        self.assert_failed_closed(self.start(FakeKeys(current="k2", unloadable=("k1",))), "chain:4")

    def test_key_rotation_without_new_key_fails_closed(self) -> None:
        self._rotate(new_key_field=False)
        self.assert_failed_closed(self.start(), "key_rotation_names_no_key:3")

    def test_preauth_file_has_no_open_rows(self) -> None:
        """Section 2: `preauth` never has `open_intents` rows."""
        self.db = os.path.join(self.dir, "spool-preauth.db")
        s = self.start(stream="preauth")
        self.assertTrue(s.ready)
        with self.assertRaises(RecordRefused):
            s.write_intent("a1", "t1", INTENT_FIELDS)
        s.close()
        self.raw().execute(
            "INSERT INTO open_intents VALUES ('a1', 1, 't1', 'k1', zeroblob(32), x'7b7d', 1, zeroblob(32))")
        s = SpoolFile.start(self.dir, stream="preauth", instance_id=INSTANCE, keys=FakeKeys())
        self.spools.append(s)
        self.assertEqual((s.state, s.reason), ("failed_closed", "preauth_has_open_rows"))
        self.assertTrue(os.path.exists(self.db + ".failed"))

    def test_local_snapshot_matches_store_at_own_head(self) -> None:
        """6.2 with 4.7: a fresh file's snapshot passes against an absent store and against its own head."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_outcome("a1", {"status": 200})
        snap = s.local_snapshot()
        self.assertEqual((snap.pruned_through, snap.head_seq, sorted(snap.chain_at)), (0, 2, [1, 2]))
        self.assertTrue(compare_snapshot(snap, None)[0])
        self.assertTrue(compare_snapshot(snap, StoreCheckpoint(0, ZERO, 2, snap.head_chain))[0])
        self.assertFalse(compare_snapshot(snap, StoreCheckpoint(0, ZERO, 1, snap.head_chain))[0])


def _child_main(directory: str, point: str) -> None:
    """Crash child: start the spool, run the step that reaches `point`, and SIGKILL itself there."""
    def hook(p: str) -> None:
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)
            signal.pause()  # the signal may reach another thread first: this one must not go on

    roomy_volume().start()  # the parent's patch does not reach this process
    issue_on_use().start()
    s = SpoolFile.start(directory, stream="tenant", instance_id=INSTANCE, keys=FakeKeys(), environment="test",
                        test_hook=hook, clock=lambda: TS)
    if point.startswith("tx1"):
        s.write_intent("c1", "t1", INTENT_FIELDS)
    elif point.startswith("tx2"):
        s.write_intent("c2", "t1", INTENT_FIELDS)
        s.write_outcome("c2", {"status": 200})
    sys.exit(3)  # the hook was not reached


class CrashTests(SpoolTestCase):
    def crash_at(self, point: str) -> None:
        proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                              capture_output=True)
        self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])

    def test_spool_intent_survives_sigkill_before_handler(self) -> None:
        """GLB-T01 (DP1): before COMMIT nothing is kept; after COMMIT the open row survives and recovery closes it."""
        self.crash_at("tx1.before_commit")
        s = self.start()
        self.assertEqual((self.rows("SELECT * FROM records"), s.ready), ([], True))
        s.close()
        self.crash_at("tx1.after_commit")
        s = self.start()
        self.assertTrue(s.ready)
        phases = [(r["audit_id"], r["phase"]) for r in self.rows("SELECT * FROM records ORDER BY seq")]
        self.assertEqual(phases, [("c1", "intent"), ("c1", "outcome")])

    def test_crash_before_outcome_commit_recovered_as_unknown(self) -> None:
        """GLB-T02 (DP2): a crash before TX2 commits leaves the open row; the next start closes it as unknown."""
        self.crash_at("tx2.before_commit")
        self.assertEqual([r["audit_id"] for r in self.rows("SELECT audit_id FROM open_intents")], ["c2"])
        s = self.start()
        self.assertTrue(s.ready)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
        out = json.loads(self.rows("SELECT body FROM records WHERE phase = 'outcome'")[0]["body"])
        self.assertEqual((out["audit_id"], out["reason"], out["status"]), ("c2", "unknown_after_restart", None))

    def test_crash_during_recovery_resumes_without_double_close(self) -> None:
        """GLB-T31 (DP6): a SIGKILL after the first TX6 commit; the next start closes the rest, each row once."""
        s = self.start()
        s.write_intent("a1", "t1", INTENT_FIELDS)
        s.write_intent("a2", "t1", INTENT_FIELDS)
        s.close()
        self.crash_at("tx6.after_commit")
        self.assertEqual([r["audit_id"] for r in self.rows("SELECT audit_id FROM open_intents")], ["a2"])
        s = self.start()
        self.assertTrue(s.ready)
        outcomes = [r["audit_id"] for r in self.rows("SELECT audit_id FROM records WHERE phase = 'outcome'")]
        self.assertEqual(sorted(outcomes), ["a1", "a2"])


class SnapshotComparisonTests(unittest.TestCase):
    """GLB-T70: every 4.7 row, passing and failing."""

    C = {i: bytes([i]) * 32 for i in range(1, 8)}

    def local(self, pt=2, head=5) -> LocalSnapshot:
        return LocalSnapshot(pt, self.C[pt] if pt else ZERO, head, self.C[head],
                             {i: self.C[i] for i in range(pt + 1, head + 1)})

    def check(self, store, ok, local=None) -> None:
        got, reason = compare_snapshot(local or self.local(), store)
        self.assertEqual(got, ok, reason)

    def test_store_absent(self) -> None:
        self.check(None, True, LocalSnapshot(0, ZERO, 3, self.C[3], {}))
        self.check(None, False)

    def test_watermark_rows(self) -> None:
        self.check(StoreCheckpoint(1, self.C[1], 5, self.C[5]), False)  # local pruned beyond watermark
        self.check(StoreCheckpoint(2, self.C[2], 5, self.C[5]), True)  # equal, chain at anchor
        self.check(StoreCheckpoint(2, self.C[3], 5, self.C[5]), False)
        self.check(StoreCheckpoint(2, self.C[2], 2, self.C[2]), True, LocalSnapshot(2, self.C[2], 2, self.C[2], {}))
        self.check(StoreCheckpoint(2, self.C[3], 2, self.C[3]), False, LocalSnapshot(2, self.C[2], 2, self.C[2], {}))
        self.check(StoreCheckpoint(4, self.C[4], 5, self.C[5]), True)  # row at wm_seq
        self.check(StoreCheckpoint(4, self.C[3], 5, self.C[5]), False)

    def test_head_rows(self) -> None:
        self.check(StoreCheckpoint(2, self.C[2], 6, self.C[6]), False)  # store head beyond local head
        self.check(StoreCheckpoint(2, self.C[2], 4, self.C[4]), True)
        self.check(StoreCheckpoint(2, self.C[2], 4, self.C[5]), False)
        self.check(StoreCheckpoint(2, self.C[2], 2, self.C[2]), True)  # S.head_seq = L.pruned_through
        self.check(StoreCheckpoint(2, self.C[2], 2, self.C[3]), False)
        self.check(StoreCheckpoint(3, self.C[3], 2, self.C[2]), False)  # malformed: head below watermark


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child_main(sys.argv[2], sys.argv[3])
    else:
        unittest.main()
