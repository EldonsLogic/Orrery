"""BPL-033 slice F, the fix round of the slice F read (#1135) and L3 of the read of #1128.

M1. A report undo whose restore write returned and whose later step failed (the cache clear, the final record, a lost
    session) answers `open_to_everyone` as a finished undo does; the hold row keeps it and a repeat says it again.
    Before the restore returned nothing is said (nothing was put back).
M2. The report door refuses, by name and in plain words, a reader the engine holds no role for under exactly that
    name, "Desk User", "Administrator" and a name with a hidden character or another width; a failed role read refuses.
    Nothing is written in any case.
L3 of #1128. A compensation that leaves a role without a read it had before the run says so in a log warning, ids only.

Offline: the in-memory adapter, a live-style fake engine whose role lookup folds names as a database collation may, and
the simulated engine (the compensation). Synthetic data.
"""
from __future__ import annotations

import json
import types
import unittest
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.api.endpoints import FrappeDeploymentAdapter
from change_engine.guarded_apply import rollback_engine
from change_engine.guarded_apply.report_engine import execute_report_deployment
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    setUpModule, tearDownModule)
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import role
from change_engine.tests.test_bpl_033_compensation_reads import (
    REVIEWER_BUILT, REVIEWER_INVERSE, REVIEWER_PLAN, WH_BACK, _Site, can_read, quarantine, read_map, wh_down)
from change_engine.tests.test_bpl_033_doors_say_who import MAKER, NAME, _Door, definition, signed_in
from change_engine.tests.test_bpl_033_nothing_ignored import artifact, revision
from change_engine.tests.test_bpl_033_unenforced_settings import SECRET, field_add, role_up

ADMIN = ["System Manager"]
SECRET_VALUE = "made-up-example-value-never-told"


class _Held(_Door):
    def earlier(self, roles: list) -> None:
        """A version made before the door checked its readers (the report engine without the door flag)."""
        with signed_in(MAKER):
            out = execute_report_deployment(db=self.adapter, deployment_id="dep_rep_e1", site_id="site_a",
                                            doctype="Sales Invoice", report_def=definition(roles=roles),
                                            user_roles=ADMIN, idempotency_key="idemp-dep_rep_e1")
        self.assertEqual(out["status"], "APPLIED", out)

    def changed(self, earlier: list | None) -> None:
        if earlier is not None:
            self.earlier(earlier)
        self.assertEqual(self.call("dep_rep_e2", roles=["Accounts User"])["status"], "APPLIED")

    def cache_clear_raises(self):
        return mock.patch.object(self.adapter, "clear_doctype_cache", side_effect=RuntimeError(SECRET_VALUE))

    def final_record_raises(self):
        """The undo's second guarded record (its final outcome) raises; the holds before and after it land."""
        real, calls = self.adapter.persist_guarded_outcome, []

        def persist(dep, record):
            calls.append(dep)
            if len(calls) == 2:
                raise RuntimeError(SECRET_VALUE)
            return real(dep, record)
        return mock.patch.object(self.adapter, "persist_guarded_outcome", persist)

    def readers(self) -> list:
        return sorted(r["role"] for r in self.adapter.reports[NAME]["roles"])


