"""PLT-028: fix round 2 of #1178 (gateway-audit-spool.md sections 1, 4.1, 4.6 and 6.7). The stricter side of points A
and C that Eldon's side asked for (PR #950, comment 8206294982, about #1178), and N1 of the fix-check after round 1.

A: a sign-in whose record is too large is refused exactly when, and as, a normal sign-in at that moment.
C: a store answer that can be read but is impossible stops write-through as on `main`; only one that cannot be read is
no answer (Q-917 (3) (b)).
N1: a text becomes the placeholder only when that makes the record smaller, and the caller's identity only when the
record then fits (the last slice of PLT-028; was: only when one of its texts is the cause).

Real files on disk, fake stores; clocks are patched, nothing sleeps.
"""
from __future__ import annotations

import contextlib
import dataclasses
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_plt_028_audit_spool as base  # noqa: E402
import test_plt_028_audit_spool_slice2b4 as b4  # noqa: E402
import test_plt_028_audit_spool_slice6 as s6  # noqa: E402

from gateway.spool import SpoolFile, StoreCheckpoint, rows  # noqa: E402
from gateway.spool import buffer, constants, crypto  # noqa: E402
from gateway.spool.store import _shape_fault  # noqa: E402

ZERO, INSTANCE, at = b4.ZERO, base.INSTANCE, b4.at
FIELDS, OK = base.INTENT_FIELDS, {"status": 200}
BAD, BIG = constants.MALFORMED_PLACEHOLDER, "x" * 5_000
# Every reason path R's limits can give today, and one they do not give yet: a new one must not be forgotten.
LIMITS = (None, "buffer_full", "file_limit", "tenant_limit", "guard_unreadable", "file_cap", "volume_floor",
          "a_reason_added_later")
KINDS = {  # a normal sign-in record, one fitted by the placeholder, one that no placeholder fits
    "normal": dict(s6.FORM),
    "fitted": {**s6.FORM, "method": BIG},
    "unfitted": {**s6.FORM, "request_bytes": 10**4_200},
}


