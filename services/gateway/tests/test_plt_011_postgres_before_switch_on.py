"""PLT-011 part 5 on PostgreSQL (migration 0009): what holds before a gateway starts the budget housekeeper.

The sweep and the releases this process keeps: each release's own count of held-back sweeps (a release kept later
starts at 0, a database that is out or takes no writes counts nothing, sweeps that overlap count once); the
administrator steps refuse a
"who" or "why" that only looks filled in; the settle step's order of tenants; the administrator step's answers by the
state of the hold; the alarm for a charge the store refused; migration 0009 and gateways of version 8 and 9. Without a
server every test is skipped; with REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_budget_store import _regional, _regional_meter, _transport  # noqa: E402
from test_plt_011_postgres_late_release import CONFIG, LAYERS, WRITE_OFF, Case, spent  # noqa: E402
from test_plt_011_postgres_release import due_row, rows  # noqa: E402
from gateway import BudgetStoreUnavailable, Spend  # noqa: E402
from gateway.budget_store import UnsettledCharge, new_op_id  # noqa: E402
from gateway.housekeeper import BudgetHousekeeper, HousekeeperConfig  # noqa: E402

BLANKS = {"empty": "", "spaces": "   ", "tab": "\t", "newline": "\n", "return": "\r\n", "no-break space": "\u00a0",
          "narrow no-break space": "\u202f", "ideographic space": "\u3000", "zero-width space": "\u200b",
          "zero-width joiner": "\u200d", "zero-width non-joiner": "\u200c", "word joiner": "\u2060",
          "byte order mark": "\ufeff", "soft hyphen": "\u00ad", "direction mark": "\u200f",
          "Hangul filler": "\u3164", "braille blank": "\u2800", "control": "\u0001\u001f", "delete": "\u007f",
          "next line": "\u0085", "C1 control": "\u009b", "unassigned ignorable": "\ufff0",
          "shorthand format": "\U0001bca0", "tag": "\U000e0001", "mixed": " \t\u00a0\u200b\n",
          "variation selector": "\ufe00\ufe0f", "grapheme joiner": "\u034f", "Hangul choseong filler": "\u115f",
          "Hangul jungseong filler": "\u1160", "musical format": "\U0001d173\U0001d17a",
          "interlinear annotation": "\ufff9\ufffa\ufffb", "Egyptian format": "\U00013430\U0001343f",
          "combining mark": "\u0301", "Arabic mark": "\u064e", "marks only": " \u0300\u036f\u064b\u0670\u05b0 ",
          "enclosing mark": "\u20dd", "half mark": "\ufe20", "marks and blanks": "\u1ab0\u1dc0\u200b\u20d0"}
# Real names and reasons the administrator steps take, with marks on letters and digits.
FILLED = ("\u0633\u0627\u0645\u064a", "\u0633\u064e\u0627\u0645\u0650\u064a", "Jose\u0301", "\u0663",
          "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "a\u0301", "ops \U0001f44d", "Jos\u00e9",
          "\u05e9\u05dc\u05d5\u05dd", "\u05e9\u05b8\u05c1\u05dc\u05d5\u05b9\u05dd", "\u5c71\u7530",
          "\u4f50\u85e4 \u82b1\u5b50")
# Each range and single code point of the blank test that is not a Hebrew or Arabic mark, as 0009 lists them.
LISTED = ((0x0001, 0x0020), (0x007F, 0x00A0), (0x00AD, 0x00AD), (0x061C, 0x061C), (0x115F, 0x1160), (0x1680, 0x1680),
          (0x17B4, 0x17B5), (0x180B, 0x180F), (0x2000, 0x200F), (0x2028, 0x202F), (0x205F, 0x206F), (0x2800, 0x2800),
          (0x3000, 0x3000), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB),
          (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0x13430, 0x1343F), (0xE0000, 0xE0FFF), (0x0300, 0x036F),
          (0x0483, 0x0489), (0x1AB0, 0x1AFF), (0x1DC0, 0x1DFF), (0x20D0, 0x20FF), (0xFE20, 0xFE2F))
# Every Hebrew and Arabic mark of Unicode 15.0 (general category Mn or Me), as 0009 lists them.
MARKS = ((0x0591, 0x05BD), (0x05BF, 0x05BF), (0x05C1, 0x05C2), (0x05C4, 0x05C5), (0x05C7, 0x05C7), (0x0610, 0x061A),
         (0x064B, 0x065F), (0x0670, 0x0670), (0x06D6, 0x06DC), (0x06DF, 0x06E4), (0x06E7, 0x06E8), (0x06EA, 0x06ED),
         (0x0898, 0x089F), (0x08CA, 0x08E1), (0x08E3, 0x08FF), (0xFB1E, 0xFB1E), (0x10EFD, 0x10EFF))
# The Hebrew and Arabic blocks: no letter or digit in them is blank.
HEBREW_ARABIC = ((0x0590, 0x05FF), (0x0600, 0x06FF), (0x0750, 0x077F), (0x0870, 0x089F), (0x08A0, 0x08FF),
                 (0xFB1D, 0xFB4F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF), (0x10EC0, 0x10EFF), (0x1EE00, 0x1EEFF))


def db() -> pg.Database:
    return base.DB


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


class KeptReleaseWaitTests(Case):
    """Which sweeps a kept release holds back, and which of them count against the three."""

    def keep(self, store, ops: list[str], ttl_s: float = 600) -> list:
        holds = [self.sent(store, cost=10, ttl_s=ttl_s) for _ in ops]
        for op, hold in zip(ops, holds):
            store._releases[op] = ("t_a", hold.hold_id)
        return holds

    def writes(self, store, fail: set | None = None, delay_s: float = 0.0, state: str | None = None):
        """record_release takes `delay_s`; for the ids in `fail` it then fails, as a write that timed out (no SQLSTATE)
        or with `state`."""
        real = store._db.call

        def call(op, sql, args, deadline_s):
            if op == "record_release":
                time.sleep(delay_s)
                if fail is not None and args[1] in fail:
                    error = BudgetStoreUnavailable("budget store unavailable")
                    error.sqlstate = state
                    raise error
            return real(op, sql, args, deadline_s)
        return mock.patch.object(store._db, "call", side_effect=call)

    def held_back(self, store) -> None:
        with self.assertLogs("gateway.budget_postgres", logging.WARNING), self.assertRaises(BudgetStoreUnavailable):
            store.sweep()

    @staticmethod
    def waits(store) -> dict:
        return {op: n for op, (n, _) in store._release_waits.items()}

    def goes_on(self, store) -> tuple:
        with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
            charged = store.sweep()
        self.assertIn("budget sweep goes on with releases still kept", "\n".join(logs.output))
        return charged

    def test_a_kept_release_this_sweep_did_not_try_holds_the_charge_back_when_no_write_failed(self) -> None:
        store = self.open(deadline_s=0.8)
        late, *others = [self.sent(store, cost=10, ttl_s=1200) for _ in range(4)]  # reserved first: a reservation writes
        store._releases["op_r"] = ("t_a", late.hold_id)
        with self.writes(store, {"op_r"}):
            for _ in range(3):  # the third goes on and charges nothing: no hold is past its TTL yet
                try:
                    store.sweep()
                except BudgetStoreUnavailable:
                    pass
        store._releases = {**{f"op_s{i}": ("t_a", h.hold_id) for i, h in enumerate(others)}, **store._releases}
        db().advance(1300)
        with self.writes(store, delay_s=0.3):  # healthy and slow: three are written, the last is never tried
            self.held_back(store)
        self.assertEqual((list(store._releases), spent("t_a"), self.waits(store)),
                         (["op_r"], [0, 0], {"op_r": 0}))
        self.assertEqual(store.sweep(), ())  # written down: its hold ends free
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", late.hold_id),
                         [("released",)])
        self.assertEqual(spent("t_a"), [0, 0])

    def test_a_tenant_reserving_between_sweeps_keeps_no_release_out_of_the_count(self) -> None:
        # #1253 review, Low: the sweep tries two of three per run, and a reservation between the sweeps tries one.
        # The sweep keeps its own turn order, so each release is counted in turn and the sweep goes on.
        store = self.open(deadline_s=0.15)
        ops = [f"op_t{i}" for i in range(3)]
        self.keep(store, ops)
        went_on = 0
        with self.writes(store, set(ops), delay_s=0.1):
            for _ in range(8):
                self.hold(store, layers=LAYERS["t_a"])  # its flush tries the release it tried longest ago
                with self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
                    try:
                        store.sweep()
                    except BudgetStoreUnavailable:
                        pass
                went_on += any("goes on with releases still kept" in line for line in logs.output)
        self.assertGreaterEqual(went_on, 1)
        self.assertEqual(sorted(store._releases), ops)  # still kept and retried

    def test_a_reservations_failed_try_leaves_the_sweeps_turn_as_it_was(self) -> None:
        store = self.open(deadline_s=0.15)
        self.keep(store, ["op_a", "op_b", "op_c"])
        with self.writes(store, {"op_a", "op_b", "op_c"}, delay_s=0.1):
            self.hold(store, layers=LAYERS["t_a"])  # its flush tries op_a, which fails
            self.assertEqual(list(store._release_tried_on_call), ["op_a"])
            with self.assertLogs("gateway.budget_postgres", logging.WARNING):
                try:
                    store.sweep()  # time for two tries: the sweep's own turn still starts at op_a
                except BudgetStoreUnavailable:
                    pass
        self.assertEqual(sorted(store._release_tried), ["op_a", "op_b"])

    def test_a_backlog_where_nothing_is_written_goes_on_once_each_release_failed_in_three_sweeps(self) -> None:
        store = self.open(deadline_s=0.5)
        crash = self.sent(store, cost=7)
        holds = self.keep(store, [f"op_b{i}" for i in range(6)])
        db().advance(700)
        with self.writes(store, {f"op_b{i}" for i in range(6)}, delay_s=0.3):  # two tried per sweep, both time out
            for _ in range(3):
                self.held_back(store)
            self.assertEqual((self.waits(store), spent("t_a")), ({f"op_b{i}": 1 for i in range(6)}, [0, 0]))
            for _ in range(5):
                self.held_back(store)
            self.assertEqual(spent("t_a"), [0, 0])
            with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
                charged = store.sweep()
        self.assertEqual(set(charged), {crash.hold_id} | {h.hold_id for h in holds})
        self.assertIn("goes on with releases still kept in this process: region=r1 kept=6", "\n".join(logs.output))
        self.assertEqual(len(store._releases), 6)  # still kept and retried

    def test_a_sweep_that_wrote_some_and_did_not_try_the_rest_counts_only_the_release_whose_write_failed(self) -> None:
        store = self.open(deadline_s=0.8)
        self.keep(store, ["op_f", "op_w1", "op_w2", "op_u"])
        db().advance(700)
        with self.writes(store, {"op_f"}, delay_s=0.3):
            self.held_back(store)
        self.assertEqual(self.waits(store), {"op_f": 1})
        self.assertEqual(sorted(store._releases), ["op_f", "op_u"])

    def test_a_count_starts_again_after_a_sweep_went_on(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        with self.writes(store, {"op_x"}):
            for _ in range(2):
                self.held_back(store)
            with self.assertLogs("gateway.budget_postgres", logging.ERROR):
                store.sweep()
            self.held_back(store)  # a new count: the next one holds back again
        self.assertEqual(self.waits(store), {"op_x": 1})

    def test_a_release_kept_after_another_was_written_by_a_reservation_starts_at_its_own_zero(self) -> None:
        store = self.open()
        later = self.sent(store)  # reserved first: a reservation writes
        self.keep(store, ["op_a"])
        with self.writes(store, {"op_a"}):
            for _ in range(2):
                self.held_back(store)
        self.hold(store, layers=LAYERS["t_a"])  # the tenant's next reservation writes op_a down
        self.assertEqual((store._releases, store._release_waits), ({}, {}))
        store._releases["op_b"] = ("t_a", later.hold_id)
        db().advance(700)
        with self.writes(store, {"op_b"}):
            for _ in range(2):
                self.held_back(store)
            self.assertEqual((self.waits(store), spent("t_a")), ({"op_b": 2}, [0, 0]))
            self.assertIn(later.hold_id, self.goes_on(store))
        self.assertEqual(spent("t_a"), [10, 1])  # only op_b's hold: op_a's was released

    def test_a_release_kept_after_another_was_dropped_for_its_content_starts_at_its_own_zero(self) -> None:
        from gateway.budget_postgres import _Refused

        store = self.open()
        later = self.sent(store)
        self.keep(store, ["op_a"])
        with self.writes(store, {"op_a"}):
            for _ in range(2):
                self.held_back(store)
        store._releases["op_b"] = ("t_a", later.hold_id)
        db().advance(700)
        real = store._db.call

        def call(op, sql, args, deadline_s):
            if op == "record_release" and args[1] == "op_a":
                raise _Refused("refused")
            if op == "record_release" and args[1] == "op_b":
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        with mock.patch.object(store._db, "call", side_effect=call):
            with self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                    self.assertRaises(BudgetStoreUnavailable):
                store.sweep()  # op_a dropped, op_b fails: its first
        self.assertEqual((list(store._releases), self.waits(store), spent("t_a")), (["op_b"], {"op_b": 1}, [0, 0]))

    def test_a_release_kept_later_holds_the_sweep_back_while_an_earlier_one_reaches_three(self) -> None:
        store = self.open()
        later = self.sent(store)
        self.keep(store, ["op_a"])
        with self.writes(store, {"op_a", "op_b"}):
            for _ in range(2):
                self.held_back(store)
            store._releases["op_b"] = ("t_a", later.hold_id)
            db().advance(700)
            self.held_back(store)
            self.assertEqual((self.waits(store), spent("t_a")), ({"op_a": 3, "op_b": 1}, [0, 0]))
            self.held_back(store)
            self.assertEqual(len(self.goes_on(store)), 2)  # each has three of its own: both holds past their TTL

    def test_a_release_kept_while_the_database_is_asked_holds_the_sweep_back(self) -> None:
        store = self.open()
        later = self.sent(store)
        self.keep(store, ["op_a"])
        db().advance(700)
        real = store._takes_writes

        def probe():
            store._releases["op_b"] = ("t_a", later.hold_id)  # kept by another thread while the sweep asks
            return real()
        with self.writes(store, {"op_a"}):
            for _ in range(2):
                self.held_back(store)
            with mock.patch.object(store, "_takes_writes", side_effect=probe):
                self.held_back(store)
        self.assertEqual((self.waits(store), spent("t_a")), ({"op_a": 3}, [0, 0]))

    def test_a_release_with_three_of_its_own_goes_on_only_in_a_sweep_that_counts(self) -> None:
        store = self.open()
        later = self.sent(store)
        self.keep(store, ["op_a"])
        db().advance(700)
        with self.writes(store, {"op_a", "op_b"}):
            for _ in range(2):
                self.held_back(store)
            store._releases["op_b"] = ("t_a", later.hold_id)
            self.held_back(store)
        self.assertEqual(self.waits(store), {"op_a": 3, "op_b": 1})
        with self.writes(store, {"op_a"}):
            store._flush_releases("t_a", 5.0, 20, every=True)  # op_b is written down, op_a still fails
        with self.writes(store, {"op_a"}, state="08006"):  # out now: op_a's failure counts nothing
            self.held_back(store)
        self.assertEqual((self.waits(store), spent("t_a")), ({"op_a": 3}, [0, 0]))

    def test_a_release_written_by_another_call_while_the_database_is_asked_gets_no_count(self) -> None:
        store = self.open()
        self.keep(store, ["op_a"])
        real = store._takes_writes

        def probe():
            store._releases.pop("op_a")  # written meanwhile by the tenant's reservation
            return real()
        with self.writes(store, {"op_a"}), mock.patch.object(store, "_takes_writes", side_effect=probe):
            self.assertEqual(store.sweep(), ())
        self.assertEqual(store._release_waits, {})

    def test_sweeps_that_overlap_count_a_release_once(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        db().advance(700)
        real, meet = store._takes_writes, threading.Barrier(3)

        def probe():
            meet.wait(10)  # all three have tried op_x before any of them counts
            return real()
        errors: list = []

        def sweep():
            try:
                store.sweep()
            except BudgetStoreUnavailable as exc:
                errors.append(exc)
        with self.writes(store, {"op_x"}), mock.patch.object(store, "_takes_writes", side_effect=probe), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            threads = [threading.Thread(target=sweep) for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
        self.assertEqual((len(errors), self.waits(store), spent("t_a")), (3, {"op_x": 1}, [0, 0]))
        self.assertNotIn("goes on", "\n".join(logs.output))

    def test_a_sweep_that_keeps_nothing_starts_the_count_again(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        with self.writes(store, {"op_x"}):
            for _ in range(2):
                self.held_back(store)
        self.assertEqual(store.sweep(), ())  # written down: nothing kept
        self.keep(store, ["op_y"])
        with self.writes(store, {"op_y"}):
            for _ in range(2):
                self.held_back(store)  # the count is 1, then 2: never the old 2, then 3
        self.assertEqual(self.waits(store), {"op_y": 2})

    @staticmethod
    def refusing(how: str):
        """Makes the database refuse every write of the gateway's login in one way; returns what undoes it."""
        user = db().login()["user"]
        if how == "read only":
            db().admin(f"ALTER ROLE {user} SET default_transaction_read_only = on", database="postgres")
            return lambda: db().admin(f"ALTER ROLE {user} RESET default_transaction_read_only", database="postgres")
        if how == "no right":
            db().admin("REVOKE EXECUTE ON FUNCTION gateway_budget.record_release FROM gateway_budget_runtime")
            return lambda: db().admin("GRANT EXECUTE ON FUNCTION gateway_budget.record_release TO "
                                      "gateway_budget_runtime")
        # full: every new row is refused as a full disk refuses it
        db().admin("CREATE FUNCTION public.plt011_disk_full() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                   "RAISE EXCEPTION 'disk full' USING ERRCODE = '53100'; END $$; "
                   "CREATE TRIGGER disk_full BEFORE INSERT ON gateway_budget.unsettled "
                   "FOR EACH ROW EXECUTE FUNCTION public.plt011_disk_full()", script=True)
        return lambda: db().admin("DROP TRIGGER disk_full ON gateway_budget.unsettled; "
                                  "DROP FUNCTION public.plt011_disk_full()", script=True)

    def test_a_database_that_takes_no_writes_uses_up_no_wait(self) -> None:
        for how in ("read only", "no right", "full"):
            with self.subTest(how=how):
                db().reset()
                (hold,) = self.keep(self.open(), ["op_k"])
                kept = {"op_k": ("t_a", hold.hold_id)}
                db().advance(700)
                undo = self.refusing(how)
                try:
                    store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)  # new connections see the change
                    store._releases = dict(kept)
                    for _ in range(4):
                        self.held_back(store)
                    self.assertEqual(spent("t_a"), [0, 0])
                    self.assertEqual(store._takes_writes(), how != "read only")
                finally:
                    undo()
                # Writes are back; the same store goes on, on new connections.
                db().admin("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = $1",
                           db().login()["user"], database="postgres")
                with self.writes(store, {"op_k"}):  # one more failure is only the first of three
                    self.held_back(store)
                self.assertEqual(spent("t_a"), [0, 0])
                self.assertEqual(store.sweep(), ())
                self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id),
                                 [("released",)])

    def test_a_write_cut_by_our_clock_keeps_the_code_the_server_gave_before(self) -> None:
        store = self.open(attempt_timeout_s=0.3, deadline_s=0.6)
        (hold,) = self.keep(store, ["op_full"])
        db().advance(700)
        real, tries = store._db._once, []

        async def once(sql, args, full):
            if "record_release" not in sql:
                return await real(sql, args, full)
            first = not any(a is args for a in tries)  # every attempt of one call gets the same arguments
            tries.append(args)
            if first:  # a full disk, which is retried
                error = RuntimeError("full")
                error.sqlstate = "53100"
                raise error
            await asyncio.sleep(10)  # the next attempt is cut by our own clock: no code
        with mock.patch.object(store._db, "_once", once):
            with self.assertRaises(BudgetStoreUnavailable) as caught:
                store._write_release("op_x", "t_a", hold.hold_id, 0.6)
            self.assertEqual(caught.exception.sqlstate, "53100")
            self.assertNotIn("full", str(caught.exception))
            for _ in range(4):
                self.held_back(store)
        self.assertEqual((self.waits(store), spent("t_a")), ({}, [0, 0]))
        self.assertGreater(len(tries), 2 * len({id(a) for a in tries}) - 1)  # each call: the code, then a cut

    def test_the_probe_counts_a_sweep_only_where_the_database_takes_writes(self) -> None:
        store = self.open()
        self.assertTrue(store._takes_writes())
        real = store._db.call
        for answer in ([(False,)], [], [(None,)]):
            with self.subTest(answer=answer), mock.patch.object(
                    store._db, "call", side_effect=lambda op, *a, answer=answer: answer if op == "probe" else real(
                        op, *a)):
                self.assertFalse(store._takes_writes())


    def test_each_code_of_a_database_that_is_out_or_takes_no_writes_counts_nothing_alone(self) -> None:
        for state in ("08006", "25006", "28000", "3D000", "42501", "53100", "57P01", "58030"):
            with self.subTest(state=state):
                db().reset()
                store = self.open()
                self.keep(store, ["op_c"])
                db().advance(700)
                with self.writes(store, {"op_c"}, state=state):
                    for _ in range(4):
                        self.held_back(store)
                self.assertEqual((self.waits(store), spent("t_a")), ({}, [0, 0]))

    def test_a_coded_failure_counts_when_another_write_of_the_same_sweep_went_through(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        with self.writes(store, {"op_x"}, state="58030"):
            for i in range(2):
                self.keep(store, [f"op_ok{i}"])
                self.held_back(store)
                self.assertEqual((sorted(store._releases), self.waits(store)), (["op_x"], {"op_x": i + 1}))
            self.keep(store, ["op_ok2"])
            with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
                store.sweep()
        self.assertIn("goes on with releases still kept in this process: region=r1 kept=1", "\n".join(logs.output))

    def test_a_release_refused_for_its_content_is_no_sign_that_the_database_takes_writes(self) -> None:
        from gateway.budget_postgres import _Refused

        store = self.open()
        real = store._db.call

        def call(op, sql, args, deadline_s):
            if op == "record_release" and args[1] == "op_x":
                error = BudgetStoreUnavailable("budget store unavailable")
                error.sqlstate = "58030"
                raise error
            if op == "record_release" and args[1].startswith("op_bad"):
                raise _Refused("refused")
            return real(op, sql, args, deadline_s)
        self.keep(store, ["op_x"])
        with mock.patch.object(store._db, "call", side_effect=call):
            for i in range(4):
                self.keep(store, [f"op_bad{i}"])
                self.held_back(store)
        self.assertEqual((list(store._releases), self.waits(store)), (["op_x"], {}))

    def test_the_held_back_line_names_the_release_whose_write_failed_and_its_code(self) -> None:
        store = self.open(deadline_s=0.25)
        x, z = self.sent(store), self.sent(store)  # reserved first: a reservation writes
        (u,) = self.keep(store, ["op_u"])
        with self.writes(store, {"op_u"}):
            self.held_back(store)
        store._releases.update({"op_x": ("t_a", x.hold_id), "op_z": ("t_a", z.hold_id)})
        with self.writes(store, {"op_x", "op_z"}, delay_s=0.3, state="58030"), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            with self.assertRaises(BudgetStoreUnavailable):
                store.sweep()  # room for one try: a new one, which fails; the others wait their turn
        self.assertEqual(list(store._releases), ["op_u", "op_z", "op_x"])
        self.assertIn(f"kept=3 tenant=t_a hold={x.hold_id} code=58030 untried=1", "\n".join(logs.output))
        with self.writes(store, {"op_u", "op_x", "op_z"}), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            with self.assertRaises(BudgetStoreUnavailable):
                store.sweep()
        self.assertIn(f"kept=3 tenant=t_a hold={z.hold_id} code=none untried=0", "\n".join(logs.output))

    def test_a_release_never_tried_is_tried_before_one_whose_write_failed(self) -> None:
        store = self.open(deadline_s=0.25)
        new = self.sent(store, cost=10)  # reserved first: a reservation writes
        self.keep(store, ["op_old"])
        with self.writes(store, {"op_old"}):
            self.held_back(store)
        store._releases["op_new"] = ("t_a", new.hold_id)
        with self.writes(store, {"op_old"}, delay_s=0.3):  # room for one try in this sweep
            self.held_back(store)
        self.assertEqual(list(store._releases), ["op_old"])
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", new.hold_id),
                         [("released",)])

    def test_releases_whose_writes_failed_are_tried_longest_ago_first(self) -> None:
        store = self.open(deadline_s=0.25)
        self.keep(store, ["op_1", "op_2", "op_3"])
        order: list = []
        real = store._db.call

        def call(op, sql, args, deadline_s):
            if op == "record_release":
                order.append(args[1])
                time.sleep(0.3)
                error = BudgetStoreUnavailable("budget store unavailable")
                error.sqlstate = "08006"  # out: no sweep counts, each holds back
                raise error
            return real(op, sql, args, deadline_s)
        with mock.patch.object(store._db, "call", side_effect=call):
            for _ in range(6):
                self.held_back(store)
        self.assertEqual(order, ["op_1", "op_2", "op_3", "op_1", "op_2", "op_3"])

    def test_the_count_starts_again_when_the_sweep_that_goes_on_fails(self) -> None:
        store = self.open()
        (hold,) = self.keep(store, ["op_l"])
        db().advance(700)
        real = store._db.call

        def call(op, sql, args, deadline_s):  # a lock on the table: every write waits and is cut by our clock
            if op in ("record_release", "sweep"):
                error = BudgetStoreUnavailable("budget store unavailable")
                error.sqlstate = None
                raise error
            return real(op, sql, args, deadline_s)
        with mock.patch.object(store._db, "call", side_effect=call):
            for _ in range(2):
                self.held_back(store)
            with self.assertLogs("gateway.budget_postgres", logging.ERROR), self.assertRaises(BudgetStoreUnavailable):
                store.sweep()  # the third goes on and its call fails
        self.assertEqual((self.waits(store), spent("t_a")), ({"op_l": 0}, [0, 0]))
        with self.writes(store, {"op_l"}):  # the lock is gone; one write misses once
            self.held_back(store)
        self.assertEqual((self.waits(store), spent("t_a")), ({"op_l": 1}, [0, 0]))
        self.assertEqual(store.sweep(), ())
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id),
                         [("released",)])