class TestM1AHeldUndoWhoseRestoreLandedSaysWhoCanRead(_Held):
    def check(self, fault, code: str, earlier: list | None, opened: bool) -> None:
        self.setUp()
        self.changed(earlier)
        with fault():
            out = self.revert("dep_rep_e2")
        self.assertEqual((out["status"], out["reason_code"], out.get("open_to_everyone")),
                         ("RECOVERY_REQUIRED", code, opened), out)
        row = self.stored("dep_rep_e2")
        self.assertEqual((row["status"], row.get("open_to_everyone")), ("RECOVERY_REQUIRED", opened), row)
        again = self.revert("dep_rep_e2")
        self.assertEqual((again["disposition"], again["reason_code"], again.get("open_to_everyone")),
                         ("DEPLOYMENT_ON_HOLD", "recovery_hold", opened), again)
        for answer in (out, row, again):
            self.assertNotIn(SECRET_VALUE, json.dumps(answer, default=str))
        self.assert_untold(out)
        self.assert_untold(again)

    def test_the_cache_clear_fails_after_everybody_was_put_back(self) -> None:
        for roles in (["All"], ["Guest"], []):
            with self.subTest(roles=roles):
                self.check(self.cache_clear_raises, "revert_failed", roles, True)
                self.assertEqual(self.readers(), sorted(roles), "the undo put back exactly what was there")

    def test_the_final_record_fails_after_everybody_was_put_back(self) -> None:
        self.check(self.final_record_raises, "finalization_failed", ["All"], True)
        self.assertEqual(self.readers(), ["All"])

    def test_named_readers_put_back_say_false(self) -> None:
        self.check(self.cache_clear_raises, "revert_failed", ["Auditor"], False)
        self.check(self.final_record_raises, "finalization_failed", ["Auditor"], False)

    def test_a_switched_off_new_report_says_false(self) -> None:
        self.check(self.cache_clear_raises, "revert_failed", None, False)
        self.assertEqual(self.adapter.reports[NAME].get("disabled"), 1)

    def test_a_discarded_session_still_says_it_in_the_answer(self) -> None:
        self.changed(["All"])
        with self.cache_clear_raises(), mock.patch.object(rollback_engine, "settle_apply", lambda *_a, **_k: False):
            out = self.revert("dep_rep_e2")
        self.assertEqual((out["status"], out["reason_code"], out.get("open_to_everyone")),
                         ("RECOVERY_REQUIRED", "session_discarded", True), out)

    def test_a_repeat_reads_it_from_the_row_s_text_column(self) -> None:
        """A live row keeps its outcome as text (`outcome_json`); a repeat reads the flag from there."""
        self.changed(["All"])
        with self.cache_clear_raises():
            self.revert("dep_rep_e2")
        rec = self.adapter.audit_journal["dep_rep_e2"]
        rec["outcome_json"] = json.dumps(rec.pop("outcome"))
        again = self.revert("dep_rep_e2")
        self.assertEqual((again["disposition"], again.get("open_to_everyone")), ("DEPLOYMENT_ON_HOLD", True), again)

    def test_nothing_is_said_before_the_restore_returned(self) -> None:
        self.changed(["All"])
        with mock.patch.object(self.adapter, "apply_report", side_effect=RuntimeError(SECRET_VALUE)):
            out = self.revert("dep_rep_e2")
        self.assertNotIn("open_to_everyone", out)
        self.assertNotIn("open_to_everyone", self.stored("dep_rep_e2"))
        self.assertEqual(self.readers(), ["Accounts User"], "nothing was put back")

    def test_a_restore_call_that_landed_and_raised_says_nothing_and_stays_held(self) -> None:
        """The call did not return, so the undo cannot know what it put back: held, no flag (runbook: read the
        report's readers)."""
        self.changed(["All"])
        real = self.adapter.apply_report

        def landed_then_raised(*a, **k):
            real(*a, **k)
            raise RuntimeError(SECRET_VALUE)
        with mock.patch.object(self.adapter, "apply_report", landed_then_raised):
            out = self.revert("dep_rep_e2")
        self.assertEqual((out["status"], out["reason_code"]), ("RECOVERY_REQUIRED", "revert_failed"), out)
        self.assertNotIn("open_to_everyone", out)
        self.assertNotIn("open_to_everyone", self.stored("dep_rep_e2"))
        self.assertNotIn("open_to_everyone", self.revert("dep_rep_e2"))


