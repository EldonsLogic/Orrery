"""PLT-028, the last slice: the founders' answers that the spool can build now (gateway-audit-spool.md).

Q-911 (a): the code `cross_tenant_refused`, and the file a verified refusal goes to (#1172 Low). The fix-check of
#1178, Low 1: a long `memberRef` beside a role list that fits alone. README 12 (a): the file cap counts the pages in
use.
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
import test_plt_028_audit_spool_slice2b6c as slice2b6c  # noqa: E402

from gateway.spool import AckReceipt, SpoolFull, admission, constants, crypto, rows  # noqa: E402
from gateway.spool.constants import SECURITY_REFUSALS  # noqa: E402

FIELDS = base.INTENT_FIELDS
REAL_MEASURE = admission._measure  # the base case patches it in `setUp`
CROSS = "cross_tenant_refused"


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


if __name__ == "__main__":
    unittest.main()