class ClaimOwedTests(Case):
    """claim_owed takes its rows once and returns at most the number asked for."""

    def owe(self, ids: list[str]) -> None:
        for owed_id in ids:
            db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, event) VALUES ($1, 'event', 't_a', "
                       "jsonb_build_object('event_id', $2::text, 'tenant_id', 't_a'))", owed_id, f"e_{owed_id}")

    def set_up_owed_table(self) -> None:
        self.addCleanup(db().admin, "ANALYZE gateway_budget.owed")
        self.owe(["first"])
        db().admin("ANALYZE gateway_budget.owed")
        db().admin("DELETE FROM gateway_budget.owed")

    def test_a_claim_returns_at_most_its_limit(self) -> None:
        claim = "SELECT owed_id FROM gateway_budget.claim_owed('r1', $1, $2, interval '60 seconds', $3, false)"
        for rows_now, limit in ((5, 1), (30, 3)):
            with self.subTest(rows=rows_now, limit=limit):
                db().reset()
                self.set_up_owed_table()
                self.owe([f"o{i:02d}" for i in range(rows_now)])
                for tenant in (None, "t_a"):
                    got = [r[0] for r in db().admin(claim, tenant, new_op_id(), limit)]
                    self.assertEqual(len(got), limit, got)
                self.assertEqual(db().admin("SELECT count(*) FROM gateway_budget.owed WHERE claim IS NOT NULL")[0][0],
                                 2 * limit)

    def test_the_stores_delivery_sends_every_item_one_at_a_time(self) -> None:
        self.set_up_owed_table()
        self.owe([f"o{i}" for i in range(6)])
        events: list = []
        store = self.open()
        router = _regional(_regional_meter(events), store, _transport(1, 1))
        with self.assertNoLogs("gateway", logging.ERROR):
            self.assertEqual(router.deliver_owed(store), 6)
        self.assertEqual(sorted(e["event_id"] for e in events), [f"e_o{i}" for i in range(6)])
        self.assertEqual(db().admin("SELECT count(*) FROM gateway_budget.owed")[0][0], 0)


