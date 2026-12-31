"""BPL-033, Medium 1 and Low 2 of the review of #1128: a failed run that is compensated never gives a role a read of a
field with a `visibleToRoles` rule (a closed field) that the role could not read before the run.

The engine keeps the columns a failed run added, so a role written back as the record holds it can have a hide placed
that had no place before the run: its grant, withheld before, is then given, with no hide for a live closed field the
role never hid (a site from before slice C). The rule: what each role reads on the engine is taken before the first
write; every role write of a compensation is held to it (a grant on a type the role held no rule on is left out; a closed
field it did not read is hidden as well), and a read taken after the compensation fails it closed when a role reads a
closed field it did not read before. Offline, on the simulated engine; synthetic data.
"""
from __future__ import annotations

import contextlib
import json
from unittest import mock

from change_engine.adapter.engine import ChangeEngineAdapter
from change_engine.adapter.frappe_backend import FrappeRuntimeBackend
from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027
from change_engine.tests.test_bpl_031_entity_add_existing_doctype import (  # noqa: F401  (module patch)
    entity, role, setUpModule, tearDownModule)
from change_engine.tests.test_bpl_033_nothing_ignored import (
    APPROVALS, WAREHOUSE, UndoSite, artifact, child_lines, full_step, revision, with_relations)
from change_engine.tests.test_bpl_033_unenforced_settings import (
    LATER, OLD_VISIBILITY, SECRET, VIEWER_HIDES, _RoleSite, ent_add, field_add, perm_rows, role_up)

OTHER = {"id": "other", "type": "string", "labels": {"en": "other"}, "visibleToRoles": ["owner"]}
HUSH = {"id": "hush", "type": "string", "labels": {"en": "hush"}, "visibleToRoles": ["owner"]}
G_SECRET = {"id": "g_secret", "type": "string", "labels": {"en": "g_secret"}, "visibleToRoles": ["owner"]}
S_SECRET = {"id": "s_secret", "type": "string", "labels": {"en": "s_secret"}, "visibleToRoles": ["owner"]}
WIDGET = {**entity("widget", ("note", "string")), "fields": [SECRET], "relations": []}
GADGET = {**entity("gadget", ("memo", "string")), "fields": [G_SECRET], "relations": []}
SUPPLIER = {**entity("supplier", ("memo", "string")), "fields": [S_SECRET], "relations": []}
MGR_LATER = role("mgr", "customer", "later", scope="company")  # hides a field the type does not hold: grant withheld
MGR_PLAIN = role("mgr", "customer", scope="company")
OWNER = role("owner", "customer", scope="company")  # listed in every rule here: never narrowed
WH_BACK = full_step(1, "location.upsert", "/locations/wh_a", WAREHOUSE, 3)
# (engine type, engine field) of every ruled field the tests read
RULED = [("Customer", "custom_secret"), ("Customer", "custom_other"), ("Customer", "custom_hush"),
         ("Widget", "custom_secret"), ("Gadget", "custom_g_secret"), ("Supplier", "custom_s_secret")]
ROLES = ("bp-viewer", "bp-mgr", "bp-owner", "bp-clerk", "bp-buyer")
LISTED = "bp-owner"  # the one role every rule here lists


def wh_down(seq: int) -> dict:
    return full_step(seq, "location.disable", "/locations/wh_a", WAREHOUSE, 17)


def quarantine(seq: int, definition: dict, parent: str = "customer") -> dict:
    return full_step(seq, "field.quarantine", f"/entities/{parent}/fields/{definition['id']}", definition, 15,
                     impact="destructive", parent=parent)


def ent_quarantine(seq: int, definition: dict) -> dict:
    return full_step(seq, "entity.quarantine", f"/entities/{definition['id']}", definition, 16, impact="destructive")


def role_disable(seq: int, definition: dict) -> dict:
    return full_step(seq, "role.disable", f"/roles/{definition['id']}", definition, 14, impact="access")


def grants(role_id: str, *perms: tuple, scope: str = "company") -> dict:
    """A role with one read grant per (entity, hidden field, ...) tuple."""
    out = role(role_id, perms[0][0], *perms[0][1:], scope=scope)
    out["permissions"] = [{"entity": p[0], "actions": ["read"], "hiddenFields": list(p[1:])} for p in perms]
    return out


def can_read(eng, role_name: str, doctype: str, fieldname: str) -> bool:
    """Read on the engine, independent of the adapter: False when the type or the column is not there (a column that does
    not exist is read by nobody); else a rule of the role reads the level the column sits on."""
    site = eng.current_site_db()
    if f"tab{doctype}" not in site.table_columns:
        return False
    fld = eng.get_meta(doctype).get_field(fieldname)
    if fld is None:
        return False
    level = int(getattr(fld, "permlevel", 0) or 0)
    return any(r.get("role") == role_name and r.get("parent") == doctype and int(r.get("permlevel") or 0) == level
               and int(r.get("read") or 0) for r in site.rows.get("tabCustom DocPerm", {}).values())


def read_map(eng) -> set:
    return {(r, dt, fn) for r in ROLES for dt, fn in RULED if can_read(eng, r, dt, fn)}


