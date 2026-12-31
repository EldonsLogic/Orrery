"""PLT-028: the tests of docs/specs/gateway-audit-spool.md section 8 that no other file of this row
has, and the tables of today's default limits.

Written here: GLB-T89 (the usage rows of `preauth` stay within 3 x (provisioned tenants + 2)); the SIGKILL points of
GLB-T66 that no other file killed at: DP0 (the start's TX0), DP2 after the COMMIT (TX2), DP3 (TX3, a read outcome) and
DP6 before the COMMIT (TX6); the spool's half of GLB-T92 (a failed or corrupt `tenant` file refuses every request, a
store mismatch does not) and of GLB-T99 (each security code commits before it is sent, in both files, with the store
up, down or in mismatch; with the key missing it is counted); and the part of GLB-T96 that no other test has (8,191
writes still commit when ordinary records are at their limit). GLB-T56, T60, T73, T77, T88, T90 and T95 are covered by
tests of other files, named in the log of this pull request (docs/log/2026-12-29-partner-claude-code-plt-028-close.md,
with the rows it got wrong corrected in docs/log/2026-12-30-partner-claude-code-plt-028-close-fix2.md). The last
classes compare the two tables of services/gateway/spool/README.md ("Defaults today" and "Limits outside
constants.py") with the code: the first in both directions (with constants.py, for numbers, tuples, lists, sets and
dicts of numbers); the second has one hand-written reader per row (values read from the code of other modules), so it
finds a changed value and a missing row, not a new limit that has no row.
"""
from __future__ import annotations

import ast
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b2 as outage  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as step4  # noqa: E402
import test_plt_028_audit_spool_slice2b6c as step5  # noqa: E402
import test_plt_028_audit_spool_slice6 as signin  # noqa: E402

from gateway.spool import (  # noqa: E402
    AdmissionRefused, RecordRefused, SpoolFile, SpoolNotServing, constants, file_guard, recovery, schema, security)

FIELDS, TS, OK = base.INTENT_FIELDS, base.TS, {"status": 200}
README = Path(__file__).resolve().parents[1] / "spool" / "README.md"


def _child_main(directory: str, point: str) -> None:
    """Crash child (as `test_plt_028_audit_spool._child_main`): SIGKILL itself at `point`. `after_tx0`: the start has
    committed TX0 and returned (TX0 has no hook after its COMMIT). `tx2.*`: one intent, then its outcome. `tx6.*`:
    the start itself, which closes the open rows the parent left."""
    def die() -> None:
        os.kill(os.getpid(), signal.SIGKILL)
        signal.pause()  # the signal may reach another thread first: this one must not go on

    def hook(p: str) -> None:
        if p == point:
            die()

    base.roomy_volume().start()  # the parent's patch does not reach this process
    base.issue_on_use().start()
    s = SpoolFile.start(directory, stream="tenant", instance_id=base.INSTANCE, keys=base.FakeKeys(),
                        environment="test", test_hook=hook, clock=lambda: TS)
    if point == "after_tx0":
        die()
    if point.startswith("tx3"):
        s.write_read_outcome("r1", "t1", FIELDS, OK)
    elif point.startswith("tx2"):
        s.write_intent("c2", "t1", FIELDS)
        s.write_outcome("c2", OK)
    sys.exit(3)  # the hook was not reached