class BlankWhoAndWhyTests(Case):
    def test_the_release_step_refuses_every_who_or_why_that_only_looks_filled_in(self) -> None:
        import asyncpg

        store = self.open()
        op = new_op_id()
        due_row(op, "t_a", self.sent(store).hold_id)
        for name, blank in BLANKS.items():
            for who, why in ((blank, "why"), ("ops", blank)):
                with self.subTest(name=name, who=who == blank), self.assertRaisesRegex(
                        asyncpg.RaiseError, "needs who decided and why"):
                    db().admin(WRITE_OFF, "r1", op, who, why)
        self.assertEqual(rows("SELECT release_due FROM gateway_budget.unsettled WHERE charge_id = $1", op), [(True,)])
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "\u0633\u0627\u0645\u064a", " \u0663 ")[0][0], "released")

    def test_names_and_reasons_with_marks_on_letters_are_taken(self) -> None:
        self.assertEqual([t for t in FILLED if db().admin("SELECT gateway_budget.looks_blank($1)", t)[0][0]], [])
        self.assertEqual([n for n, t in BLANKS.items()
                          if not db().admin("SELECT gateway_budget.looks_blank($1)", t)[0][0]], [])

    @staticmethod
    def not_blank(points: list[int]) -> list[str]:
        return [f"{p:04X}" for (p,) in db().admin("SELECT p FROM unnest($1::int[]) p WHERE NOT "
                                                   "gateway_budget.looks_blank(chr(p)) ORDER BY 1", points)]

    def test_each_end_of_every_listed_range_is_blank(self) -> None:
        self.assertEqual(self.not_blank(sorted({p for r in LISTED for p in r})), [])

    def test_every_hebrew_and_arabic_mark_is_blank_and_no_letter_or_digit_is(self) -> None:
        import unicodedata

        self.assertEqual(self.not_blank([p for a, b in MARKS for p in range(a, b + 1)]), [])
        points = [p for a, b in HEBREW_ARABIC for p in range(a, b + 1)]
        letters = [p for p in points if unicodedata.category(chr(p))[0] in "LN"]
        self.assertEqual(len(self.not_blank(letters)), len(letters))

    def test_the_release_step_checks_the_region_also_for_a_hold_that_is_not_open(self) -> None:
        import asyncpg

        store = self.open()
        hold = self.sent(store)
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        with self.assertRaises(asyncpg.RaiseError):
            db().admin(WRITE_OFF, "r2", op, "ops", "why")
        self.assertEqual(rows("SELECT release_due FROM gateway_budget.unsettled WHERE charge_id = $1", op), [(True,)])

    def test_the_charge_step_refuses_them_too(self) -> None:
        import asyncpg

        store = self.open()
        charge = UnsettledCharge(new_op_id(), "t_a", self.sent(store).hold_id, 30, 2, Spend(10, 1))
        store.record_unsettled(charge)
        sql = "SELECT gateway_budget.write_off($1, $2, $3)"
        for name, blank in BLANKS.items():
            for who, why in ((blank, "why"), ("ops", blank)):
                with self.subTest(name=name, who=who == blank), self.assertRaisesRegex(
                        asyncpg.RaiseError, "needs who decided and why"):
                    db().admin(sql, charge.charge_id, who, why)
        self.assertEqual(db().unsettled("charge_due"), 1)
        self.assertTrue(db().admin(sql, charge.charge_id, "ops", "checked by hand")[0][0])