class SigninTooLargeTableTests(s6.Case):
    """A: case by case, the same answer as a normal sign-in at that moment; when served, counted and paged (Q-914 (b))."""

    def fresh(self):
        """A pair in a folder of its own, so that every cell starts from the same state."""
        self.dir = tempfile.mkdtemp(dir=self._tmp.name)
        self.db = str(Path(self.dir) / "spool-tenant.db")
        return self.pair()

    def answer(self, p: SpoolFile, kind: str, audit_id: str, in_use: bool) -> tuple:
        """What the caller is told (a value or an exception type) and whether the id is still unused."""
        if in_use:
            self.assertIs(p.buffer_record(audit_id, "t1", dict(s6.FORM), s6.DENIED), True)
        try:
            told = ("returns", p.record_signin(audit_id, "t1", dict(KINDS[kind]), s6.DENIED, s6.SIGNIN))
        except Exception as exc:  # noqa: BLE001 - the type is the answer compared
            told = ("raises", type(exc).__name__)
        with p._ledger.mutex:
            return told, audit_id in p._ledger.issued

    def cells(self, stack: contextlib.ExitStack) -> dict:
        """{state of the `preauth` file: {label: setup}}; each setup gets a fresh pair and returns the file to ask."""
        def window(open_: bool) -> None:
            if open_:
                self.now[0] += 30  # no report confirmed for 30 s: the window opens

        def limit(reason, open_):
            def setup(tenant, p):
                window(open_)
                stack.enter_context(mock.patch.object(buffer, "ordinary_refusal", lambda *a: reason))
                return p
            return setup

        def stopping(open_):
            def setup(tenant, p):
                window(open_)
                p._stop_flusher_and_drain()
                return p
            return setup

        def tenant_not_ready(tenant, p):
            tenant.fail_closed("from_plt_032")
            return p

        def key_missing(tenant, p):
            p.close()
            return self.preauth(base.FakeKeys(unloadable=("k1",)), tenant_file=tenant)

        def failed(open_):
            def setup(tenant, p):
                window(open_)
                p.fail_closed("from_plt_032")
                return p
            return setup

        def closed(tenant, p):
            p.close()
            return p

        def only_the_state(state, open_):  # path R reads nothing else of a state it cannot write in
            def setup(tenant, p):
                window(open_)
                p.state = state
                return p
            return setup

        serving = {f"limit {r}, window {'open' if w else 'closed'}": limit(r, w) for r in LIMITS for w in (False, True)}
        serving.update({"stopping, window closed": stopping(False), "stopping, window open": stopping(True),
                        "tenant not ready": tenant_not_ready, "id in use": limit(None, False)})
        return {
            constants.STATE_SERVING: serving,
            constants.STATE_KEY_MISSING: {"key_missing": key_missing},
            constants.STATE_FAILED_CLOSED: {"window closed": failed(False), "window open": failed(True)},
            constants.STATE_CLOSED: {"closed": closed},
            **{state: {f"window {'open' if w else 'closed'}": only_the_state(state, w) for w in (False, True)}
               for state in (constants.STATE_STARTING, constants.STATE_CORRUPT, constants.STATE_FENCED)},
        }

    def test_the_table_covers_every_state(self) -> None:
        """A new state of the file needs a row in the table: the states it sets are all the states there are."""
        states = {v for k, v in vars(constants).items() if k.startswith("STATE_")}
        with contextlib.ExitStack() as stack:
            self.assertEqual(set(self.cells(stack)), states)

    def test_each_state_answers_as_a_normal_sign_in(self) -> None:
        with contextlib.ExitStack() as outer:
            labels = [(state, label) for state, rows_ in self.cells(outer).items() for label in rows_]
        for state, label in labels:
            with self.subTest(state=state, cell=label):
                answers = {}
                for kind in KINDS:
                    with contextlib.ExitStack() as stack:
                        tenant, p = self.fresh()
                        p = self.cells(stack)[state][label](tenant, p)
                        answers[kind] = self.answer(p, kind, f"{kind}-1", label == "id in use")
                self.assertEqual(answers["fitted"], answers["normal"])
                self.assertEqual(answers["unfitted"], answers["normal"])

    def test_served_too_large_is_counted_and_paged(self) -> None:
        """Q-914 (b): served (the window closed, nothing over a limit) is counted `body_too_large` and paged."""
        for kind in ("fitted", "unfitted"):
            with self.subTest(kind=kind):
                tenant, p = self.fresh()
                self.assertIs(p.record_signin("big", "t1", dict(KINDS[kind]), s6.DENIED, s6.SIGNIN), True)
                self.assertEqual(self.counts(p), {"body_too_large": 1})
                self.assertEqual([e for e, _ in p.pages].count("ordinary_record_too_large"), 1)
                self.assertNotIn("big", p._ledger.issued)

    def test_refused_too_large_is_counted_under_the_limit_and_paged(self) -> None:
        """Over a limit with the window closed: 429 as a normal sign-in, counted under that limit, still paged."""
        for kind in ("fitted", "unfitted"):
            with self.subTest(kind=kind):
                tenant, p = self.fresh()
                self.fill(p)
                self.assertIs(self.signin(p), False)  # a normal sign-in at this moment
                self.assertIs(p.record_signin("big", "t1", dict(KINDS[kind]), s6.DENIED, s6.SIGNIN), False)
                self.assertEqual(self.counts(p)["buffer_full"], 3)
                self.assertNotIn("body_too_large", self.counts(p))
                self.assertEqual([e for e, _ in p.pages].count("ordinary_record_too_large"), 1)
                self.assertIn("big", p._ledger.issued)  # as after any 429: the id is not used

    def test_inside_the_window_over_a_limit_is_served_as_a_normal_one(self) -> None:
        for kind in ("fitted", "unfitted"):
            with self.subTest(kind=kind):
                tenant, p = self.fresh()
                self.fill(p)
                self.now[0] += 30
                self.assertIs(p.record_signin("big", "t1", dict(KINDS[kind]), s6.DENIED, s6.SIGNIN), True)
                self.assertEqual(self.counts(p)["preauth_unrecorded"], 1)
                self.assertEqual([e for e, _ in p.pages].count("ordinary_record_too_large"), 1)

    def test_under_key_missing_a_served_one_is_paged_too(self) -> None:
        for kind in ("fitted", "unfitted"):
            with self.subTest(kind=kind):
                tenant, p = self.fresh()
                p.close()
                p = self.preauth(base.FakeKeys(unloadable=("k1",)), tenant_file=tenant)
                self.assertIs(p.record_signin("big", "t1", dict(KINDS[kind]), s6.DENIED, s6.SIGNIN), True)
                self.assertEqual(self.counts(p).get("preauth_unrecorded"), 1)
                self.assertEqual([e for e, _ in p.pages].count("ordinary_record_too_large"), 1)

    def test_an_ordinary_record_is_still_judged_before_the_limits(self) -> None:
        """Only the sign-in changes: an unfitted ordinary record is counted `body_too_large` whatever the limits say."""
        tenant, p = self.fresh()
        self.fill(p)
        self.assertIs(p.buffer_record("big", "t1", dict(KINDS["unfitted"]), s6.DENIED), False)
        self.assertEqual(self.counts(p)["body_too_large"], 1)