class CrashTests(base.SpoolTestCase):
    def crash_at(self, point: str) -> None:
        proc = subprocess.run([sys.executable, __file__, "--child", self.dir, point], timeout=60,
                              capture_output=True)
        self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr.decode()[-2000:])

    def epoch(self) -> int:
        return self.rows("SELECT epoch FROM owner")[0]["epoch"]

    def test_sigkill_at_dp0_the_start_repeats(self) -> None:
        """GLB-T66, DP0 (7.1): a kill before the COMMIT of TX0 leaves the epoch as it was; one after it leaves the new
        epoch; either way the kernel has released the lock, so the next start takes the file and fences again."""
        s = self.start()  # a clean start and stop: the epoch to compare with
        settled = self.epoch()
        s.close()
        self.crash_at("tx0.before_commit")
        self.assertEqual(self.epoch(), settled)  # TX0 rolled back with the process
        s = self.start()
        self.assertEqual((s.state, s.ready, self.epoch()), ("serving", True, settled + 1), s.reason)
        s.close()
        self.crash_at("after_tx0")
        self.assertEqual(self.epoch(), settled + 2)  # TX0 of the killed start did commit
        s = self.start()
        self.assertEqual((s.state, s.ready, self.epoch()), ("serving", True, settled + 3), s.reason)

    def test_sigkill_at_dp3_a_read_outcome(self) -> None:
        """GLB-T66, DP3 (7.1): a kill before the COMMIT of TX3 leaves no record and no usage; one after it leaves the
        record (the response may be lost). No open row either way: a read has none."""
        self.crash_at("tx3.before_commit")
        s = self.start()
        self.assertEqual((self.rows("SELECT * FROM records"), self.usage(), s.ready), ([], {}, True), s.reason)
        s.close()
        self.crash_at("tx3.after_commit")
        s = self.start()
        self.assertTrue(s.ready, s.reason)
        (record,) = self.rows("SELECT seq, phase, audit_id, tenant_id, audit_class FROM records")
        self.assertEqual(record, {"seq": 1, "phase": "outcome", "audit_id": "r1", "tenant_id": "t1",
                                  "audit_class": "write_through"})
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])

    def test_sigkill_at_dp2_after_the_commit_of_a_write_outcome(self) -> None:
        """GLB-T66, DP2 (7.1), the side `test_crash_before_outcome_commit_recovered_as_unknown` (main) does not kill at:
        a kill after the COMMIT of TX2 leaves the real outcome (status 200) and no open row, and the next start closes
        nothing a second time. (The response may be lost; the outcome waits for the store, R3-1.)"""
        self.crash_at("tx2.after_commit")
        s = self.start()
        self.assertTrue(s.ready, s.reason)
        records = [(r["audit_id"], r["phase"], json.loads(r["body"]).get("status"))
                   for r in self.rows("SELECT audit_id, phase, body FROM records ORDER BY seq")]
        self.assertEqual(records, [("c2", "intent", None), ("c2", "outcome", 200)])  # not `unknown_after_restart`
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
        s.close()
        s = self.start()  # and a start after that finds nothing to close
        self.assertEqual(len(self.rows("SELECT * FROM records")), 2)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])

    def test_sigkill_at_dp6_before_the_commit_of_a_recovery_close(self) -> None:
        """GLB-T66, DP6 (7.1), the side `test_crash_during_recovery_resumes_without_double_close` (main) does not kill
        at: a kill before the COMMIT of the first TX6 leaves both rows open and no outcome; the next start closes each
        once as `unknown_after_restart`, and a later start closes nothing again."""
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.write_intent("a2", "t1", FIELDS)
        s.close()
        self.crash_at("tx6.before_commit")
        self.assertEqual(sorted(r["audit_id"] for r in self.rows("SELECT audit_id FROM open_intents")), ["a1", "a2"])
        self.assertEqual(self.rows("SELECT * FROM records WHERE phase = 'outcome'"), [])
        for run in range(2):  # the second start has nothing left to close
            s = self.start()
            self.assertTrue(s.ready, s.reason)
            closed = [(r["audit_id"], json.loads(r["body"])["reason"])
                      for r in self.rows("SELECT audit_id, body FROM records WHERE phase = 'outcome' ORDER BY seq")]
            self.assertEqual(closed, [("a1", "unknown_after_restart"), ("a2", "unknown_after_restart")], run)
            self.assertEqual(self.rows("SELECT * FROM open_intents"), [])
            s.close()