class SettleOrderTests(Case):
    def test_a_tenant_never_tried_comes_before_one_with_a_tried_and_a_new_row(self) -> None:
        store = self.open()
        hb, ha1, ha2 = self.sent(store, "t_b"), self.sent(store), self.sent(store)  # reserved first: a charge latches
        b, a1, a2 = (UnsettledCharge(new_op_id(), t, h.hold_id, 30, 2, Spend(10, 1))
                     for t, h in (("t_b", hb), ("t_a", ha1), ("t_a", ha2)))
        store.record_unsettled(b)  # the oldest, never tried
        store.record_unsettled(a1)
        db().admin("UPDATE gateway_budget.unsettled SET tried_at = now() WHERE charge_id = $1", a1.charge_id)
        store.record_unsettled(a2)  # new, never tried
        self.assertEqual(db().unsettled("charge_due"), 3)
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 10)"), [("t_b",), ("t_a",)])
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 1)"), [("t_b",)])
        self.assertEqual(store.settle_all(1), ())
        self.assertEqual(db().unsettled(f"charge_due AND charge_id = '{b.charge_id}'"), 0)  # replayed first
        self.assertEqual(db().unsettled("charge_due"), 2)


    def test_tenants_never_tried_go_by_their_oldest_row_then_by_tenant_id(self) -> None:
        insert = ("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                  "est_tokens, late, charge_due, event_due, recorded_at) VALUES ($1, $2, NULL, 1, 1, 1, 1, false, "
                  "true, false, timestamptz '2027-01-01 00:00Z' - make_interval(secs => $3))")
        tied = [f"t_{c}{i}" for c in "zyx" for i in range(9, -1, -1)]
        for tenant, age in [("t_b", 30), ("t_c", 5), ("t_c", 25), ("t_a", 10), ("t_a", 40)] + [(t, 20) for t in tied]:
            db().admin(insert, new_op_id(), tenant, float(age))
        # t_a's oldest row is the oldest of all, then t_b, then t_c by its oldest row; thirty tenants tie after them.
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 100)"),
                         [("t_a",), ("t_b",), ("t_c",)] + [(t,) for t in sorted(tied)])