class _Site(_RoleSite):
    def build(self, *artifacts: list) -> None:
        """A site from before slice C: each list one artifact (`OLD_VISIBILITY` while built)."""
        UndoSite.setUp(self)
        self.site(*artifacts, old=True)

    def applies(self, steps: list, inverse: list, key: str, old: bool = False) -> None:
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        with OLD_VISIBILITY if old else contextlib.nullcontext():
            out = self.run_artifact(art, key)
        self.assertEqual(out["status"], "applied", out)
        self.revision += 1

    def failed(self, steps: list, inverse: list, key: str, at: int | None) -> dict:
        """`steps` run with a fault before step `at` (None: after every step, at the reconcile); compensated, ready."""
        art = artifact(steps, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision))
        if at is None:  # every step ran; a post-condition that holds is failed by the fault
            art = bpl027.seal({**art, "postConditions": [{"id": "pc_001", "check": "exists", "pointer": "/entities/customer"}]})
            self.adapter.fault("reconcile")
        else:
            self.adapter.fault("execute", step_seq=at)
        out = self.run_artifact(art, key)
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        return out

    def assert_no_new_read(self, before: set, lost: set = frozenset()) -> None:
        """No role outside a rule reads the ruled field when it did not before (`owner`, listed in every rule here, may
        read a column the run added); the reads any role lost are exactly `lost` (named)."""
        after = read_map(self.eng)
        self.assertEqual({r for r in after - before if r[0] != LISTED}, set(),
                         "a failed run gave a role a read of a closed field")
        self.assertEqual(before - after, set(lost), "a read was lost without being named")


# ------------------------------------------------------------------------------------------------ the reviewer's case
REVIEWER_PLAN = [field_add(1, LATER), field_add(2, OTHER), role_up(3, role("viewer", "customer", "secret", "other")),
                 role_up(4, role("mgr", "customer", "later", "secret", "other", scope="company")), wh_down(5)]
REVIEWER_INVERSE = [WH_BACK, role_up(2, MGR_LATER), role_up(3, VIEWER_HIDES), quarantine(4, OTHER), quarantine(5, LATER)]
REVIEWER_BUILT = [field_add(1), role_up(2, VIEWER_HIDES), role_up(3, MGR_LATER), role_up(4, OWNER)]


class TestM1TheReviewersCase(_Site):
    """`secret` is for `owner`; `viewer` hides it; `mgr` (company) hides only `later`, which `customer` does not hold, so
    the engine withholds its grant and `mgr` reads nothing. The plan adds `later` and `other` and writes both roles."""

    def setUp(self) -> None:
        self.build(REVIEWER_BUILT)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_vat_number"))
        self.assertTrue(can_read(self.eng, "bp-owner", "Customer", "custom_secret"))

    def test_the_plan_succeeding_keeps_secret_closed(self) -> None:
        self.applies(REVIEWER_PLAN, REVIEWER_INVERSE, "idemp_c353_m1_succeeds")
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))

    def test_fault_at_step_3_before_the_role_steps(self) -> None:
        before = read_map(self.eng)
        self.failed(REVIEWER_PLAN, REVIEWER_INVERSE, "idemp_c353_m1_fault_at_3", at=3)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "a failed run opened secret to mgr")
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_vat_number"), "the withheld grant was given")
        self.assert_no_new_read(before)

    def test_fault_at_step_5_after_the_role_steps(self) -> None:
        before = read_map(self.eng)
        self.failed(REVIEWER_PLAN, REVIEWER_INVERSE, "idemp_c353_m1_fault_at_5", at=5)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "a failed run opened secret to mgr")
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_vat_number"), "the withheld grant was given")
        self.assert_no_new_read(before)

    def test_the_record_keeps_each_role_as_written(self) -> None:
        held = self.adapter.store.get_site(bpl027.TENANT).config["roles"]
        self.failed(REVIEWER_PLAN, REVIEWER_INVERSE, "idemp_c353_m1_record", at=5)
        self.assertEqual(self.adapter.store.get_site(bpl027.TENANT).config["roles"], held)


# --------------------------------------------------------------------------------- a fault at every step of two plans
MGR_ALL = grants("mgr", ("customer", "later", "secret", "hush"), ("widget", "secret"), ("gadget", "g_secret"))
CLERK = role("clerk", "customer", "secret", "hush", scope="company")
ALL_PLAN = [ent_add(1, GADGET), ent_add(2, WIDGET), field_add(3, LATER), field_add(4, HUSH), role_up(5, CLERK),
            role_up(6, MGR_ALL), wh_down(7)]
ALL_INVERSE = [WH_BACK, role_up(2, MGR_LATER), role_disable(3, CLERK), quarantine(4, HUSH), quarantine(5, LATER),
               ent_quarantine(6, WIDGET), ent_quarantine(7, GADGET)]


class TestEveryStepEveryRoleEveryRuledField(_Site):
    """Brief (b): the fault at every step (and after the last one, at the reconcile) of the reviewer's plan and of a plan
    with an entity.add, an entity restore, a field restore and role.upsert of a new role and of a held one. For every
    role and every ruled field, what it reads after the compensation is what it read before the run."""

    def setUp(self) -> None:  # each subtest builds its own site
        pass

    def build_all(self) -> None:
        self.build([ent_add(1, WIDGET), field_add(2), field_add(3, HUSH), role_up(4, role("viewer", "customer", "secret",
                                                                                           "hush")),
                    role_up(5, MGR_LATER), role_up(6, OWNER)])
        self.applies([quarantine(1, HUSH), ent_quarantine(2, WIDGET)], [field_add(1, HUSH), ent_add(2, WIDGET)],
                     "idemp_c353_all_put_aside")

    def test_the_reviewers_plan(self) -> None:
        for at in [*range(1, len(REVIEWER_PLAN) + 1), None]:
            with self.subTest(at=at):
                self.build(REVIEWER_BUILT)
                before = read_map(self.eng)
                self.failed(REVIEWER_PLAN, REVIEWER_INVERSE, f"idemp_c353_reviewer_at_{at}", at)
                self.assert_no_new_read(before)

    def test_a_failed_rollback_of_the_reviewers_plan(self) -> None:
        """A failed rollback is a failed and compensated run too: the reviewer's plan applied, its rollback faulted at
        every step; its compensation applies the plan's steps again."""
        for at in range(1, len(REVIEWER_INVERSE) + 1):
            with self.subTest(at=at):
                self.build(REVIEWER_BUILT)
                fwd = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                               inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                                target=self.revision))
                self.assertEqual(self.run_artifact(fwd, f"idemp_c353_rb_fwd_{at}")["status"], "applied")
                before = read_map(self.eng)
                self.adapter.fault("execute", step_seq=at)
                out = self.rollback(fwd, f"idemp_c353_rb_back_{at}")
                self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
                self.assert_no_new_read(before)

    def test_a_plan_with_every_kind(self) -> None:
        self.build_all()
        self.applies(ALL_PLAN, ALL_INVERSE, "idemp_c353_all_succeeds")  # the plan itself is not blocked
        for at in [*range(1, len(ALL_PLAN) + 1), None]:
            with self.subTest(at=at):
                self.build_all()
                before = read_map(self.eng)
                self.failed(ALL_PLAN, ALL_INVERSE, f"idemp_c353_all_at_{at}", at)
                self.assert_no_new_read(before)