class PreauthUsageBoundTests(step5.Case):
    """GLB-T89 (section 2, F9): `usage` of `preauth` has no `write_through` class, and a row that reaches 0 is deleted,
    so it holds at most 3 x (provisioned tenants + 2) rows: the classes `ordinary`, `security` and `band`, for each
    provisioned tenant, for `''` (platform, or a host that names no provisioned tenant) and for the totals `'*'`.
    This is the spool's half. The caller must pass `''` for a host that names no provisioned tenant: the spool checks
    only the shape of the id, so a requester-chosen host that fits `TENANT_ID_PATTERN` would add its own rows. That is
    the wiring's duty and README condition 3 says so."""

    CLASSES = {"ordinary", "security", "band"}
    FIELDS = {"route": "/x", "method": "GET", "param_count": 0}

    n = 0  # ids and peers are never used twice in one test

    def fill(self, s, tenants: list[str], per_tenant: int = 3, security: bool = True) -> int:
        for tenant in tenants:
            for _ in range(per_tenant):
                self.n += 1
                n = self.n
                self.assertIs(s.buffer_record(f"o{n}", tenant, self.FIELDS, {"status": 401}), True)
            self.n += 1
            if security:
                s.write_security_refusal(f"s{self.n}", tenant, "caller_mismatch", {"reason": "x"},
                                         peer=f"10.0.0.{self.n}")
            s.write_aggregate(tenant, TS, TS, {})
        s.flush_batch()
        return self.n

    def test_usage_rows_stay_within_three_times_tenants_plus_two(self) -> None:
        self.db = base.os.path.join(self.dir, "spool-preauth.db")
        s = self.forwarding(stream="preauth")
        provisioned = [f"t{i}" for i in range(1, 6)]
        self.fill(s, ["", *provisioned])
        usage = self.rows("SELECT tenant_id, audit_class FROM usage")
        self.assertEqual({r["audit_class"] for r in usage}, self.CLASSES)  # never `write_through`
        self.assertEqual(len(usage), 3 * (len(provisioned) + 2))  # the bound is reached, and not passed
        self.assertEqual({r["tenant_id"] for r in usage}, {"", "*", *provisioned})
        # Many more requests of hosts that name no provisioned tenant (`''`) add no row.
        self.fill(s, [""] * 20, security=False)
        self.assertEqual(len(self.rows("SELECT * FROM usage")), 3 * (len(provisioned) + 2))
        # `preauth` has no open rows, so no class carries the 2-unit cost of one.
        with self.assertRaises(RecordRefused):
            s.write_intent("a", "t1", FIELDS)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])

    def test_a_row_that_reaches_zero_is_deleted(self) -> None:
        self.db = base.os.path.join(self.dir, "spool-preauth.db")
        s = self.forwarding(stream="preauth")
        self.fill(s, ["", "t1", "t2"])
        head = self.rows("SELECT max(seq) AS m FROM records")[0]["m"]
        self.assertEqual(s.apply_ack("preauth", head, head, 1, []), head)  # rows of these classes need no receipt
        self.assertEqual((self.rows("SELECT * FROM records"), self.usage()), ([], {}))


def _rows(path: str, sql: str) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