class WriteOffAnswerTests(Case):
    """The release step's answer by the state of the hold, and what may stop it."""

    def test_a_hold_released_by_another_operation_answers_ended(self) -> None:
        store = self.open()
        hold = self.sent(store)
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "ended")

    def test_an_unsent_hold_past_its_ttl_answers_ended_and_keeps_no_trace(self) -> None:
        store = self.open()
        hold = self.hold(store, layers=LAYERS["t_a"])
        db().advance(700)
        self.assertIn(hold.hold_id, store.sweep())  # ended free, never charged
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "ended")
        self.assertEqual(rows("SELECT charged_at FROM gateway_budget.unsettled WHERE charge_id = $1", op), [(None,)])
        self.assertEqual(spent("t_a"), [0, 0])

    def test_any_row_of_the_holds_call_stops_it_and_another_tenants_rows_never_do(self) -> None:
        import asyncpg

        insert = ("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                  "est_tokens, late, charge_due, event_due) VALUES ($1, $2, $3, 1, 1, 1, 1, false, false, $4)")
        store = self.open()
        event_only, finished, other = [self.sent(store) for _ in range(3)]  # reserved first: a row latches t_a
        for left, hold in (("event only", event_only), ("finished", finished)):
            with self.subTest(left=left):
                op = new_op_id()
                due_row(op, "t_a", hold.hold_id)
                db().admin(insert, new_op_id(), "t_a", hold.hold_id, left == "event only")
                with self.assertRaises(asyncpg.ObjectNotInPrerequisiteStateError):
                    db().admin(WRITE_OFF, "r1", op, "ops", "why")
        op = new_op_id()
        due_row(op, "t_a", other.hold_id)
        db().admin(insert, new_op_id(), "t_b", other.hold_id, False)
        db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late) "
                   "VALUES ($1, 'overrun', 't_b', 1, 0, false)", other.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "released")

    def test_the_index_of_the_alarm_read_covers_every_row_still_due(self) -> None:
        self.assertEqual(rows("SELECT pg_get_indexdef('gateway_budget.unsettled_due_age'::regclass)"), [(
            "CREATE INDEX unsettled_due_age ON gateway_budget.unsettled USING btree (recorded_at) "
            "WHERE (charge_due OR event_due)",)])


