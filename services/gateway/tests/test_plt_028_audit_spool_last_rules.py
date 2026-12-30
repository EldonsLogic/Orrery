"""PLT-028, the last slice: the founders' answers that the spool can build now (gateway-audit-spool.md).

Q-911 (a): the code `cross_tenant_refused`, and the file a verified refusal goes to (#1172 Low). The fix-check of
#1178, Low 1: a long `memberRef` beside a role list that fits alone. README 12 (a): the file cap counts the pages in
use. Q-910 (a): the outcome of a write that names a security refusal is a `security` record.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b3 as slice2b3  # noqa: E402
import test_plt_028_audit_spool_slice2a as slice2a  # noqa: E402
import test_plt_028_audit_spool_slice2b5 as slice2b5  # noqa: E402
import test_plt_028_audit_spool_slice2b6c as slice2b6c  # noqa: E402
import test_plt_028_audit_spool_slice4 as slice4  # noqa: E402

from gateway.spool import AckReceipt, RecordRefused, SpoolFull, admission, constants, crypto, rows  # noqa: E402
from gateway.spool.constants import SECURITY_REFUSALS  # noqa: E402

FIELDS = base.INTENT_FIELDS
REAL_MEASURE = admission._measure  # the base case patches it in `setUp`
REFUSED = {"status": 403, "error_code": "caller_mismatch"}  # found after TX1 used the id (section 3, Q-910)
CROSS = "cross_tenant_refused"
committed = slice2b6c.committed


class Case(slice2b3.Case):
    def file_rows(self, name: str) -> list[tuple]:
        conn = sqlite3.connect(os.path.join(self.dir, name))
        self.addCleanup(conn.close)
        return conn.execute("SELECT phase, tenant_id, audit_class, body FROM records ORDER BY seq").fetchall()


class CrossTenantRefusalTests(Case):
    def test_the_code_is_in_the_closed_set(self) -> None:
        """Q-911 (a): the spec names the code, so the closed set takes it, and only it."""
        self.assertEqual(SECURITY_REFUSALS,
                         {"caller_mismatch", "tenant_in_payload", "cross_tenant_refused", "region_policy_refused"})

    def test_a_verified_cross_tenant_refusal_goes_to_the_tenant_file(self) -> None:
        """Section 3, GLB-T99 (#1172 Low): a verified caller's refusal is written in the `tenant` file, under the
        verified tenant, the other tenant in the body only, and the caller is shown only the code (Q-911 (a))."""
        s, p = self.start(), self.preauth()
        sent: list = []
        self.assertIs(s.record_security_refusal("x1", "t1", CROSS, dict(FIELDS, named_tenant_id="t2"), sent.append),
                      True)
        self.assertEqual(sent, [CROSS])
        (phase, tenant, audit_class, body), = self.file_rows("spool-tenant.db")
        self.assertEqual((phase, tenant, audit_class), ("outcome", "t1", "security"))
        body = json.loads(body)
        self.assertEqual((body["error_code"], body["named_tenant_id"]), (CROSS, "t2"))
        self.assertEqual((body["identity"], body["memberRef"], body["token_id"]), ("verified", "m-17", "tok-9"))
        self.assertEqual(self.file_rows("spool-preauth.db"), [])
        self.assertEqual((s.refusal_counts(), p.refusal_counts()), ({}, {}))

    def test_a_verified_refusal_sent_to_the_preauth_file_is_not_written_there(self) -> None:
        """#1172 Low: the `preauth` file takes no identity, so a verified refusal that the wiring sends there by
        mistake leaves no row in it; it is counted and pages, and the caller still gets only the code."""
        p = self.preauth()
        sent: list = []
        self.assertIs(p.record_security_refusal("x1", "t1", CROSS, dict(FIELDS, named_tenant_id="t2"), sent.append,
                                                peer="203.0.113.7"), False)
        self.assertEqual(sent, [CROSS])
        self.assertEqual(self.file_rows("spool-preauth.db"), [])
        self.assertEqual([key[1] for key in p.refusal_counts()], ["S"])
        self.assertEqual(p.pages[-1][0], "security_refusal_unrecorded")
        # An unverified request naming another tenant is the `preauth` file's own: written there, no identity.
        self.assertIs(p.record_security_refusal("x2", "t1", CROSS, {"named_tenant_id": "t2"}, sent.append,
                                                peer="203.0.113.7"), True)
        (phase, tenant, audit_class, body), = self.file_rows("spool-preauth.db")
        self.assertEqual((phase, tenant, audit_class), ("outcome", "t1", "security"))
        self.assertNotIn("identity", json.loads(body))


class LongIdentityTests(Case):
    def size(self, s, fields: dict) -> int:
        record = rows.ordinary_fields(fields, {"status": 200}, verified=True)
        spool = s._spool_fields(constants.RECOVERY_SEQ_BOUND, "k" * constants.KEY_ID_MAX_BYTES, "outcome", "a1", "t1",
                                "ordinary")
        return len(crypto.canonical_body(dict(record, **spool)))

    def test_a_long_member_ref_beside_a_role_list_that_fits_alone_is_written(self) -> None:
        """At 31da1351 such a record was only counted, because the role list is longer than the text; now `memberRef`
        becomes the placeholder and the record is written, and it pages. The route text goes first, as before."""
        s = self.start()
        for i, n in enumerate((300, 600, 3_000), start=1):
            with self.subTest(member_ref=n):
                fields = dict(FIELDS, memberRef=constants.MALFORMED_PLACEHOLDER, role_ids=[""])
                fields["role_ids"] = ["r" * (constants.BODY_MAX_BYTES - 10 - self.size(s, fields))]
                self.assertGreater(len(fields["role_ids"][0]), n)  # the role list is the longer value
                fields["memberRef"] = "m" * n
                self.assertIs(s.buffer_record(f"a{i}", "t1", fields, {"status": 200}), True)
                s.flush_batch()
                body = self.body(i)
                self.assertEqual((body["memberRef"], body["route"], body["token_id"]),
                                 (constants.MALFORMED_PLACEHOLDER, constants.MALFORMED_PLACEHOLDER, FIELDS["token_id"]))
                self.assertEqual(body["role_ids"], fields["role_ids"])
                self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): i})


class LivePagesTests(slice2b6c.Case):
    """README 12 (a): rows that TX5 deletes give their pages back to the file cap; the cap itself still refuses."""

    def setUp(self) -> None:
        super().setUp()
        clock = iter(range(0, 10**9, 2))  # every guard reading is fresh
        volume = mock.Mock(f_bavail=10**6, f_frsize=4096)
        for target, name, value in ((admission, "_measure", REAL_MEASURE), (admission, "_monotonic", clock.__next__),
                                    (admission.os, "statvfs", lambda path: volume)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def fill(self, s, prefix: str, n: int = 600) -> None:
        for i in range(n):
            self.assertIs(s.buffer_record(f"{prefix}{i}", f"t{i % 4}", FIELDS, {"status": 200}), True)
            if i % 100 == 99:
                s.flush_batch()
        s.flush_batch()

    def pages(self, s) -> int:
        return s._conn.execute("PRAGMA page_count").fetchone()[0]

    def test_fill_prune_refill_does_not_grow_and_the_cap_still_refuses(self) -> None:
        s = self.forwarding()
        self.fill(s, "o")
        head = s.local_snapshot().head_seq
        full_pages, full = self.pages(s), REAL_MEASURE(s.path, s._conn)[0]
        for through in range(constants.READ_BATCH_RECORDS, head + constants.READ_BATCH_RECORDS,
                             constants.READ_BATCH_RECORDS):
            s.apply_ack("tenant", min(through, head), head, 1, [])
        (pages,), (free,), (page_size,) = (s._conn.execute(f"PRAGMA {name}").fetchone()
                                           for name in ("page_count", "freelist_count", "page_size"))
        wal = os.stat(s.path + "-wal").st_size  # the deletes are in the -wal until it is truncated
        self.assertGreater(wal, 0)
        self.assertEqual(REAL_MEASURE(s.path, s._conn)[0], (pages - free) * page_size + wal)  # Low 5: it counts too
        s.truncate_wal()
        main = os.stat(s.path).st_size
        pruned = REAL_MEASURE(s.path, s._conn)[0]
        self.assertLess(pruned, full // 4)  # the freed pages are room again, though the main file is no shorter
        self.assertGreaterEqual(main, full_pages * 4096 // 2)
        s._guard._cap = main - 1  # the old rule (the main file's size) refuses every record here
        s.write_intent("w0", "t1", FIELDS)
        s.write_outcome("w0", {"status": 200})
        s.apply_ack("tenant", head + 2, head + 2, 1, [AckReceipt(head + n, "committed") for n in (1, 2)])
        s._guard._cap = constants.FILE_CAP_BYTES["tenant"]
        self.fill(s, "p")
        s.truncate_wal()
        self.assertLessEqual(self.pages(s), full_pages)  # refilled into the freed pages: the file did not grow
        self.assertEqual(os.stat(s.path).st_size, main)
        s._guard._cap = REAL_MEASURE(s.path, s._conn)[0] - 1  # the cap still counts what is in use
        with self.assertRaises(SpoolFull):
            s.write_intent("w1", "t1", FIELDS)
        self.assertEqual(s.refusal_counts()[("t1", "W", "file_cap")], 1)
        s._guard._cap = constants.FILE_CAP_BYTES["tenant"]
        with mock.patch.object(admission.os, "statvfs", side_effect=OSError("gone")):
            with self.assertRaises(SpoolFull):
                s.write_intent("w2", "t1", FIELDS)
        self.assertEqual(s.refusal_counts()[("t1", "W", "guard_unreadable")], 1)
        s.write_intent("w3", "t1", FIELDS)


class SecurityOutcomeTests(slice2b6c.Case):
    """Q-910 (a): TX2 carries the code, the row is `security`; its intent stays `write_through` (the tenant's view shows
    the start and no end), no admission S is taken, and the write counts as closed everywhere a write is."""

    def row(self, seq: int) -> tuple:
        row, = self.rows("SELECT phase, audit_class, tenant_id FROM records WHERE seq = ?", (seq,))
        return row["phase"], row["audit_class"], row["tenant_id"], self.body(seq)["audit_class"]

    def test_tx2_and_the_kept_retry_write_a_security_outcome(self) -> None:
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_intent("w2", "t1", FIELDS)
        s.write_intent("w3", "t1", FIELDS)
        with mock.patch.dict(constants.SECURITY_RESERVE_UNITS, {"tenant": 0}):  # R_s full: TX2 is path O, never S
            self.assertEqual(s.write_outcome("w1", REFUSED), 4)
            self.assertEqual(s.record_outcome("w2", dict(REFUSED, error_code="cross_tenant_refused")), 5)
        self.assertEqual(s.write_outcome("w3", {"status": 200}), 6)
        self.assertEqual([self.row(n) for n in (1, 4, 5, 6)], [
            ("intent", "write_through", "t1", "write_through"), ("outcome", "security", "t1", "security"),
            ("outcome", "security", "t1", "security"), ("outcome", "write_through", "t1", "write_through")])
        self.assertEqual(self.body(4)["error_code"], "caller_mismatch")
        units = {("t1", "write_through"): 6}  # fix round 1, High 1: the outcome's unit stays on the write share
        self.assertEqual(self.usage(), {**units, **{("*", c): u for (_, c), u in units.items()}})
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, self.usage())
        self.assertEqual(s.refusal_counts(), {})

    def test_a_code_in_reason_alone_makes_it_security(self) -> None:
        """Low 3: `reason` is read as well as `error_code`."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        self.assertEqual(s.write_outcome("w1", {"status": 403, "reason": "caller_mismatch"}), 2)
        self.assertEqual(self.row(2), ("outcome", "security", "t1", "security"))

    def test_one_company_cannot_take_the_security_reserve_of_another(self) -> None:
        """High 1: closing more writes with a security code than R_s holds leaves R_s untouched, so another company's
        security refusal is still recorded; the closing outcomes are never refused."""
        s = self.start()
        with mock.patch.dict(constants.SECURITY_RESERVE_UNITS, {"tenant": 3}):
            for n in range(5):
                s.write_intent(f"w{n}", "t1", FIELDS)
                self.assertEqual(s.write_outcome(f"w{n}", REFUSED), 2 * n + 2)
            sent: list = []
            self.assertIs(s.record_security_refusal("x1", "t2", "caller_mismatch", {"token_id": "tok"},
                                                    sent.append), True)
        self.assertEqual(sent, ["caller_mismatch"])
        self.assertEqual(s.refusal_counts(), {})
        units = {("t1", "write_through"): 10, ("t2", "security"): 1}
        self.assertEqual(self.usage(), {**units, ("*", "write_through"): 10, ("*", "security"): 1})
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, self.usage())

    def test_the_recount_and_pruning_give_the_unit_back_where_it_was_taken(self) -> None:
        """High 1: a TX12 record, a closing `security` outcome and a plain write: the table, the mirror and the recount
        at start agree, and pruning in steps frees each unit in its own class down to nothing."""
        s = self.forwarding()
        s.write_security_refusal("x1", "t1", "caller_mismatch", {"token_id": "tok"})
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", REFUSED)
        s.write_intent("w2", "t1", FIELDS)
        s.write_outcome("w2", {"status": 200})
        units = {("t1", "write_through"): 4, ("t1", "security"): 1}
        self.assertEqual(self.usage(), {**units, ("*", "write_through"): 4, ("*", "security"): 1})
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, self.usage())
        self.assertEqual(s.units_per_tenant(), self.usage())
        s.close()
        s = self.forwarding()
        self.assertNotIn("usage_mismatch_rewritten", [e for e, _ in s.pages])
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, self.usage())
        self.assertEqual(s.apply_ack("tenant", 1, 5, 1, []), 1)  # the TX12 record: no receipt needed
        self.assertEqual(self.usage(), {("t1", "write_through"): 4, ("*", "write_through"): 4})
        self.assertEqual(s.apply_ack("tenant", 3, 5, 1, committed(2, 3)), 2)
        self.assertEqual(self.usage(), {("t1", "write_through"): 2, ("*", "write_through"): 2})
        self.assertEqual(s.apply_ack("tenant", 5, 5, 1, committed(4, 5)), 2)
        self.assertEqual(self.usage(), {})
        self.assertEqual({k: v for k, v in s._ledger.units.items() if v}, {})

    def test_restart_with_the_store_holding_it_open_passes(self) -> None:
        """Recovery recounts the same usage, and step 7 takes the security outcome as the write's end."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", REFUSED)
        s.close()
        s = self.start(store=slice2b5.FakeAuditStore(held=[slice2b5.held("w1")]))
        self.assert_passed(s)
        self.assertNotIn("usage_mismatch_rewritten", [e for e, _ in s.pages])

    def test_a_security_refusal_of_tx12_closes_no_write(self) -> None:
        """Only a write's own outcome closes it: a TX12 record under an id the store holds open does not."""
        s = self.start()
        s.write_security_refusal("x1", "t1", "caller_mismatch", {"token_id": "tok"})
        s.close()
        self.assert_missing(self.start(store=slice2b5.FakeAuditStore(held=[slice2b5.held("x1")])), {"x1": "t1"})

    def test_pruning_the_security_outcome_needs_its_receipt(self) -> None:
        s = self.forwarding()
        s.write_intent("w1", "t1", FIELDS)
        s.write_outcome("w1", REFUSED)
        with self.assertRaises(RecordRefused):
            s.apply_ack("tenant", 2, 2, 1, [AckReceipt(1, "committed")])
        self.assertEqual(s.apply_ack("tenant", 2, 2, 1, [AckReceipt(n, "committed") for n in (1, 2)]), 2)
        self.assertEqual(self.usage(), {})


class LateSecurityOutcomeTests(slice4.Case):
    def test_a_held_security_outcome_goes_late_and_then_to_the_platform(self) -> None:
        """TX10 writes the class the outcome names; the late file's start takes it, and the drain routes it to the
        platform stream, while the intent goes to the tenant's."""
        s = self.start()
        s.write_intent("w1", "t1", FIELDS)
        real = s._conn
        s._conn = slice2a._FailingConn(real, "COMMIT", slice2a.IOERR)
        self.assertIsNone(s.record_outcome("w1", REFUSED))
        s._conn = real
        self.assertEqual(s.state, "failed_closed")
        s.close()
        self.run_drain()
        routes = {(i.kind, i.audit_id): i.route for i in self.sender.items}
        self.assertEqual(routes, {("record", "w1"): "tenant", ("late", "w1"): "platform"})
        late, = [i for i in self.sender.items if i.kind == "late"]
        self.assertEqual(json.loads(late.body)["audit_class"], "security")


if __name__ == "__main__":
    unittest.main()