class LocalVolumeFailureTests(signin.Case):
    """GLB-T92 (4.4, 7.3, 7.4, A2), the spool's half: a `tenant` file that is `failed_closed` or `corrupt`, with the
    store up or down, is not `ready`, and every new request that reaches the spool (sign-in, read, ordinary,
    write-through) is refused with `SpoolNotServing`, so no handler is called after it; a store mismatch does not do
    this: the file
    stays `ready` and sign-in and ordinary requests are served (T97 has the key case). Not shown here, and not a spool
    duty: the wiring's refusal of requests that never reach the spool, such as an ordinary one of `preauth` (README
    condition 7)."""

    def clear(self) -> None:
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))

    def damaged(self, how: str) -> None:
        s = self.start()
        s.write_intent("a1", "t1", FIELDS)
        s.write_outcome("a1", OK)
        s.close()
        if how == "failed_closed":
            self.raw().execute("UPDATE records SET chain = zeroblob(32)")
            return
        for name in os.listdir(self.dir):
            if name.endswith(("-wal", "-shm")):
                os.remove(os.path.join(self.dir, name))
        with open(self.db, "r+b") as f:
            f.write(b"not a sqlite file at all" * 4)

    def test_a_failed_or_corrupt_tenant_file_refuses_every_request(self) -> None:
        for how in ("failed_closed", "corrupt"):
            for answers in (True, False):
                with self.subTest(file=how, store="up" if answers else "down"):
                    self.clear()
                    self.damaged(how)
                    tenant = self.start(store=step4.FakeAuditStore(down=not answers))
                    p = self.preauth(tenant_file=tenant, store=step4.FakeAuditStore())
                    self.assertEqual((tenant.state, tenant.ready), (how, False))
                    calls = {
                        "sign-in": lambda: self.signin(p),
                        "read": lambda: tenant.begin_read("r1", "t1"),
                        "read outcome": lambda: tenant.write_read_outcome("r2", "t1", FIELDS, OK),
                        "ordinary": lambda: tenant.buffer_record("o1", "t1", signin.slice2a.ROUTE, {"status": 200}),
                        "write-through": lambda: tenant.write_intent("w1", "t1", FIELDS),
                    }
                    for name, call in calls.items():
                        with self.subTest(request=name), self.assertRaises(SpoolNotServing):
                            call()
                    self.assertEqual(self.counts(p)["instance_not_ready"], 1)  # the sign-in, counted
                    tenant.close()
                    p.close()

    def test_a_store_mismatch_leaves_the_file_ready_and_serves_signin_and_ordinary_requests(self) -> None:
        tenant = self.start(store=step4.FakeAuditStore(step4.at(0, step4.ZERO, 9, step4.OTHER)))
        p = self.preauth(tenant_file=tenant, store=step4.FakeAuditStore())
        self.assertEqual((tenant.state, tenant.ready, tenant.writes_ready, tenant.stop_reasons()),
                         ("serving", True, False, ("store_mismatch",)))
        self.assertIs(self.signin(p), True)  # a request after the mismatch is served
        self.assertIs(tenant.buffer_record("o1", "t1", signin.slice2a.ROUTE, {"status": 200}), True)
        with self.assertRaises(AdmissionRefused):  # only write-through stops (4.8)
            tenant.write_intent("w1", "t1", FIELDS)
        self.assertEqual(self.rows("SELECT * FROM open_intents"), [])


class SecurityRefusalTests(step4.Case):
    """GLB-T99 (3, 4.1, 4.6, 6.8), the spool's half: each code of `SECURITY_REFUSALS` commits one TX12 `security`
    record before `send` is called, in the `tenant` file (verified caller) and in `preauth` (not verified), with the
    store up, down or answering a mismatch; the other tenant a token or payload names is in `body` only; nothing is
    buffered; with the key missing the refusal is sent with its own code and counted. Elsewhere: the SIGKILL before and
    after the COMMIT is DP12 of `test_sigkill_around_tx12_and_tx4` (slice2b3); "never buffered" for each code is in
    `test_records_that_tx9_could_not_write_are_refused_at_once` (slice2b2); their counts go to the platform
    aggregate only, `test_one_aggregate_per_tenant_and_security_only_for_the_platform` (slice2b3); routing to the
    platform stream is `test_security_and_platform_rows_never_go_to_a_tenant` (slice4), through the 7.4 drain only.
    Not shown: routing in normal forwarding (PLT-032's). The four codes of the set, `cross_tenant_refused` among them
    (Q-911 (a), its own tests in last_rules), are tried
    with `named_tenant_id` set, which is how a cross-tenant token or payload is recorded."""

    @staticmethod
    def stores(stream: str) -> dict:
        return {"up": step4.FakeAuditStore(), "down": step4.FakeAuditStore(down=True),
                "mismatch": step4.FakeAuditStore(step4.at(0, step4.ZERO, 9, step4.OTHER, stream=stream))}

    def test_each_code_commits_before_it_is_sent_in_either_file_whatever_the_store_says(self) -> None:
        self.assertEqual(constants.SECURITY_REFUSALS,
                         {"caller_mismatch", "tenant_in_payload", "cross_tenant_refused", "region_policy_refused"})
        for stream in ("tenant", "preauth"):
            path = os.path.join(self.dir, f"spool-{stream}.db")
            for kind, fake in self.stores(stream).items():
                for code in sorted(constants.SECURITY_REFUSALS):
                    with self.subTest(stream=stream, store=kind, code=code):
                        self.clear()
                        s = self.start(store=fake) if stream == "tenant" else self.preauth(store=fake)
                        if kind == "mismatch":  # the refusal commits although write-through is stopped
                            self.assertEqual((s.ready, s.writes_ready, s.stop_reasons()),
                                             (True, False, ("store_mismatch",)))
                        seen: list = []
                        recorded = s.record_security_refusal(
                            "a1", "t1", code, {"reason": "x", "named_tenant_id": "t2"},
                            lambda c: seen.append((c, _rows(path, "SELECT count(*) FROM records")[0][0])),
                            peer="10.0.0.1")
                        self.assertEqual((recorded, seen), (True, [(code, 1)]))  # the row was there when it was sent
                        ((phase, audit_class, tenant_id, body),) = _rows(
                            path, "SELECT phase, audit_class, tenant_id, body FROM records")
                        self.assertEqual((phase, audit_class, tenant_id), ("outcome", "security", "t1"))
                        body = json.loads(body)
                        self.assertEqual((body["error_code"], body["named_tenant_id"]), (code, "t2"))
                        self.assertEqual(len(s._ledger.buffer), 0)  # never buffered
                        self.assertEqual(s.refusal_counts(), {})
                        s.close()

    def test_with_the_key_missing_the_refusal_is_sent_with_its_own_code_and_counted(self) -> None:
        self.start().close()
        s = self.start(base.FakeKeys(unloadable=("k1",)))
        sent: list = []
        self.assertIs(s.record_security_refusal("a1", "t1", "caller_mismatch", {"token_id": "k"}, sent.append), False)
        self.assertEqual((sent, s.refusal_counts()[("t1", "S", "key_missing")], len(s._ledger.buffer)),
                         (["caller_mismatch"], 1, 0))
        self.assertEqual(self.rows("SELECT * FROM records"), [])


