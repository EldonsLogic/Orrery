"""PLT-028 slice 2b-1: 5.1 admission for W, T, G, K and S, and the 5.3 physical guard (gateway-audit-spool.md 2.3).

The numbers are the spec's own literals, never the package's constants. Usage is seeded on disk while the file serves
(a restart would recompute it, 4.4 step 4).
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402

from gateway.spool import AdmissionRefused, SpoolFull, rotate_keys  # noqa: E402
from gateway.spool import admission  # noqa: E402

FIELDS, TS, MIB = base.INTENT_FIELDS, base.TS, 1024**2
OK = {"status": 200}
REAL_MEASURE = admission._measure  # `setUp` patches it


class Case(slice2a.Case):
    def seed(self, *rows: tuple[str, str, int], stream: str = "tenant") -> None:
        """Set `usage` to exactly these (tenant, class, units) rows."""
        conn = sqlite3.connect(self.db.replace("tenant", stream), isolation_level=None)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM usage")
        conn.executemany("INSERT INTO usage VALUES (?, ?, ?)", rows)
        conn.execute("COMMIT")
        conn.close()
        self.outside_write_done()  # README 20 (a)

    def refused(self, s, path: str, reason: str, call, tenant: str = "t1") -> None:
        """Refused with 503, nothing written, still serving, counted once (5.2 step 3)."""
        db = self.db.replace("tenant", s.stream)
        conn = sqlite3.connect(db)
        self.addCleanup(conn.close)
        before, counted = list(conn.iterdump()), s.refusal_counts().get((tenant, path, reason), 0)
        with self.assertRaises(AdmissionRefused) as caught:
            call()
        error = caught.exception
        self.assertEqual((error.path, error.reason, error.code), (path, reason, "audit_unavailable"))
        self.assertEqual((s.state, s._conn.in_transaction, list(conn.iterdump())), ("serving", False, before))
        self.assertEqual(s.refusal_counts()[(tenant, path, reason)], counted + 1)


class LimitTests(Case):
    def test_write_intent_and_read_outcome_at_each_boundary(self) -> None:
        """5.1 W and T. Each case: usage one unit below the limit is admitted, at the limit refused."""
        def w(s, a):
            return s.write_intent(a, "t1", FIELDS)

        def t(s, a):
            return s.write_read_outcome(a, "t1", FIELDS, OK)

        s = self.start()
        cases = [("W", w, 63_857 - 3, 13_107 - 3), ("T", t, 59_761 - 1, 9_011 - 1)]
        for path, call, file_room, tenant_room in cases:
            for extra, refuse in ((0, False), (1, True)):
                fills = {
                    "file_limit": [
                        # other tenants' write-through units, ordinary units, and both together (`ord + wt`)
                        [("*", "write_through", file_room + extra)], [("*", "ordinary", file_room + extra)],
                        [("*", "ordinary", 47_473), ("*", "write_through", file_room + extra - 47_473)],
                    ],
                    "tenant_limit": [[("t1", "write_through", tenant_room + extra),
                                      ("*", "write_through", tenant_room + extra)]],
                }
                for reason, seeds in fills.items():
                    for i, seed in enumerate(seeds):
                        with self.subTest(path=path, reason=reason, refuse=refuse, seed=seed):
                            self.seed(*seed)
                            audit_id = f"{path}-{reason}-{i}"
                            if refuse:
                                self.refused(s, path, reason, lambda: call(s, audit_id + "-over"))
                            else:
                                call(s, audit_id)

    def test_other_classes_and_other_tenants_do_not_count(self) -> None:
        """`security` and `band` units have their own reserves; GLB-T45: a tenant at its share blocks only itself."""
        s = self.start()
        self.seed(("*", "security", 60_000), ("*", "band", 60_000), ("t1", "ordinary", 13_107),
                  ("*", "ordinary", 13_107), ("t2", "write_through", 13_107), ("*", "write_through", 13_107))
        s.write_intent("a1", "t1", FIELDS)
        s.write_read_outcome("a2", "t1", FIELDS, OK)
        self.refused(s, "W", "tenant_limit", lambda: s.write_intent("a3", "t2", FIELDS), "t2")
        self.refused(s, "T", "tenant_limit", lambda: s.write_read_outcome("a3", "t2", FIELDS, OK), "t2")

    def test_worked_example_last_writes_of_one_tenant(self) -> None:
        """5.1 worked example (GLB-T96): 6,553 finished writes, or 2,047 after 9,011 reads; then 503."""
        s = self.start()
        for start, writes in ((0, 6_553), (9_011, 2_047)):
            with self.subTest(start=start):
                used = start + 2 * (writes - 1)
                self.seed(("t1", "write_through", used), ("*", "write_through", used))
                s.write_intent(f"last-{start}", "t1", FIELDS)
                s.write_outcome(f"last-{start}", OK)
                self.refused(s, "W", "tenant_limit", lambda: s.write_intent(f"over-{start}", "t1", FIELDS))

    def test_security_refusal_stops_at_its_reserve_and_only_there(self) -> None:
        """5.1 S: 1,024 (`preauth` 512) `security` units of all tenants; no other class counts (GLB-T100)."""
        for s, limit in ((self.start(), 1_024), (self.preauth(), 512)):
            with self.subTest(stream=s.stream):
                others = [("*", c, 70_000) for c in ("ordinary", "write_through", "band")]
                self.seed(("*", "security", limit - 1), *others, stream=s.stream)
                s.write_security_refusal("s1", "t1", "caller_mismatch", {})
                self.refused(s, "S", "file_limit",
                             lambda: s.write_security_refusal("s2", "t2", "caller_mismatch", {}), "t2")
                self.seed(stream=s.stream)
                s.write_security_refusal("s2", "t2", "caller_mismatch", {})  # room again: the same id is recorded

    def test_aggregates_stop_at_the_rotation_slot_and_rotation_at_the_band(self) -> None:
        """5.1 G and K: 639 and 655 (`preauth` 240 and 256); the last 16 units serve key rotation only."""
        for stream, s, g_limit, k_limit in (("tenant", self.start(), 639, 655), ("preauth", self.preauth(), 240, 256)):
            with self.subTest(stream=stream):
                self.seed(("*", "band", g_limit - 1), stream=stream)
                s.write_aggregate("t1", TS, TS, {})
                over = lambda: s.write_aggregate("t2", TS, TS, {})  # noqa: E731
                self.refused(s, "G", "file_limit", over, "t2")
                s.rotate_key("k2")  # the slot is still open to K
                self.seed(("*", "band", k_limit - 1), stream=stream)
                s.rotate_key("k3")
                self.refused(s, "K", "file_limit", lambda: s.rotate_key("k4"), "")
                self.assertEqual(s.active_key_id(), "k3")
                self.seed(stream=stream)
                s.rotate_key("k4")  # 4.5: the refused rotation is retried

    def test_aggregate_cap_per_tenant_and_for_the_platform(self) -> None:
        """5.1 G: fewer than 8 unforwarded aggregates (`preauth` 64); a `key_rotation` row is not an aggregate."""
        for s, cap in ((self.start(), 8), (self.preauth(), 64)):
            s.rotate_key("k2")
            for tenant in ("t1", ""):
                with self.subTest(stream=s.stream, tenant=tenant):
                    for _ in range(cap):
                        s.write_aggregate(tenant, TS, TS, {})
                    self.refused(s, "G", "tenant_limit", lambda: s.write_aggregate(tenant, TS, TS, {}), tenant)
            s.write_aggregate("t2", TS, TS, {})

    def test_partial_rotation_at_the_preauth_band_pages_and_retries(self) -> None:
        tenant, preauth = self.start(), self.preauth()
        self.seed(("*", "band", 256), stream="preauth")
        with self.assertRaises(AdmissionRefused):
            rotate_keys(tenant, preauth, "k2")
        self.assertEqual((tenant.active_key_id(), preauth.active_key_id()), ("k2", "k1"))
        self.assertEqual(preauth.pages[-1][0], "key_rotation_failed")
        self.seed(stream="preauth")
        rotate_keys(tenant, preauth, "k2")
        self.assertEqual(preauth.active_key_id(), "k2")

    def test_counters_after_rollback_and_recovery(self) -> None:
        """Real rows against a small share (9): a rolled-back TX1 takes nothing and recovery returns
        the reservation."""
        with mock.patch.object(admission, "WRITE_TENANT_UNITS", 9):
            s = self.start()
            for i in range(2):
                s.write_intent(f"a{i}", "t1", FIELDS)
                s.write_outcome(f"a{i}", OK)
            real = s._conn
            for _ in range(3):
                s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.FULL)
                with self.assertRaises(SpoolFull):
                    s.write_intent("a2", "t1", FIELDS)
                s._conn = real
            self.assertEqual(self.usage(), {("t1", "write_through"): 4, ("*", "write_through"): 4})
            s.write_intent("a2", "t1", FIELDS)  # 7 units, one of them held
            self.refused(s, "W", "tenant_limit", lambda: s.write_intent("a3", "t1", FIELDS))
            s.close()
            self.raw().execute("UPDATE usage SET units = 1")  # recomputed at start, never trusted
            s = self.start()
            self.assertEqual(self.usage(), {("t1", "write_through"): 6, ("*", "write_through"): 6,
                                            ("t1", "band"): 1, ("*", "band"): 1})  # `close()` wrote the refusal above
            s.write_intent("a3", "t1", FIELDS)  # 9 units: exactly at the limit
            self.refused(s, "W", "tenant_limit", lambda: s.write_intent("a4", "t1", FIELDS))

    def test_closing_transactions_are_never_refused(self) -> None:
        """5.1 O: TX2, and TX6 at start, with every limit passed and the guard failing (GLB-T55)."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.write_intent("a2", "t1", FIELDS)
        full = [(t, c, 70_000) for t in ("t1", "*") for c in ("ordinary", "write_through", "security", "band")]
        self.seed(*full)
        with mock.patch.object(admission, "_measure", return_value=(10**12, 0)), \
                mock.patch.object(admission, "_over_limit", return_value="file_limit"):
            s._guard._read_at = None
            s.write_outcome("a1", OK)
            s = self.restart(s)
            self.assertTrue(s.ready)
            with self.assertRaises(SpoolFull):
                s.write_intent("a3", "t1", FIELDS)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])