# ------------------------------------------------------------------------------------------- hidden on the engine only
LINES = {**entity("lines", ("qty", "integer")), "kind": "child", "fields": [SECRET]}  # its own type is a normal one


class TestAFieldHiddenOnTheEngineOnly(_Site):
    """The second branch of the clamp: `mgr` reads the type and is kept from `secret` on the engine only (written while
    `secret` was put aside, then `secret` put back on a site from before slice C). The record's `mgr` does not hide it;
    a failed run that writes `mgr` must not give it `secret` when the compensation writes it back. Also on the own type of
    an entity of kind child (`lines`), which the engine holds as a normal type."""

    def setUp(self) -> None:  # each case builds its own site
        pass

    def case(self, entity_id: str, doctype: str, other: str, key: str, clamp: bool = True) -> None:
        plain = role("mgr", entity_id, scope="company")
        built = [field_add(1), role_up(2, VIEWER_HIDES)] if entity_id == "customer" else [ent_add(1, LINES)]
        self.build(built)
        self.applies([role_up(1, plain), quarantine(2, SECRET, entity_id)], [field_add(1, SECRET, entity_id),
                                                                            role_disable(2, plain)], f"{key}_1")
        self.applies([field_add(1, SECRET, entity_id)], [quarantine(1, SECRET, entity_id)], f"{key}_2", old=True)
        self.assertFalse(can_read(self.eng, "bp-mgr", doctype, "custom_secret"))
        before = read_map(self.eng)
        steps = [role_up(1, role("mgr", entity_id, "secret", scope="company")), wh_down(2)]
        if not clamp:  # the clamp taken away: the read after the compensation alone must see the open field
            art = artifact(steps, base=revision(self.revision), target=self.revision + 1,
                           inverse=artifact([WH_BACK, role_up(2, plain)], kind="inverse",
                                            base=revision(self.revision + 1), target=self.revision))
            self.adapter.fault("execute", step_seq=2)
            with mock.patch.object(ChangeEngineAdapter, "_clamp_reads", staticmethod(lambda step, _b, _r: step)):
                out = self.run_artifact(art, f"{key}_fail")
            self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)
            return
        self.failed(steps, [WH_BACK, role_up(2, plain)], f"{key}_fail", at=2)
        self.assertFalse(can_read(self.eng, "bp-mgr", doctype, "custom_secret"))
        if other:
            self.assertTrue(can_read(self.eng, "bp-mgr", doctype, other), "the grant itself is kept")
        self.assert_no_new_read(before)

    def test_the_compensation_keeps_the_hide(self) -> None:
        self.case("customer", "Customer", "custom_vat_number", "idemp_c353_engine_only")

    def test_on_the_own_type_of_a_child_entity(self) -> None:
        self.case("lines", "Lines", "", "idemp_c353_engine_only_child")

    def test_the_read_after_sees_the_own_type_of_a_child_entity(self) -> None:
        self.case("lines", "Lines", "", "idemp_c353_engine_only_child_after", clamp=False)


# ------------------------------------------------------------------------------------- Low 2: a first-time entity.add
class TestL2AFirstTimeEntityAddOfARuledField(_Site):
    """Low 2 of the review: `supplier` (an engine type the site already holds) is added for the first time with the
    ruled `s_secret`, and `buyer`, which already reads the type, is to hide it. The run fails after the add, before the
    role step: the column stays on the engine, and the compensation writes `buyer` again on the engine with the hide
    (the rule of a field an executed `entity.add` added)."""

    def setUp(self) -> None:
        self.build([role_up(1, role("buyer", "supplier", scope="company"))])
        self.assertIn(("bp-buyer", "Supplier", 0, 1), [(r.get("role"), r.get("parent"), int(r.get("permlevel") or 0),
                                                       int(r.get("read") or 0))
                                                      for r in self.eng.current_site_db().rows["tabCustom DocPerm"].values()])

    def test_compensated_after_the_add(self) -> None:
        before = read_map(self.eng)
        self.failed([ent_add(1, SUPPLIER), role_up(2, role("buyer", "supplier", "s_secret", scope="company")), wh_down(3)],
                    [WH_BACK, role_up(2, role("buyer", "supplier", scope="company")), ent_quarantine(3, SUPPLIER)],
                    "idemp_c353_l2_entity_add", at=2)
        self.assertIn("/entities/supplier", self.adapter.store.get_site(bpl027.TENANT).retained)
        self.assertIsNotNone(self.eng.get_meta("Supplier").get_field("custom_s_secret"), "the column stays")
        self.assertFalse(can_read(self.eng, "bp-buyer", "Supplier", "custom_s_secret"))
        self.assert_no_new_read(before)

    def test_the_read_after_sees_a_field_the_add_brought(self) -> None:
        """The write that hides `s_secret` again taken away: the read after the compensation alone must know the rule of
        the field the executed `entity.add` brought, and fail the run closed."""
        self.adapter.fault("execute", step_seq=2)
        with mock.patch.object(ChangeEngineAdapter, "_rehide_added", lambda *a, **k: None):
            out = self.run_artifact(artifact(
                [ent_add(1, SUPPLIER), role_up(2, role("buyer", "supplier", "s_secret", scope="company")), wh_down(3)],
                base=revision(self.revision), target=self.revision + 1, inverse=artifact(
                    [WH_BACK, role_up(2, role("buyer", "supplier", scope="company")), ent_quarantine(3, SUPPLIER)],
                    kind="inverse", base=revision(self.revision + 1), target=self.revision)), "idemp_c356_l2_after")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)