class OutageReserveTests(outage.Case):
    """GLB-T96, the part no other test has (5.1 worked example): with the store down nothing is pruned. The other
    cases of the example are in other files: A's last 6,553 and 2,047 writes (slice2b,
    `test_worked_example_last_writes_of_one_tenant`), the stops at 47,473 ordinary units and at A's 13,107 (slice2b2,
    `test_limits_at_each_boundary`), the 9,011 of a read on a write-through route (slice2b,
    `test_write_intent_and_read_outcome_at_each_boundary`). Here: with ordinary records at their limit (47,473
    units), write-through still commits 8,191 writes (the first holds 3 units, a finished one 2; `R_wt` is 16,384)
    and no ordinary request raises. The 16,380 units held before the last write are seeded, as in those tests."""

    def test_write_through_keeps_8191_writes_when_ordinary_records_are_at_their_limit(self) -> None:
        s = self.start()
        # Two tenants hold 2 x 8,190 units, each under its share of 13,107; a third is the 8,191st writer.
        self.fill(s, ("*", "ordinary", 47_473), ("t1", "write_through", 8_190), ("t2", "write_through", 8_190),
                  ("*", "write_through", 16_380))
        self.counted(s, "file_limit")  # an ordinary request is served and counted, never raised (4.1)
        s.write_intent("last", "t3", FIELDS)
        self.assertEqual(self.usage()[("t3", "write_through")], 3)  # an open write holds 3 units
        s.write_outcome("last", OK)
        self.assertEqual(self.usage()[("t3", "write_through")], 2)  # a finished one holds 2
        self.refused(s, "W", "file_limit", lambda: s.write_intent("over", "t3", FIELDS), "t3")
        self.counted(s, "file_limit")