class GuardTests(Case):
    def setUp(self) -> None:
        super().setUp()
        self.now, self.size, self.free, self.reads = 0.0, 0, 10**12, 0

        def measure(path, conn):
            self.reads += 1
            return None if self.size is None else (self.size, self.free)

        for name, value in (("_measure", measure), ("_monotonic", lambda: self.now)):
            patch = mock.patch.object(admission, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def set(self, size, free=10**12) -> None:
        self.size, self.free, self.now = size, free, self.now + 1

    def refused_full(self, s, path: str, reason: str, call, tenant: str = "t1") -> None:
        """7.2: the guard behaves as SQLITE_FULL: rolled back, 503, the file keeps serving."""
        head = s.local_snapshot().head_seq
        with self.assertRaises(SpoolFull) as caught:
            call()
        self.assertEqual(caught.exception.code, "audit_unavailable")
        self.assertEqual((s.state, s._conn.in_transaction, s.local_snapshot().head_seq), ("serving", False, head))
        self.assertEqual(s.refusal_counts()[(tenant, path, reason)], 1)

    def test_file_cap_and_volume_floor_per_path(self) -> None:
        """5.3: 512 MiB (`preauth` 64 MiB); 64 MiB free for W and T, 16 MiB for G, K and S; 8 KiB per held open row."""
        tenant, preauth = self.start(), self.preauth()
        tenant.write_intent("held", "t1", FIELDS)  # H = 1 in the tenant file
        n = iter(range(100))
        calls = [
            (tenant, "T", 64, 1, "t1", lambda: tenant.write_read_outcome(f"t{next(n)}", "t1", FIELDS, OK)),
            (tenant, "G", 16, 1, "t1", lambda: tenant.write_aggregate("t1", TS, TS, {})),
            (tenant, "K", 16, 1, "", lambda: tenant.rotate_key(f"k-{next(n)}")),
            (tenant, "S", 16, 1, "t1",
             lambda: tenant.write_security_refusal(f"s{next(n)}", "t1", "caller_mismatch", {})),
            (tenant, "W", 64, 1, "t1", lambda: tenant.write_intent(f"w{next(n)}", "t1", FIELDS)),
            (preauth, "G", 16, 0, "t1", lambda: preauth.write_aggregate("t1", TS, TS, {})),
            (preauth, "K", 16, 0, "", lambda: preauth.rotate_key(f"k-{next(n)}")),
            (preauth, "S", 16, 0, "",
             lambda: preauth.write_security_refusal(f"s{next(n)}", "", "caller_mismatch", {})),
        ]
        for s, path, floor, held, who, call in calls:
            with self.subTest(stream=s.stream, path=path):
                cap = (512 if s is tenant else 64) * MIB - 8192 * held
                low = floor * MIB + 8192 * held
                self.set(cap + 1)
                self.refused_full(s, path, "file_cap", call, who)
                self.set(0, low - 1)
                self.refused_full(s, path, "volume_floor", call, who)
                self.set(cap, low)
                call()

    def test_unreadable_volume_refuses_and_recovers(self) -> None:
        s = self.start()
        self.set(None)
        self.refused_full(s, "W", "guard_unreadable", lambda: s.write_intent("a1", "t1", FIELDS))
        self.set(0)
        s.write_intent("a1", "t1", FIELDS)

    def test_measured_at_most_once_per_second_with_live_reservations(self) -> None:
        s = self.start()
        self.set(512 * MIB - 8192)
        s.write_intent("a1", "t1", FIELDS)
        s.write_outcome("a1", OK)
        self.now += 0.999
        s.write_intent("a2", "t1", FIELDS)
        self.assertEqual(self.reads, 1)
        s.write_intent("a3", "t1", FIELDS)  # one row held: exactly at the cap
        self.refused_full(s, "W", "file_cap", lambda: s.write_intent("a4", "t1", FIELDS))  # two held, same reading
        self.now += 0.001
        with self.assertRaises(SpoolFull):
            s.write_intent("a4", "t1", FIELDS)
        self.assertEqual(self.reads, 2)


class MeasureTests(Case):
    def test_measure_reads_live_pages_wal_and_space_free_to_this_user(self) -> None:
        """README 12 (a): the main file counts `page_count - freelist_count` pages, the `-wal` its real size."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        volume = mock.Mock(f_bavail=7, f_bfree=9, f_frsize=512, f_bsize=4096)
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)

        def live() -> int:
            pages, free, size = (conn.execute(f"PRAGMA {n}").fetchone()[0]
                                 for n in ("page_count", "freelist_count", "page_size"))
            return (pages - free) * size

        with mock.patch.object(admission.os, "statvfs", return_value=volume):
            wal = Path(self.db + "-wal").stat().st_size
            self.assertGreater(wal, 0)
            self.assertEqual(REAL_MEASURE(self.db, conn), (live() + wal, 7 * 512))
            s.close()
            Path(self.db + "-wal").unlink(missing_ok=True)
            self.assertEqual(REAL_MEASURE(self.db, conn), (live(), 7 * 512))
        self.assertIsNone(REAL_MEASURE(self.db + ".absent", conn))
        with mock.patch.object(admission.os, "statvfs", side_effect=PermissionError):
            self.assertIsNone(REAL_MEASURE(self.db, conn))


if __name__ == "__main__":
    unittest.main()