# ------------------------------------------------------------------------------------------- the reads before and after
class TestTheReadsFailClosed(_Site):
    def setUp(self) -> None:
        self.build(REVIEWER_BUILT)

    def test_a_read_before_the_run_that_fails_ends_clean_before_any_write(self) -> None:
        held = read_map(self.eng)
        real_reads, real_rows, armed = ChangeEngineAdapter._closed_reads, FrappeRuntimeBackend._rule_rows, []

        def rows(f, doctype):  # the plan and the readiness check read the engine; only this read fails
            if armed:
                raise RuntimeError("engine down")
            return real_rows(f, doctype)

        def reads(adapter, *a):
            armed.append(1)
            return real_reads(adapter, *a)

        with mock.patch.object(FrappeRuntimeBackend, "_rule_rows", staticmethod(rows)), \
                mock.patch.object(ChangeEngineAdapter, "_closed_reads", reads):
            art = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                           inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                            target=self.revision))
            plan = self.call("plan", {"artifact": art})
            out = self.call("apply", {"idempotencyKey": "idemp_c353_read_fails", "artifact": art,
                                      "planToken": plan["planToken"], "approvals": APPROVALS})
        self.assertEqual((out["status"], out["error"]["code"], out["site"]["state"]),
                         ("failed_clean", "engine_unavailable", "ready"), out)
        self.assertIsNone(self.eng.get_meta("Customer").get_field("custom_later"), "a step ran")
        self.assertEqual(read_map(self.eng), held)

    def test_the_read_after_runs_only_when_a_step_took_effect(self) -> None:
        """The engine down after the read before the run: a fault at step 1 left the engine as it was, so the run still
        ends compensated and ready; at step 3 two steps took effect, and a read that fails ends recovery_required."""
        real_reads = ChangeEngineAdapter._closed_reads
        for at, want in ((1, ("compensated", "ready")), (3, ("recovery_required", "recovery_required"))):
            with self.subTest(at=at):
                self.build(REVIEWER_BUILT)
                calls = []

                def reads(adapter, *a):
                    calls.append(1)
                    if len(calls) > 1:
                        raise RuntimeError("engine down")
                    return real_reads(adapter, *a)

                art = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                               inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                                target=self.revision))
                self.adapter.fault("execute", step_seq=at)
                with mock.patch.object(ChangeEngineAdapter, "_closed_reads", reads):
                    out = self.run_artifact(art, f"idemp_c353_after_down_{at}")
                self.assertEqual((out["status"], out["site"]["state"]), want, out)

    def test_a_compensation_that_would_open_one_ends_recovery_required(self) -> None:
        """The read after the compensation, alone (the clamp taken away): a role that reads a closed field it did not read
        before fails the compensation closed, so a human decides (runbook)."""
        art = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                        target=self.revision))
        self.adapter.fault("execute", step_seq=5)
        with mock.patch.object(ChangeEngineAdapter, "_clamp_reads", staticmethod(lambda step, _b, _r: step)):
            out = self.run_artifact(art, "idemp_c353_after_read")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)