class DefaultsTableTests(unittest.TestCase):
    """The table "Defaults today (all provisional)" of the package README, against constants.py."""

    # Formats, not limits: not in the table.
    NOT_LIMITS = frozenset({"SCHEMA_VERSION", "CHAIN_BYTES"})

    @staticmethod
    def numeric(value) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return True
        if isinstance(value, (tuple, list, set, frozenset)):  # a list or a set is a limit as well (review of #1172, L3)
            return bool(value) and all(DefaultsTableTests.numeric(v) for v in value)
        if isinstance(value, dict):
            return bool(value) and all(DefaultsTableTests.numeric(v) for v in value.values())
        return False

    def table(self) -> dict[str, tuple[object, str]]:
        text = README.read_text(encoding="utf-8")
        self.assertIn("## Defaults today (all provisional)", text)
        section = text.split("## Defaults today (all provisional)", 1)[1]
        rows: dict[str, tuple[object, str]] = {}
        for line in section.splitlines():
            m = re.fullmatch(r"\| `([A-Z_]+(?:\['[a-z_]+'\])?)` \| `(.+)` \| ([^|]+) \| ([^|]+) \|", line)
            if m:
                name, value, _unit, spec = m.groups()
                self.assertNotIn(name, rows, f"{name} twice")
                rows[name] = (ast.literal_eval(value), spec.strip())
        return rows

    @staticmethod
    def actual(name: str):
        m = re.fullmatch(r"PRAGMAS\['([a-z_]+)'\]", name)
        if m:
            return {key: expected for key, _set, expected in constants.PRAGMAS}[m.group(1)]
        return getattr(constants, name)

    def test_every_row_equals_its_constant(self) -> None:
        rows = self.table()
        self.assertGreater(len(rows), 60)
        for name, (value, spec) in rows.items():
            with self.subTest(constant=name):
                self.assertEqual(value, self.actual(name))
                self.assertRegex(spec, r"^(only in code|\d(\.\d)?(, \d(\.\d)?)*)$")

    def test_every_numeric_constant_has_a_row(self) -> None:
        rows = self.table()
        numeric = {n for n, v in vars(constants).items()
                   if n.isupper() and n not in self.NOT_LIMITS and self.numeric(v)}
        self.assertEqual(sorted(numeric - set(rows)), [], "a limit of constants.py is missing from the README table")
        self.assertEqual(sorted(n for n in rows if not n.startswith("PRAGMAS[")
                                and n not in numeric), [], "a row names a constant that is not a limit")
        for key in ("busy_timeout", "journal_size_limit", "wal_autocheckpoint"):
            self.assertIn(f"PRAGMAS['{key}']", rows)

    SPEC = README.parents[3] / "docs" / "specs" / "gateway-audit-spool.md"
    UNITS = {"aggregates", "bytes", "bytes, by field", "bytes, by path", "characters", "HTTP status", "ids",
             "ids per file", "ms", "ns", "pages", "records", "requests per tenant", "rows", "s", "seq", "sources",
             "tries", "units", "version", "writes per instance"}
    SUFFIX_UNITS = (("_BYTES", "bytes"), ("_SECONDS", "s"), ("_NS", "ns"), ("_MS", "ms"))

    def test_units_and_spec_sections_are_real(self) -> None:
        """The unit and section columns (review of #1172, nit): a unit is one the table knows, and agrees with the
        suffix of its constant's name; a section is a numbered heading or numbered item (6.1 to 6.8) of the spec."""
        text = README.read_text(encoding="utf-8").split("## Defaults today (all provisional)", 1)[1]
        text = text.split("### Limits outside", 1)[0]
        headings = set(re.findall(r"^(?:#{2,3} |)(\d+(?:\.\d+)?)[. ]", self.SPEC.read_text(encoding="utf-8"), re.M))
        self.assertGreater(len(headings), 20)
        seen = 0
        for line in text.splitlines():
            m = re.fullmatch(r"\| `([A-Z_]+(?:\['[a-z_]+'\])?)` \| `.+` \| ([^|]+) \| ([^|]+) \|", line)
            if not m:
                continue
            seen += 1
            name, unit, spec = m.group(1), m.group(2).strip(), m.group(3).strip()
            with self.subTest(constant=name):
                self.assertIn(unit, self.UNITS)
                for suffix, expected in self.SUFFIX_UNITS:
                    if name.endswith(suffix):
                        self.assertTrue(unit == expected or unit.startswith(expected + ","), f"{name}: {unit}")
                if spec != "only in code":
                    for number in spec.split(", "):
                        self.assertIn(number, headings)
        self.assertGreater(seen, 60)

    def test_the_memory_limit_is_said_to_be_unset(self) -> None:
        text = README.read_text(encoding="utf-8")
        self.assertIn("The memory limit of the gateway is not set yet", text)
        for number in ("5.5 s", "600 MiB", "7.0 s", "1.43 GiB"):  # the numbers of #1145
            self.assertIn(number, text.split("## Defaults today", 1)[1])