class ReadableButImpossibleTests(b4.Case):
    """C: an answer whose fields have the 6.7 types but values no store can hold stops write-through as on `main`
    (same stop, same page, same marker). Only an answer that cannot be read is no answer (Q-917 (3) (b))."""

    def impossible(self, c: dict) -> dict:
        good = at(0, ZERO, 1, c[1])
        return {
            "head below watermark": (at(3, c[3], 2, c[2]), "store_checkpoint_malformed"),
            "negative watermark": (dataclasses.replace(good, wm_seq=-1), "store_answer_malformed"),
            "head at 2**63": (dataclasses.replace(good, head_seq=2**63), "store_answer_malformed"),
            "chain of 31 bytes": (dataclasses.replace(good, wm_chain=bytes(31)), "store_answer_malformed"),
            "chain of 33 bytes": (dataclasses.replace(good, head_chain=c[1] + b"x"), "store_answer_malformed"),
        }

    def test_at_start(self) -> None:
        c = self.file_of(3)
        for label, (answer, why) in self.impossible(c).items():
            with self.subTest(answer=label):
                self.assertIsNone(_shape_fault(answer, INSTANCE, "tenant"))
                fake = b4.FakeAuditStore()
                fake.answer = lambda: answer
                s = self.start(store=fake)
                self.assert_mismatch(s, why)
                self.assertNotIn("store_answer_unusable", [e for e, _ in s.pages])
                self.reset(s)

    def test_in_the_retry(self) -> None:
        c = self.file_of(3)
        for label, (answer, why) in self.impossible(c).items():
            with self.subTest(answer=label):
                answers = iter(["x", answer])
                fake = b4.FakeAuditStore()
                fake.answer = lambda: next(answers)
                s = self.start(store=fake)
                self.assertEqual((s.stop_reasons(), s.waiting_store), ((), True))  # "x" cannot be read: no answer
                self.retry(ends=True)
                self.assert_mismatch(s, why)
                self.reset(s)

    def test_a_file_this_start_created(self) -> None:
        """Section 1 (F9): any answer stops a new file; `main` named a head below its watermark as a checkpoint."""
        for answer, why in ((at(3, b"\x03" * 32, 2, b"\x02" * 32), "fresh_file_but_the_store_has_a_checkpoint"),
                            (at(-1, ZERO, 0, ZERO), "store_answer_malformed")):
            with self.subTest(answer=answer):
                self.clear()
                fake = b4.FakeAuditStore()
                fake.answer = lambda: answer
                self.assert_mismatch(self.start(store=fake), why)
                self.spools[-1].close()

    def test_one_unreadable_field_makes_it_no_answer(self) -> None:
        """(P): a field of the wrong type beside an impossible value: the answer cannot be read, so no answer."""
        c = self.file_of(1)
        answer = dataclasses.replace(at(-1, ZERO, 1, c[1]), head_chain=c[1].hex())
        self.assertEqual(_shape_fault(answer, INSTANCE, "tenant"), "store_answer_malformed")
        fake = b4.FakeAuditStore()
        fake.answer = lambda: answer
        s = self.start(store=fake)
        self.assertEqual((s.stop_reasons(), s.waiting_store, s.may_forward), ((), True, False))

    def test_the_line_between_unreadable_and_impossible(self) -> None:
        good = at(0, ZERO, 1, b"\x01" * 32)
        unreadable = ({}, False, "x", 0, (0, ZERO, 1, ZERO), dataclasses.replace(good, wm_seq=False),
                      dataclasses.replace(good, head_seq=1.0), dataclasses.replace(good, head_seq="1"),
                      dataclasses.replace(good, wm_chain=bytearray(32)), dataclasses.replace(good, head_chain="00"),
                      dataclasses.replace(good, instance_id=None), dataclasses.replace(good, stream=b"tenant"))
        for answer in unreadable:
            with self.subTest(answer=answer):
                self.assertEqual(_shape_fault(answer, INSTANCE, "tenant"), "store_answer_malformed")
        for answer, _ in self.impossible({1: b"\x01" * 32, 2: b"\x02" * 32, 3: b"\x03" * 32}).values():
            with self.subTest(answer=answer):
                self.assertIsNone(_shape_fault(answer, INSTANCE, "tenant"))