class RefusedChargeTests(Case):
    def test_a_charge_refused_for_its_content_raises_the_alarm_by_ids_while_the_store_is_out(self) -> None:
        store = self.open()
        hold = self.sent(store)
        charge = UnsettledCharge(new_op_id(), "t_a", hold.hold_id, 30, 2, Spend(10, 1), event={"x": object()})
        store.record_unsettled(charge)
        count, first = store.refused_charges()
        self.assertEqual((count, first.item_id, first.kind, first.tenant_id), (1, charge.charge_id, "refused", "t_a"))
        keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)), HousekeeperConfig(**CONFIG))
        self.addCleanup(keeper.stop, 5)
        with mock.patch.object(store._db, "call", side_effect=BudgetStoreUnavailable("budget store unavailable")), \
                self.assertLogs("gateway", logging.WARNING) as logs:
            self.assertIn("backlog", keeper.run_once("r1"))
        line = [r.getMessage() for r in logs.records if "refused by the store" in r.getMessage()]
        self.assertEqual(len(line), 1)
        self.assertTrue(line[0].startswith(f"budget housekeeping alarm: charge refused by the store: region=r1 "
                                           f"charge={charge.charge_id} tenant=t_a age_s="), line)
        self.assertTrue(line[0].endswith(" refused=1"))
        self.assertEqual(self.open().refused_charges(), (0, None))


    def test_only_refused_charges_count_and_the_oldest_is_named(self) -> None:
        store = self.open()
        holds = [self.sent(store) for _ in range(3)]
        kept = UnsettledCharge(new_op_id(), "t_a", holds[0].hold_id, 30, 2, Spend(10, 1), started=100.0)
        with mock.patch.object(store._db, "call", side_effect=BudgetStoreUnavailable("budget store unavailable")):
            store.record_unsettled(kept)  # kept while the store is out: not refused
        first, second = (UnsettledCharge(new_op_id(), "t_a", h.hold_id, 30, 2, Spend(10, 1), event={"x": object()},
                                         started=s) for h, s in ((holds[1], 200.0), (holds[2], 300.0)))
        store.record_unsettled(second)
        store.record_unsettled(first)
        count, oldest = store.refused_charges()
        self.assertEqual((count, oldest.item_id), (2, first.charge_id))