class OutsideConstantsTableTests(unittest.TestCase):
    """The table "Limits outside constants.py" of the package README: each value is read from the code, not copied."""

    HEADING = "### Limits outside `constants.py` (all provisional)"

    @staticmethod
    def longest_match(pattern: str) -> int:
        """The longest run of `a` that the pattern fully matches (the first character of each pattern accepts it)."""
        n = 0
        while n < 10_000 and re.fullmatch(pattern, "a" * (n + 1)):
            n += 1
        return n

    @staticmethod
    def schema_body_limit() -> int:
        ddl = "\n".join(schema.SPOOL_DDL) + schema.LATE_DDL
        found = re.findall(r"length\((body|intent_body)\) BETWEEN 2 AND (\d+)", ddl)
        assert sorted(column for column, _ in found) == ["body", "body", "intent_body"], found
        limits = {int(limit) for _, limit in found}
        assert len(limits) == 1, found  # the three checks must agree
        return limits.pop()

    @staticmethod
    def peer_group_bits() -> int:
        """How many of the 128 bits of an IPv6 address change the group `peer_group` gives (measured, one bit at a
        time); the group's own suffix must say the same."""
        base = ipaddress.IPv6Address("2001:db8:1:2:3:4:5:6")
        group = security.peer_group(str(base))
        changed = sum(security.peer_group(str(ipaddress.IPv6Address(int(base) ^ (1 << bit)))) != group
                      for bit in range(128))
        assert group.endswith(f"/{changed}"), (group, changed)
        return changed

    def readers(self) -> dict:
        return {
            "schema CHECK body": self.schema_body_limit,
            "file_guard.MARKER_MAX_BYTES": lambda: file_guard.MARKER_MAX_BYTES,
            "file_guard.WAL_WALK_MAX_BYTES": lambda: file_guard.WAL_WALK_MAX_BYTES,
            "recovery.SEQ_LIMIT": lambda: recovery.SEQ_LIMIT,
            "TENANT_ID_PATTERN length": lambda: self.longest_match(constants.TENANT_ID_PATTERN),
            "STAFF_SUBJECT_PATTERN length": lambda: self.longest_match(constants.STAFF_SUBJECT_PATTERN),
            "security.peer_group prefix": self.peer_group_bits,
        }

    def table(self) -> dict[str, tuple[object, str]]:
        text = README.read_text(encoding="utf-8")
        self.assertIn(self.HEADING, text)
        section = text.split(self.HEADING, 1)[1].split("**The memory limit", 1)[0]
        rows: dict[str, tuple[object, str]] = {}
        for line in section.splitlines():
            m = re.fullmatch(r"\| `([^`]+)` \| `(.+?)` \| ([^|]+) \| ([^|]+) \| ([^|]+) \|", line)
            if m:
                name, value, _unit, _place, spec = m.groups()
                self.assertNotIn(name, rows, f"{name} twice")
                rows[name] = (ast.literal_eval(value), spec.strip())
        return rows

    def test_every_row_equals_the_value_in_the_code(self) -> None:
        rows, readers = self.table(), self.readers()
        self.assertEqual(sorted(rows), sorted(readers), "a row without a reader, or a reader without a row")
        for name, (value, spec) in rows.items():
            with self.subTest(limit=name):
                self.assertEqual(value, readers[name]())
                self.assertRegex(spec, r"^(only in code|\d(\.\d)?(, \d(\.\d)?)*)$")

    def test_the_two_copies_of_the_wal_bound_and_the_marker_bound_agree_with_their_sources(self) -> None:
        """The README says `WAL_WALK_MAX_BYTES` is `journal_size_limit`, and that `destroy.py` imports the marker
        bound: if the code stops saying so, so must the README."""
        self.assertEqual(file_guard.WAL_WALK_MAX_BYTES, {k: e for k, _s, e in constants.PRAGMAS}["journal_size_limit"])
        from gateway.spool import destroy
        self.assertEqual(destroy._MARKER_MAX_BYTES, file_guard.MARKER_MAX_BYTES)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child_main(sys.argv[2], sys.argv[3])
    else:
        unittest.main()