# ------------------------------------------------------------------- round 2: a rollback that finishes is held too
class TestRound2ARollbackThatFinishes(_Site):
    """A rollback that finishes is held to what each role read right before it or right before the plan it undoes: a
    closed field a role read at neither moment is hidden from it as well (a grant the plan took away comes back), and a
    read before finalize stops the rollback `recovery_required` if a role reads one anyway."""

    def setUp(self) -> None:  # each test builds its own site
        pass

    def fwd(self, steps: list, inverse: list) -> dict:
        return artifact(steps, base=revision(self.revision), target=self.revision + 1,
                        inverse=artifact(inverse, kind="inverse", base=revision(self.revision + 1), target=self.revision))

    def record(self) -> dict:
        cfg = self.adapter.store.get_site(bpl027.TENANT).config
        return {"roles": cfg["roles"], "entities": cfg["entities"]}

    def rolled_back(self, fwd: dict, key: str) -> dict:
        out = self.rollback(fwd, key)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        return out

    def test_the_reviewers_plan_rolled_back(self) -> None:
        self.build(REVIEWER_BUILT)
        held, plan_reads = self.record(), read_map(self.eng)
        fwd = self.fwd(REVIEWER_PLAN, REVIEWER_INVERSE)
        self.assertEqual(self.run_artifact(fwd, "idemp_c353_r2_fwd")["status"], "applied")
        before = read_map(self.eng)
        self.rolled_back(fwd, "idemp_c353_r2_back")
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "the rollback opened secret to mgr")
        self.assert_no_new_read(before)  # nothing gained, nothing lost against the reads before the rollback
        # nor against the reads before the plan (`owner`, listed, reads the `other` column the plan left on the engine)
        self.assertEqual({r for r in read_map(self.eng) - plan_reads if r[0] != LISTED}, set())
        self.assertEqual(self.record(), held, "the record is not the one before the plan")
        # the site is back at the plan's base revision: a later plan applies on top of it
        wh_b = {"id": "wh_b", "kind": "warehouse", "labels": {"en": "b"}}
        self.applies([full_step(1, "location.upsert", "/locations/wh_b", wh_b, 3)],
                     [full_step(1, "location.disable", "/locations/wh_b", wh_b, 17)], "idemp_c353_r2_next")

    def test_no_moment_of_the_rollback_opens_it(self) -> None:
        """Read after every engine write of the rollback (and of the compensation of one that fails in the middle)."""
        real = FrappeRuntimeBackend.execute_step
        for at in (None, 3):
            with self.subTest(at=at):
                self.build(REVIEWER_BUILT)
                fwd = self.fwd(REVIEWER_PLAN, REVIEWER_INVERSE)
                self.assertEqual(self.run_artifact(fwd, f"idemp_c353_r2_win_fwd_{at}")["status"], "applied")
                seen = []

                def spy(backend, tenant, step, **kw):
                    real(backend, tenant, step, **kw)
                    seen.append(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))

                if at is not None:
                    self.adapter.fault("execute", step_seq=at)
                with mock.patch.object(FrappeRuntimeBackend, "execute_step", spy):
                    out = self.rollback(fwd, f"idemp_c353_r2_win_back_{at}")
                self.assertEqual(out["status"], "applied" if at is None else "compensated", out)
                self.assertTrue(seen)
                self.assertNotIn(True, seen, "mgr read secret while the rollback ran")

    def test_a_grant_the_plan_took_away_comes_back(self) -> None:
        """No loss of a rightful read: the plan takes `viewer`'s grant on `customer` away; its rollback gives it back,
        as before the plan."""
        self.build([field_add(1), role_up(2, VIEWER_HIDES)])
        held = perm_rows(self.eng)
        self.assertTrue(can_read(self.eng, "bp-viewer", "Customer", "custom_vat_number"))
        fwd = self.fwd([role_up(1, role("viewer", "supplier"))], [role_up(1, VIEWER_HIDES)])
        self.assertEqual(self.run_artifact(fwd, "idemp_c353_r2_rightful_fwd")["status"], "applied")
        self.assertFalse(can_read(self.eng, "bp-viewer", "Customer", "custom_vat_number"))
        self.rolled_back(fwd, "idemp_c353_r2_rightful_back")
        self.assertTrue(can_read(self.eng, "bp-viewer", "Customer", "custom_vat_number"), "a rightful read was lost")
        self.assertFalse(can_read(self.eng, "bp-viewer", "Customer", "custom_secret"))
        self.assertEqual([r for r in perm_rows(self.eng) if r[1] == "Customer"], [r for r in held if r[1] == "Customer"])

    def test_a_grant_the_engine_withheld_is_given_on_a_rollback_with_its_hide(self) -> None:
        """No grant is left out on a rollback: `mgr` held no rule on `customer` (its grant withheld); a plan adds `later`,
        and a hand-made inverse writes `mgr` again, now placeable. It reads `customer` (not a closed field) but not
        `secret`, which it read at neither moment."""
        self.build(REVIEWER_BUILT)
        self.assertEqual([r for r in perm_rows(self.eng) if r[0] == "bp-mgr"], [])
        fwd = self.fwd([field_add(1, LATER)], [role_up(1, MGR_LATER), quarantine(2, LATER)])
        with OLD_VISIBILITY:
            self.assertEqual(self.run_artifact(fwd, "idemp_c356_withheld_fwd")["status"], "applied")
        self.assertEqual([r for r in perm_rows(self.eng) if r[0] == "bp-mgr"], [])
        self.rolled_back(fwd, "idemp_c356_withheld_back")
        self.assertTrue(can_read(self.eng, "bp-mgr", "Customer", "custom_vat_number"), "the grant was left out")
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))

    def test_a_rollback_without_closed_fields_changes_nothing(self) -> None:
        """No ruled field on the site: the rollback reads nothing more and the engine's rules come back as they were."""
        self.build([])
        held = perm_rows(self.eng)
        note = {"id": "note", "type": "string", "labels": {"en": "note"}}
        fwd = self.fwd([field_add(1, note), role_up(2, role("clerk", "customer", "note", scope="company"))],
                       [role_disable(1, role("clerk", "customer", "note", scope="company")), quarantine(2, note)])
        self.assertEqual(self.run_artifact(fwd, "idemp_c353_r2_plain_fwd")["status"], "applied")
        real, given = ChangeEngineAdapter._clamp_reads, []

        def clamp(step, before, ruled, drop=True, kept=None):
            out = real(step, before, ruled, drop, kept)
            given.append(out is step)
            return out

        with mock.patch.object(ChangeEngineAdapter, "_clamp_reads", staticmethod(clamp)):
            self.rolled_back(fwd, "idemp_c353_r2_plain_back")
        self.assertTrue(given)
        self.assertNotIn(False, given, "the rollback's role step was changed with no closed field on the site")
        self.assertEqual(perm_rows(self.eng), held)

    def test_the_read_before_finalize_alone_stops_it(self) -> None:
        """The clamp taken away: the read before finalize sees `mgr` read `secret` and ends the rollback recovery_required."""
        self.build(REVIEWER_BUILT)
        fwd = self.fwd(REVIEWER_PLAN, REVIEWER_INVERSE)
        self.assertEqual(self.run_artifact(fwd, "idemp_c353_r2_forced_fwd")["status"], "applied")
        with mock.patch.object(ChangeEngineAdapter, "_rollback_role_step",
                               lambda adapter, site, step, rules, *_: adapter._engine_role_step(site, step, rules)):
            out = self.rollback(fwd, "idemp_c353_r2_forced_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)


# ------------------------------------------- round 2: the read right before the rollback, or right before the plan
CLERK = role("clerk", "customer", scope="company")  # on a site from before slice C: reads `secret`
CLERK_HIDES = role("clerk", "customer", "secret", scope="company")
CLERK_PLAN, CLERK_INVERSE = [role_up(1, CLERK_HIDES), wh_down(2)], [WH_BACK, role_up(2, CLERK)]
NEUTRAL = ("frappe", "erpnext", "doctype", "custom docperm")  # never in what the adapter writes about a closed field


class TestRound2EitherMomentGivesItBack(_Site):
    """After a rollback a role reads a closed field only if it read it right before the rollback, or right before the plan
    the rollback undoes (the read the apply saved with its intent). `clerk` read `secret` before a plan that hid it: the
    rollback gives it back. Fails closed: with no saved read, or one that does not read as written, only the read right
    before the rollback counts, the rollback still finishes, and the field kept hidden is named in a warning."""

    def setUp(self) -> None:
        self.build([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, CLERK)])
        self.assertTrue(can_read(self.eng, "bp-clerk", "Customer", "custom_secret"))
        self.fwd = artifact(CLERK_PLAN, base=revision(self.revision), target=self.revision + 1,
                            inverse=artifact(CLERK_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                             target=self.revision))

    def intents(self, tenant: str = bpl027.TENANT) -> list:
        return [(op, json.loads(raw)) for op, raw in self.adapter.store.prepare_intents(tenant, self.fwd["artifactId"])]

    def back(self, key: str, read: bool) -> dict:
        self.assertFalse(can_read(self.eng, "bp-clerk", "Customer", "custom_secret"), "the plan did not hide it")
        out = self.rollback(self.fwd, key)
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(can_read(self.eng, "bp-clerk", "Customer", "custom_secret"), read)
        self.assertFalse(can_read(self.eng, "bp-viewer", "Customer", "custom_secret"))
        return out

    def test_the_read_before_the_plan_alone_gives_it_back(self) -> None:
        held = perm_rows(self.eng)
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_plan_fwd")["status"], "applied")
        self.assertEqual([p["closedReads"] for _, p in self.intents()], [[["clerk", "customer", "secret"]]])
        self.back("idemp_c356_plan_back", read=True)
        self.assertEqual(perm_rows(self.eng), held, "the engine's rules are not the ones before the plan")

    def test_the_read_before_the_rollback_alone_keeps_it(self) -> None:
        """`mgr` hides only `later`, which the type does not hold, so it reads nothing; a plan that adds `later` and writes
        `mgr` again (on a site from before slice C) lets its grant through and it reads `secret`. That read is the one right before the
        rollback only: the rollback, which writes `mgr` again, keeps it and finishes."""
        self.build(REVIEWER_BUILT)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))
        fwd = artifact([field_add(1, LATER), role_up(2, MGR_LATER)], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([role_up(1, MGR_LATER), quarantine(2, LATER)], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        with OLD_VISIBILITY:
            self.assertEqual(self.run_artifact(fwd, "idemp_c356_rb_fwd")["status"], "applied")
        self.assertTrue(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))
        out = self.rollback(fwd, "idemp_c356_rb_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertTrue(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "a read before the rollback was lost")

    def test_no_saved_read_keeps_it_hidden_and_says_so(self) -> None:
        """An apply that saved no read (its record of the site kept): the rollback finishes, `secret` stays hidden from
        `clerk`, and a warning names the role, entity and field only, in neutral words."""
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_none_fwd")["status"], "applied")
        for op, payload in self.intents():  # the intent with no saved read (the record of the site before is kept: an
            # apply with no record at all and a role in its undo is refused before any write, see test_bpl_033_undo_says_so)
            self.adapter.store.save_prepare_intent(op, bpl027.TENANT, self.fwd["artifactId"],
                                                   {k: v for k, v in payload.items() if k != "closedReads"})
        with self.assertLogs("change_engine.adapter.engine", "WARNING") as logs:
            self.back("idemp_c356_none_back", read=False)
        said = [m for m in logs.output if "kept a closed field hidden" in m]
        self.assertEqual(len(said), 1, logs.output)
        self.assertIn("('clerk', 'customer', 'secret')", said[0])
        self.assertFalse([w for w in NEUTRAL if w in said[0].lower()], said[0])

    def test_an_unreadable_saved_read_keeps_it_hidden(self) -> None:
        """A row of the apply's intents that does not read as written, next to the good one: none is used. Since fix round
        1 of #1188 (Medium 1, contract 5.7) a row that does not parse, or is no document, refuses the rollback before any
        write, as the record the apply kept for its undo cannot be read either."""
        bad = ("not json", "[]", {"closedReads": "x"}, {"closedReads": [["clerk", "customer"]]},
               {"closedReads": [["clerk", "customer", 3]]}, {"closedReads": None})
        for shape in bad:
            with self.subTest(shape=shape):
                self.setUp()
                self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_bad_fwd")["status"], "applied")
                (_op, payload), = self.intents()
                raw = shape if isinstance(shape, str) else json.dumps({**payload, **shape})
                self.adapter.store.conn.execute(
                    "INSERT INTO adapter_prepare_intents (operation_id, tenant_id, artifact_id, payload_json, status)"
                    " VALUES (?, ?, ?, ?, 'PREPARED')", ("op_damaged", bpl027.TENANT, self.fwd["artifactId"], raw))
                if isinstance(shape, str):
                    out = self.rollback(self.fwd, "idemp_c356_bad_back")
                    self.assertEqual((out["status"], out["error"]["code"], out["error"]["details"]["reasonCode"],
                                      out["site"]["state"]), ("rejected", "rollback_not_possible", "undo_incomplete",
                                                              "ready"), out)
                    self.assertFalse(can_read(self.eng, "bp-clerk", "Customer", "custom_secret"), "nothing was written")
                    continue
                with self.assertLogs("change_engine.adapter.engine", "WARNING"):
                    self.back("idemp_c356_bad_back", read=False)

    def test_another_tenants_saved_read_is_never_used(self) -> None:
        """The reviewer's plan, whose apply saved that `mgr` read nothing; another tenant's row for the same artifact says
        it read `secret` (the only row once this tenant's is gone): never read, so `secret` stays hidden from `mgr`."""
        self.build(REVIEWER_BUILT)
        fwd = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                        target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c356_tenant_fwd")["status"], "applied")
        self.adapter.store.conn.execute("DELETE FROM adapter_prepare_intents WHERE artifact_id = ?", (fwd["artifactId"],))
        self.adapter.store.save_prepare_intent("op_other_tenant", "t_other_tenant", fwd["artifactId"], {
            "operation": "apply", "finalized": True, "closedReads": [["mgr", "customer", "secret"]]})
        # with no row of this tenant the apply has no record either, and its role undo is refused before any write
        # (test_bpl_033_undo_says_so); that check is set aside here, as this test is about whose saved read is used
        with mock.patch.object(ChangeEngineAdapter, "_undo_leaves", lambda *_a: []):
            out = self.rollback(fwd, "idemp_c356_tenant_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"), "another tenant's read was used")

    def test_a_replayed_apply_saves_nothing_new(self) -> None:
        inp = {"idempotencyKey": "idemp_c356_replay_fwd", "artifact": self.fwd, "approvals": APPROVALS,
               "planToken": self.call("plan", {"artifact": self.fwd})["planToken"]}
        self.assertEqual(self.call("apply", inp)["status"], "applied")
        saved = self.intents()
        res = self.adapter.call("apply", bpl027.ctx(), inp)
        self.assertTrue(res["ok"] and res["replayed"], res)
        self.assertEqual(self.intents(), saved)
        self.back("idemp_c356_replay_back", read=True)

    def test_an_apply_that_failed_first_then_applied(self) -> None:
        self.failed(CLERK_PLAN, CLERK_INVERSE, "idemp_c356_first_fails", at=2)
        self.assertTrue(can_read(self.eng, "bp-clerk", "Customer", "custom_secret"))
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_then_applies")["status"], "applied")
        self.assertEqual(sorted(p.get("finalized", False) for _, p in self.intents()), [False, True])
        chosen, _ = self.adapter._saved_reads(bpl027.TENANT, self.fwd["artifactId"])
        self.assertEqual([op for op, _ in chosen], [op for op, p in self.intents() if p.get("finalized")])
        self.back("idemp_c356_then_back", read=True)

    def test_a_rollback_that_failed_then_one_that_finishes(self) -> None:
        """The first rollback fails and is compensated (the plan's state again): the saved read is still there for the
        second one."""
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_twice_fwd")["status"], "applied")
        self.adapter.fault("execute", step_seq=2)
        out = self.rollback(self.fwd, "idemp_c356_twice_back_1")
        self.assertEqual((out["status"], out["site"]["state"]), ("compensated", "ready"), out)
        self.back("idemp_c356_twice_back_2", read=True)

    def test_two_saved_reads_count_only_what_both_found(self) -> None:
        """Two finished, not undone applies of the artifact (none expected): only a read both found is given back."""
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_two_fwd")["status"], "applied")
        (_op, payload), = self.intents()
        self.adapter.store.save_prepare_intent("op_second", bpl027.TENANT, self.fwd["artifactId"],
                                               {**payload, "closedReads": []})
        self.back("idemp_c356_two_back", read=False)

    def test_no_warning_when_the_plan_saved_its_read(self) -> None:
        """The reviewer's plan: `secret` is kept from `mgr` (read at neither moment) with the saved read there: no warning."""
        self.build(REVIEWER_BUILT)
        fwd = artifact(REVIEWER_PLAN, base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact(REVIEWER_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                        target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c356_quiet_fwd")["status"], "applied")
        with mock.patch("change_engine.adapter.engine._LOGGER") as log:
            out = self.rollback(fwd, "idemp_c356_quiet_back")
        self.assertEqual(out["status"], "applied", out)
        self.assertFalse(can_read(self.eng, "bp-mgr", "Customer", "custom_secret"))
        self.assertEqual([c for c in log.warning.call_args_list if "kept a closed field" in str(c)], [])

    def test_applied_again_after_its_rollback(self) -> None:
        """Applied, rolled back (its saved read is then spent), applied again and rolled back: the second rollback holds
        to the second apply's read alone."""
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_again_fwd_1")["status"], "applied")
        self.back("idemp_c356_again_back_1", read=True)
        (first, payload), = self.intents()
        self.assertIs(payload.get("undone"), True)
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_again_fwd_2")["status"], "applied")
        chosen, _ = self.adapter._saved_reads(bpl027.TENANT, self.fwd["artifactId"])
        self.assertEqual([op for op, _ in chosen], [op for op, p in self.intents() if op != first])
        self.back("idemp_c356_again_back_2", read=True)


ORDER = with_relations(entity("order", ("memo", "string")), child_lines("lines"))  # holds `lines` (and its `secret`)
MGR_ORDER = role("mgr", "order", "later", scope="company")  # hides a field `order` does not hold: grant withheld


class TestRound2AFieldHeldAsAChild(_Site):
    """A hide on the holder cannot close a field of its child: a rollback that would give a role a grant on the holder
    (a hand-made inverse writes `mgr` again once `later` is there), where the role read the child's `secret` at neither
    moment, leaves that grant out, and finishes."""

    def held(self, *steps: dict) -> None:
        UndoSite.setUp(self)
        with OLD_VISIBILITY:
            self.legacy_site([[ent_add(3, entity("customer", ("vat_number", "string")))], [ent_add(1, LINES), ent_add(2, ORDER)],
                              list(steps)], old_code=True)

    def test_a_reader_of_the_holder_before_the_plan_gets_it_back(self) -> None:
        """`clerk` read `order`, and so the child's `secret`, before a plan that moved its grant to `customer`: the read
        through the holder is saved, and the rollback gives the grant on `order` back."""
        self.held(role_up(1, role("clerk", "order", scope="company")))
        order_reads = lambda: [r for r in perm_rows(self.eng) if r[:3] == ("bp-clerk", "Order", 0)]  # noqa: E731
        held = order_reads()
        self.assertTrue(held)
        fwd = artifact([role_up(1, role("clerk", "customer", scope="company"))], base=revision(self.revision),
                       target=self.revision + 1,
                       inverse=artifact([role_up(1, role("clerk", "order", scope="company"))], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c356_holder_reader_fwd")["status"], "applied")
        self.assertEqual(order_reads(), [])
        out = self.rollback(fwd, "idemp_c356_holder_reader_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(order_reads(), held, "a read through the holder before the plan was not given back")

    def test_a_holder_grant_left_out_with_no_saved_read_is_named(self) -> None:
        """The same reader, but the apply saved no read (its record of the site kept): the grant on `order` is left out,
        the rollback finishes, and the warning names `clerk`, `lines` and `secret`."""
        self.held(role_up(1, role("clerk", "order", scope="company")))
        fwd = artifact([role_up(1, role("clerk", "customer", scope="company"))], base=revision(self.revision),
                       target=self.revision + 1,
                       inverse=artifact([role_up(1, role("clerk", "order", scope="company"))], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c356_holder_none_fwd")["status"], "applied")
        for op, raw in self.adapter.store.prepare_intents(bpl027.TENANT, fwd["artifactId"]):
            payload = json.loads(raw)
            self.adapter.store.save_prepare_intent(op, bpl027.TENANT, fwd["artifactId"],
                                                   {k: v for k, v in payload.items() if k != "closedReads"})
        with self.assertLogs("change_engine.adapter.engine", "WARNING") as logs:
            out = self.rollback(fwd, "idemp_c356_holder_none_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual([r for r in perm_rows(self.eng) if r[:3] == ("bp-clerk", "Order", 0)], [])
        said = [m for m in logs.output if "kept a closed field hidden" in m]
        self.assertEqual(len(said), 1, logs.output)
        self.assertIn("('clerk', 'lines', 'secret')", said[0])

    def test_the_holder_grant_is_left_out(self) -> None:
        self.held(role_up(1, MGR_ORDER))
        order_reads = lambda: [r for r in perm_rows(self.eng) if r[:3] == ("bp-mgr", "Order", 0)]  # noqa: E731
        self.assertEqual(order_reads(), [])
        fwd = artifact([field_add(1, LATER, "order")], base=revision(self.revision), target=self.revision + 1,
                       inverse=artifact([role_up(1, MGR_ORDER), quarantine(2, LATER, "order")], kind="inverse",
                                        base=revision(self.revision + 1), target=self.revision))
        self.assertEqual(self.run_artifact(fwd, "idemp_c356_holder_fwd")["status"], "applied")
        self.assertEqual(order_reads(), [])
        out = self.rollback(fwd, "idemp_c356_holder_back")
        self.assertEqual((out["status"], out["site"]["state"]), ("applied", "ready"), out)
        self.assertEqual(order_reads(), [], "the rollback let mgr read the holder, and so the child's secret")


class TestRound2AFailureAfterTheSteps(_Site):
    """What round 2 adds after the steps took effect (the read before a rollback's finalize, the `finalized` mark of an
    apply, the `undone` mark of a rollback) can fail: the run then ends `recovery_required`, never `failed_clean` or
    `ready`."""

    def setUp(self) -> None:
        self.build([field_add(1), role_up(2, VIEWER_HIDES), role_up(3, CLERK)])
        self.fwd = artifact(CLERK_PLAN, base=revision(self.revision), target=self.revision + 1,
                            inverse=artifact(CLERK_INVERSE, kind="inverse", base=revision(self.revision + 1),
                                             target=self.revision))

    def assert_blocked(self, out: dict) -> None:
        self.assertEqual((out["status"], out["site"]["state"]), ("recovery_required", "recovery_required"), out)

    def failing_mark(self, key: str):
        real = type(self.adapter.store).save_prepare_intent

        def save(store, op, tenant, art, payload):
            if payload.get(key):
                raise RuntimeError("store down")
            return real(store, op, tenant, art, payload)
        return mock.patch.object(type(self.adapter.store), "save_prepare_intent", save)

    def test_the_finalized_mark_fails(self) -> None:
        with self.failing_mark("finalized"):
            self.assert_blocked(self.run_artifact(self.fwd, "idemp_c356_mark_fin"))

    def test_the_undone_mark_fails(self) -> None:
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_mark_undone_fwd")["status"], "applied")
        with self.failing_mark("undone"):
            self.assert_blocked(self.rollback(self.fwd, "idemp_c356_mark_undone_back"))

    def test_the_read_before_finalize_fails(self) -> None:
        self.assertEqual(self.run_artifact(self.fwd, "idemp_c356_read_fin_fwd")["status"], "applied")
        real, calls = ChangeEngineAdapter._closed_reads, []

        def reads(adapter, *a):
            calls.append(1)
            if len(calls) > 1:
                raise RuntimeError("engine down")
            return real(adapter, *a)

        with mock.patch.object(ChangeEngineAdapter, "_closed_reads", reads):
            self.assert_blocked(self.rollback(self.fwd, "idemp_c356_read_fin_back"))