class TestM2TheDoorNamesRealRolesOnly(_Door):
    STATIC = (["Desk User"], ["Administrator"], ["desk user"], ["ＡＤＭＩＮＩＳＴＲＡＴＯＲ"], ["Ａll"], ["Ｇuest"],
              ["All\u200b"], ["A\u200bll"], ["Guest\u200d"], ["Accounts\u00a0User"], ["Accounts User", "Accounts Ｕser"])

    def nothing_written(self) -> None:
        self.assertEqual((self.adapter.audit_journal, self.adapter.reports), ({}, {}), "something was written")

    def test_automatic_roles_other_widths_and_hidden_characters_are_refused_by_name_before_any_lock(self) -> None:
        for i, roles in enumerate(self.STATIC):
            with self.subTest(roles=roles):
                with mock.patch.object(self.adapter, "missing_roles", side_effect=AssertionError("read")):
                    out = self.call(f"dep_rep_s{i}", roles=roles)
                self.assertEqual((out["status"], out["stage"], out["reason_code"]),
                                 ("REJECTED", "VALIDATE", "invalid_report_definition"), out)
                self.assertIn("roles of your own business", out["reason"])
                self.assertIn(roles[-1][:2].replace("\u200b", "\\u200b"), out["reason"])
                self.assertNotIn("\u200b", out["reason"])
                self.nothing_written()

    def test_the_reason_says_why_in_plain_words(self) -> None:
        out = self.call("dep_rep_w", roles=["Desk User", "Administrator", "All"])
        for words in ('"Desk User" (every staff member who signs in could read the report)',
                      '"Administrator" (a built-in role of the system',
                      '"All" (everybody could read the report)'):
            self.assertIn(words, out["reason"])

    def test_a_role_the_engine_does_not_hold_is_refused_by_name_a_change_too(self) -> None:
        self.adapter.absent_links.add(("Role", "Ghost Role"))
        out = self.call("dep_rep_g1", roles=["Accounts User", "Ghost Role"])
        self.assertEqual((out["status"], out["stage"], out["reason_code"]),
                         ("REJECTED", "INSPECT", "invalid_report_definition"), out)
        self.assertIn('"Ghost Role" (no such role in your business)', out["reason"])
        self.assertNotIn("Accounts User", out["reason"])
        self.nothing_written()
        self.assertEqual(self.call("dep_rep_g2", roles=["Accounts User", "Auditor"])["status"], "APPLIED", "control")
        before = json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str)
        journal = dict(self.adapter.audit_journal)
        out = self.call("dep_rep_g3", roles=["Ghost Role"])
        self.assertEqual(out["reason_code"], "invalid_report_definition", out)
        self.assertEqual(json.dumps(self.adapter.reports[NAME], sort_keys=True, default=str), before)
        self.assertEqual(self.adapter.audit_journal, journal, "no intent was written")

    def test_a_role_read_that_fails_or_is_missing_or_unclear_refuses(self) -> None:
        for i, patch in enumerate((mock.patch.object(self.adapter, "missing_roles", side_effect=RuntimeError("x")),
                                   mock.patch.object(self.adapter, "missing_roles", return_value=None),
                                   mock.patch.object(self.adapter, "missing_roles", return_value=["Someone Else"]),
                                   mock.patch.object(FrappeDeploymentAdapter, "missing_roles", None))):
            with self.subTest(i=i), patch:
                out = self.call(f"dep_rep_f{i}", roles=["Accounts User"])
                self.assertEqual((out["status"], out["reason_code"]), ("REJECTED", "engine_unavailable"), out)
                self.nothing_written()