class MigrationTests(Case):
    def test_migration_0009_runs_on_version_8_only_and_again_after_a_break(self) -> None:
        import asyncpg

        name = f"plt011_m9v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:9]]
        for text in texts[:7]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 8"):
            db().admin(texts[8], database=name, script=True)
        db().admin(texts[7], database=name, script=True)
        state = ("SELECT (SELECT version FROM gateway_budget.schema_version), "
                 "to_regprocedure('gateway_budget.looks_blank(text)') IS NOT NULL")

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[8].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (8, False))
        db().admin(texts[8], database=name, script=True)
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (9, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 8"):
            db().admin(texts[8], database=name, script=True)

    def test_migration_0009_keeps_the_rights_due_tenants_had_before_it(self) -> None:
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:9]]
        acl = ("SELECT p.proacl::text, has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE') "
               "FROM pg_proc p WHERE p.oid = 'gateway_budget.due_tenants(text, integer)'::regprocedure")
        for revoked in (False, True):
            with self.subTest(revoked=revoked):
                name = f"plt011_m9r{int(revoked)}_{os.getpid()}"
                db().admin(f"CREATE DATABASE {name}", database="postgres")
                self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
                for text in texts[:8]:
                    db().admin(text, database=name, script=True)
                if revoked:  # the README's way back for a gateway of the 0007 version
                    db().admin("REVOKE EXECUTE ON FUNCTION gateway_budget.due_tenants FROM gateway_budget_runtime",
                               database=name)
                before = tuple(db().admin(acl, database=name)[0])
                db().admin(texts[8], database=name, script=True)
                self.assertEqual(tuple(db().admin(acl, database=name)[0]), before)
                self.assertEqual(before[1], not revoked)

    def test_the_changed_functions_pin_their_search_path_and_keep_their_rights(self) -> None:
        functions = rows("SELECT p.proname, p.prosecdef, p.proconfig, "
                         "has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE'), "
                         "EXISTS (SELECT FROM aclexplode(p.proacl) a WHERE a.grantee = 0) FROM pg_proc p "
                         "WHERE p.pronamespace = 'gateway_budget'::regnamespace AND p.proname IN "
                         "('looks_blank', 'write_off', 'write_off_release', 'due_tenants', 'claim_owed') ORDER BY 1")
        path = ["search_path=pg_catalog, gateway_budget, pg_temp"]
        self.assertEqual(functions, [
            ("claim_owed", True, path, True, False),
            ("due_tenants", True, path, True, False), ("looks_blank", False, ["search_path=pg_catalog, pg_temp"],
                                                       False, False),
            ("write_off", False, path, False, False), ("write_off_release", False, path, False, False)])
        self.assertEqual(rows("SELECT DISTINCT p.proowner::regrole::text FROM pg_proc p WHERE p.pronamespace = "
                              "'gateway_budget'::regnamespace"), [("gateway_budget_owner",)])

    def test_a_version_9_gateway_on_a_version_8_database_serves_calls_and_every_step(self) -> None:
        with pg.version_9():  # as the gateway of that version (no event kept at the mark)
            login = _database(self, 8)
            store = self.open(connect_args=lambda: login)
            hold = self.hold(store, layers=LAYERS["t_a"])
            pg.mark(store, hold, "t_a")
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=5, tokens=1, op_id=new_op_id())
            keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)),
                                       HousekeeperConfig(**CONFIG))
            self.addCleanup(keeper.stop, 5)
            self.assertEqual(keeper.run_once("r1"), ())


def _database(case: Case, migrations: int) -> dict:
    name = f"plt011_m9_{migrations}_{os.getpid()}"
    user, password = f"{name}_gw", os.urandom(8).hex()
    case.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")
    db().admin(f"CREATE DATABASE {name}", database="postgres")
    case.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
    for migration in pg.MIGRATIONS[:migrations]:
        db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
    db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
    db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
    db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
    return {**db().login(), "database": name, "user": user, "password": password}


if __name__ == "__main__":
    unittest.main()