class FitOnlyWhatShrinksTests(b4.Case):
    """N1: a text becomes the placeholder only when that makes the record smaller; the caller's identity only when the
    record then fits, longest text first (the last slice: fix-check of #1178, Low 1; was: only when it is the cause)."""

    IDENTITY = {"memberRef": "m" * 40, "token_id": "t" * 40}

    def size(self, s: SpoolFile, fields: dict) -> int:
        record = rows.ordinary_fields(fields, OK, verified=True)
        spool = s._spool_fields(constants.RECOVERY_SEQ_BOUND, "k" * constants.KEY_ID_MAX_BYTES, "outcome", "a1", "t1",
                                "ordinary")
        return len(crypto.canonical_body(dict(record, **spool)))

    def over_by(self, s: SpoolFile, extra: int) -> dict:
        """FIELDS with long identity texts and a role list that brings the body to 4,096 + `extra` bytes."""
        fields = {**FIELDS, **self.IDENTITY, "role_ids": [""]}
        fields["role_ids"] = ["r" * (constants.BODY_MAX_BYTES + extra - self.size(s, fields))]
        self.assertEqual(self.size(s, fields), constants.BODY_MAX_BYTES + extra)
        return fields

    def test_a_role_list_the_route_text_makes_fit(self) -> None:
        s = self.start()
        route_saves = len(FIELDS["route"]) - len(BAD)
        self.assertIs(s.buffer_record("a1", "t1", self.over_by(s, route_saves), OK), True)
        s.flush_batch()
        body = self.body(1)
        self.assertEqual((body["route"], body["method"]), (BAD, FIELDS["method"]))  # `POST` is shorter: kept
        self.assertEqual((body["memberRef"], body["token_id"]), (self.IDENTITY["memberRef"], self.IDENTITY["token_id"]))
        self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 1})

    def test_a_role_list_costs_only_the_identity_text_that_makes_room(self) -> None:
        """Before N1 `memberRef` and `token_id` both went; after N1 the record was only counted. Now the longest
        identity text goes, the record is written with the other one, and it still pages."""
        s = self.start()
        route_saves = len(FIELDS["route"]) - len(BAD)
        self.assertIs(s.buffer_record("a1", "t1", self.over_by(s, route_saves + 1), OK), True)
        s.flush_batch()
        body = self.body(1)
        self.assertEqual((body["route"], body["memberRef"], body["token_id"]), (BAD, BAD, self.IDENTITY["token_id"]))
        self.assertEqual(s.refusal_counts(), {("t1", "R", "body_too_large"): 1})
        self.assertIn("ordinary_record_too_large", [e for e, _ in s.pages])

    def fit(self, record: dict, limit: int, groups=(constants.ROUTE_FIELDS, constants.IDENTITY_FIELDS)) -> bool:
        def encode(r):
            if len(crypto.canonical_body(r)) > limit:
                raise rows.BodyTooLarge("over")
        return rows.fit_texts(record, encode, (rows.BodyTooLarge,), groups)

    def test_a_short_text_is_never_replaced(self) -> None:
        """Before: `POST` and an 11-letter text became the placeholder too, which made the record longer."""
        record = {"method": "POST", "route": "r" * 20, "memberRef": "m" * 11}
        limit = len(crypto.canonical_body(dict(record, route=BAD)))
        fitted = dict(record)
        self.assertIs(self.fit(fitted, limit), True)
        self.assertEqual(fitted, {"method": "POST", "route": BAD, "memberRef": "m" * 11})
        short = dict(record)
        self.assertRaises(rows.BodyTooLarge, self.fit, short, limit - 1)  # nothing else would make it smaller
        self.assertEqual(short, {"method": "POST", "route": BAD, "memberRef": "m" * 11})

    def test_size_is_the_encoded_size(self) -> None:
        """Control characters take six bytes each in JSON: five of them are longer than the placeholder."""
        record = {"method": "\x01" * 5, "route": "r" * 11}
        self.assertIs(self.fit(record, len(crypto.canonical_body({"method": BAD, "route": "r" * 11}))), True)
        self.assertEqual(record, {"method": BAD, "route": "r" * 11})

    def test_an_identity_text_goes_only_when_the_record_then_fits(self) -> None:
        """The role list is longer than `memberRef`: it goes when that is enough, and is put back when it is not."""
        record = {"route": BAD, "memberRef": "m" * 40, "token_id": "t" * 40, "role_ids": ["r" * 60]}
        fits = dict(record)
        self.assertIs(self.fit(fits, len(crypto.canonical_body(dict(record, memberRef=BAD)))), True)
        self.assertEqual(fits, dict(record, memberRef=BAD))
        kept = dict(record)
        both = len(crypto.canonical_body(dict(record, memberRef=BAD, token_id=BAD)))
        self.assertIs(self.fit(kept, both), True)
        self.assertEqual(kept, dict(record, memberRef=BAD, token_id=BAD))
        kept = dict(record)
        self.assertRaises(rows.BodyTooLarge, self.fit, kept, both - 1)
        self.assertEqual(kept, record)  # nothing that would not make it fit is lost


class ConformanceSoundTests(unittest.TestCase):
    def test_conformance_refuses_an_impossible_answer(self) -> None:
        """`CheckpointConformance` must not lean on `_shape_fault` alone, which judges types only now: an adapter that
        answers a negative watermark fails it."""
        import test_plt_028_audit_spool_answers as answers

        class Negative(answers.FakeConformanceTests):
            def report(self, store, instance_id, stream, wm, head, chains) -> None:
                store.reports[(instance_id, stream)] = StoreCheckpoint(-1, chains[wm], head, chains[head], instance_id,
                                                                       stream)

        result = unittest.TestResult()
        Negative("test_the_shape_of_6_7").run(result)
        self.assertEqual((result.testsRun, len(result.failures)), (1, 1))


if __name__ == "__main__":
    unittest.main()