class TestM2TheStoredNameIsComparedExactly(unittest.TestCase):
    """A live-style engine whose lookup matches as a case-, width- and accent-blind collation may: the name it gives
    back is compared exactly, so a folded match is missing (whether the real engine folds is UNVERIFIED)."""

    ROLES = ("All", "Accounts User", "Auditor")

    def adapter(self, calls: list) -> FrappeDeploymentAdapter:
        import unicodedata

        def fold(name: str) -> str:
            return unicodedata.normalize("NFKC", name).replace("\u200b", "").casefold()

        def get_value(doctype, name, fieldname="name", *a, **k):
            calls.append((doctype, name, fieldname))
            return next((r for r in self.ROLES if fold(r) == fold(name)), None) if doctype == "Role" else None
        fake = types.SimpleNamespace(db=types.SimpleNamespace(get_value=get_value))
        return FrappeDeploymentAdapter(frappe_module=fake, in_memory=False)

    def test_only_the_exact_stored_name_counts(self) -> None:
        calls: list = []
        missing = self.adapter(calls).missing_roles(["Accounts User", "accounts user", "Ａll", "Auditor\u200b", "Nobody",
                                                     "Auditor"])
        self.assertEqual(missing, ["accounts user", "Ａll", "Auditor\u200b", "Nobody"])
        self.assertEqual({c[0] for c in calls}, {"Role"})

    def test_a_failed_read_raises(self) -> None:
        fake = types.SimpleNamespace(db=types.SimpleNamespace(get_value=mock.Mock(side_effect=RuntimeError("down"))))
        with self.assertRaises(RuntimeError):
            FrappeDeploymentAdapter(frappe_module=fake, in_memory=False).missing_roles(["Auditor"])


class TestL3OfThe1128ReadACompensationNamesALostRead(_Site):
    def test_a_real_loss_a_field_put_aside_that_the_role_still_read(self) -> None:
        """A site from before N4: `mgr` reads `secret` on the engine after `secret` was put aside. A failed run that
        writes `mgr` is compensated with `secret` hidden from it (the engine alone): the read is lost and named."""
        plain = role("mgr", "customer", scope="company")
        self.build([field_add(1)])
        with mock.patch.object(ChangeEngineAdapter, "_refuse_loose_inverse", lambda *_a: None):  # held point 2: the
            self.applies([role_up(1, plain)], [role_up(1, plain)], "idemp_c358_l3_real_1", old=True)  # set-up's inverse
        self.applies([quarantine(1, SECRET)], [field_add(1, SECRET)], "idemp_c358_l3_real_2", old=True)
        self.assertTrue(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "set-up: mgr still reads it")
        before = read_map(self.eng)
        with self.assertLogs("change_engine.adapter.engine", "WARNING") as logs:
            self.failed([role_up(1, role("mgr", "customer", "vat_number", scope="company")), wh_down(2)],
                        [WH_BACK, role_up(2, plain)], "idemp_c358_l3_real_3", at=2)
        self.assertEqual(before - read_map(self.eng), {("bp-mgr", "Customer", "custom_secret")})
        line = next(m for m in logs.output if "compensation left a role without a read" in m)
        self.assertIn("('mgr', 'customer', 'secret')", line)
        self.assertNotIn(SECRET_VALUE, line)

    def test_a_lost_read_is_named_ids_only(self) -> None:
        """The read before the run lists a read (and a rule) the read after the compensation lacks."""
        real, calls = ChangeEngineAdapter._closed_reads, []
        self.build(REVIEWER_BUILT)

        def reads(adapter, *a):
            calls.append(1)
            got = real(adapter, *a)
            if len(calls) == 1:
                return got[0] | {("viewer", "Ghost Type")}, got[1] | {("clerk", "customer", "secret")}
            return got
        art = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                        target=self.revision))
        self.adapter.fault("execute", step_seq=5)
        with mock.patch.object(ChangeEngineAdapter, "_closed_reads", reads), \
                self.assertLogs("change_engine.adapter.engine", "WARNING") as logs:
            out = self.run_artifact(art, "idemp_c358_l3_lost")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        line = next(m for m in logs.output if "compensation left a role without a read" in m)
        self.assertIn("('clerk', 'customer', 'secret')", line)
        self.assertIn("('viewer', 'Ghost Type')", line)
        self.assertIn(bpl027.TENANT, line)

    def test_no_loss_no_line(self) -> None:
        self.build(REVIEWER_BUILT)
        art = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                        target=self.revision))
        self.adapter.fault("execute", step_seq=5)
        with self.assertNoLogs("change_engine.adapter.engine", "WARNING"):
            out = self.run_artifact(art, "idemp_c358_l3_none")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)


if __name__ == "__main__":
    unittest.main()
