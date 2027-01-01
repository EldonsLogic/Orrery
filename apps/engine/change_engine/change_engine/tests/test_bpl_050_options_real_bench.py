"""BPL-050 on the pinned bench: option and field order changes through the whole engine adapter, on a real site.

On a type the adapter makes for this class (`bpl050_gadget_<run>`, a select field `size` and two text fields), through
`ChangeEngineAdapter` over `FrappeRuntimeBackend`, every check reading the engine itself (the field's options and the
type's field order), never only the adapter's record:
- a reorder of the options and its rollback;
- a reorder of the fields and its rollback;
- a removal of two options, in the shape the compiler emits for it today (a derived reorder both ways, forward
  [reorder, quarantine, quarantine], inverse [add, add, reorder]): apply, rollback and a compensation;
- a removal of one option together with a derived reorder both ways: the option leaves the engine list, the stored
  record keeps its value, and the rollback puts the option back in its former place;
- a single removal in the shape the compiler emits for it (a derived reorder both ways, ADR-0196: forward [reorder,
  quarantine], inverse [add, reorder], with the compiler's post-conditions both ways), of a middle and of the last
  option: apply and rollback, each read on the engine;
- a re-add of that option by a later change after its quarantine: it keeps its former place; then both roll back;
- a fault after every step ran: the compensation leaves the engine list exactly as before;
- an older artifact of a single removal (forward quarantine, inverse add with no reorder, as the compiler emitted before
  ADR-0196): refused at plan, with no effect;
- an option step on a type the engine does not hold: refused at plan (`subject_missing`), never an error.

The backend runs in whatever environment the bench gives it. The runner does not set `CHANGE_ENGINE_ENV`, so in CI the
backend counts as production: this class is the proof that lets the option kinds run outside dev and test.

Same skip and fail-closed rules as the CE-SEC-005 live suites (RealBenchTestCase, `CE_SEC_005_REAL_BENCH=1`). Synthetic
data only; everything made here is removed after, by its exact name.
"""
from __future__ import annotations

import copy
import tempfile
import unittest

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from change_engine.adapter import ADAPTER_ID, ChangeEngineAdapter, FrappeRuntimeBackend, FrappeSiteResolver
    from change_engine.adapter.frappe_backend import _sanitize_custom_fieldname
    from change_engine.adapter.mapping import entity_to_doctype
    from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027

LABELS = {"en": "x", "ar": "x"}
SIZES = ["small", "medium", "large"]
APPROVE = {"changeApproved": "01J00000000000000000000010", "gateApproved": "01J00000000000000000000011"}
ROLLBACK = {"rollbackApproved": "01J00000000000000000000060", "gateApproved": "01J00000000000000000000061"}


def revision(n: int) -> dict:
    return {"hash": "sha256:" + str(n) * 64, "revision": n}


class TestBpl050OptionsOnBench(_sec005_bench.RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tag = cls._run_tag
        cls.tenant = cls._site_tenant_id(f"t_bpl050_{tag}")
        cls.entity = f"bpl050_gadget_{tag}"
        cls.doctype = entity_to_doctype(cls.entity)
        cls.size = _sanitize_custom_fieldname("size")
        cls.records: list[str] = []
        cls.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={cls.tenant: cls._site}),
                                           sites_path=cls._sites_path)
        cls.db_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.db_dir.cleanup)
        cls.adapter = ChangeEngineAdapter(environment="test", frappe_backend=cls.backend, test_hooks=True,
                                          db_path=f"{cls.db_dir.name}/adapter.sqlite")
        cls._drop_site_state(cls.tenant)
        prov = cls.adapter.call("provision_site", cls.ctx("prov"), {
            "idempotencyKey": f"prov_bpl050_{tag}", "engineTarget": {"adapter": ADAPTER_ID, "versionSet": "set-example"},
            "blueprintId": "bp-offline", "siteClass": "sandbox", "countryPack": "sa"})
        assert prov["ok"], prov
        definition = {"id": cls.entity, "kind": "master", "labels": LABELS, "fields": [
            {"id": "size", "type": "select", "labels": LABELS,
             "options": [{"value": v, "labels": {"en": v, "ar": v}} for v in SIZES]},
            {"id": "note", "type": "string", "labels": LABELS},
            {"id": "code", "type": "string", "labels": LABELS}]}
        first = cls.art([cls.step(1, "entity.add", f"/entities/{cls.entity}", 4, {"definition": definition},
                                  impact="data_shape", ddl="additive")], None, base=None)
        out = cls.run_op("apply", first, "first")
        assert out["status"] == "applied", out
        frappe.set_user("Administrator")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "doctype", None):
                frappe.set_user("Administrator")
                for name in cls.records:
                    if frappe.db.exists(cls.doctype, name):
                        frappe.delete_doc(cls.doctype, name, ignore_permissions=True, force=True)
                for setter in frappe.get_all("Property Setter", filters={"doc_type": cls.doctype}, pluck="name"):
                    frappe.delete_doc("Property Setter", setter, ignore_permissions=True, force=True)
                for field in frappe.get_all("Custom Field", filters={"dt": cls.doctype}, pluck="name"):
                    frappe.delete_doc("Custom Field", field, ignore_permissions=True, force=True)
                if frappe.db.exists("DocType", cls.doctype):
                    frappe.delete_doc("DocType", cls.doctype, ignore_permissions=True, force=True)
                frappe.clear_cache(doctype=cls.doctype)
                frappe.db.commit()
                cls._drop_site_state(cls.tenant)
        finally:
            super().tearDownClass()

    # ------------------------------------------------------------------ helpers
    @classmethod
    def ctx(cls, suffix: str) -> dict:
        return {**_sec005_bench._adapter_ctx(cls.tenant, f"bpl050_{suffix}"), "contractVersion": "0.3.0"}

    @classmethod
    def step(cls, seq: int, kind: str, pointer: str, phase: int, params: dict, *, impact: str = "config",
             ddl: str = "none", derived: list | None = None) -> dict:
        head, _, last = pointer.rpartition("/")
        if kind.startswith("option.") and kind != "option.reorder":
            subject = {"kind": "option", "id": last, "parents": [{"kind": "entity", "id": cls.entity},
                                                                 {"kind": "field", "id": "size"}]}
        elif kind == "option.reorder":
            subject = {"kind": "field", "id": "size", "parents": [{"kind": "entity", "id": cls.entity}]}
        elif kind == "field.reorder":
            subject = {"kind": "entity", "id": cls.entity, "parents": []}
        else:
            subject = {"kind": kind.split(".")[0], "id": last, "parents": []}
        out = {"seq": seq, "phase": phase, "kind": kind, "subject": subject, "pointer": pointer, "impact": impact,
               "ddlImpact": ddl, "reversible": True, "params": params, "sourceOps": [] if derived else [pointer]}
        if derived:
            out["derivedFrom"] = sorted(derived)
        return out

    @classmethod
    def art(cls, steps: list, back: list | None, *, base: int | None = 1, checks: list | None = None,
            back_checks: list | None = None) -> dict:
        """A sealed 0.3.0 artifact (no components) from revision `base` to the next, with `back` as its inverse and
        `checks` (and `back_checks` for the inverse) as its post-conditions."""
        target = 1 if base is None else base + 1
        skeleton = bpl027.TestBpl027Offline._two_warehouse_artifact({"adapter": ADAPTER_ID, "versionSet": "set-example"})
        inverse = None
        if back is not None:
            inverse = copy.deepcopy(skeleton)
            inverse.update(artifactSchema="0.3.0", kind="inverse", components=[], inverse=None,
                           steps=[dict(s, seq=i) for i, s in enumerate(back, 1)])
            if back_checks is not None:
                inverse["postConditions"] = back_checks
            inverse["blueprint"] = {**inverse["blueprint"], "base": revision(target), "target": revision(base)}
        art = copy.deepcopy(skeleton)
        art.update(artifactSchema="0.3.0", components=[], inverse=inverse, postConditions=checks or [],
                   steps=[dict(s, seq=i) for i, s in enumerate(steps, 1)])
        art["blueprint"] = {**art["blueprint"], "base": None if base is None else revision(base), "target": revision(target)}
        return bpl027.seal(art)

    @classmethod
    def run_op(cls, op: str, art: dict, key: str) -> dict:
        key = f"bpl050_{key}_{cls._run_tag}"
        if op == "apply":
            plan = cls.adapter.call("plan", cls.ctx(key + "_plan"), {"artifact": art})
            assert plan["ok"], plan
            res = cls.adapter.call("apply", cls.ctx(key), {"idempotencyKey": key, "artifact": art,
                                                           "planToken": plan["result"]["planToken"], "approvals": APPROVE})
        else:
            res = cls.adapter.call("rollback", cls.ctx(key), {"idempotencyKey": key, "forwardArtifact": art,
                                                              "reason": "owner_request", "approvals": ROLLBACK})
        frappe.set_user("Administrator")
        assert res["ok"], res
        return res["result"]

    @property
    def opts(self) -> str:
        return f"/entities/{self.entity}/fields/size/options"

    def reorder(self, order: list, previous: list, derived: list | None = None, impact: str = "config") -> dict:
        return self.step(1, "option.reorder", self.opts, 6, {"order": order, "previousOrder": previous}, derived=derived,
                         impact=impact)

    def add(self, value: str) -> dict:
        return self.step(1, "option.add", f"{self.opts}/{value}", 5,
                         {"definition": {"value": value, "labels": {"en": value, "ar": value}}})

    def quarantine(self, value: str) -> dict:
        return self.step(1, "option.quarantine", f"{self.opts}/{value}", 15,
                         {"definition": {"value": value, "labels": {"en": value, "ar": value}}}, impact="destructive")

    def engine_options(self) -> list[str]:
        """The options as the engine itself holds them, read fresh."""
        frappe.clear_cache(doctype=self.doctype)
        raw = frappe.get_meta(self.doctype).get_field(self.size).options
        return raw.split("\n") if raw else []

    def engine_fields(self) -> list[str]:
        frappe.clear_cache(doctype=self.doctype)
        names = {_sanitize_custom_fieldname(k) for k in ("size", "note", "code")}
        return [df.fieldname for df in frappe.get_meta(self.doctype).fields if df.fieldname in names]

    def record(self, size: str) -> str:
        """A stored record of the type, written without validation (synthetic data)."""
        doc = frappe.get_doc({"doctype": self.doctype, self.size: size, _sanitize_custom_fieldname("note"): "keep"})
        doc.name = f"BPL050-{self._run_tag}-{len(self.records)}"
        doc.db_insert()
        frappe.db.commit()
        self.records.append(doc.name)
        return doc.name

    def stored(self, name: str) -> str:
        return frappe.db.get_value(self.doctype, name, self.size)

    def assert_ready_on(self, revision_no: int) -> None:
        status = self.adapter.call("site_status", self.ctx(f"status_{revision_no}_{len(self.records)}"), {})["result"]
        self.assertEqual((status["state"], status["applied"]["revision"]["revision"]), ("ready", revision_no), status)

    # ------------------------------------------------------------------ cases
    def test_0_the_backend_runs_the_option_kinds_here(self) -> None:
        for kind in ("option.add", "option.quarantine", "option.reorder", "field.reorder"):
            self.assertTrue(self.backend.accepts_step_kind(kind), kind)
        self.assertEqual(self.engine_options(), SIZES)
        # The runner does not set the environment, so the backend counts as production: the proof this class gives.
        self.assertTrue(self.backend._production, "run this class as production (no CHANGE_ENGINE_ENV)")

    def test_1_an_option_reorder_and_its_rollback(self) -> None:
        name = self.record("medium")
        flipped = ["large", "medium", "small"]
        change = self.art([self.reorder(flipped, SIZES)], [self.reorder(SIZES, flipped)])
        self.assertEqual(self.run_op("apply", change, "reorder")["status"], "applied")
        self.assertEqual(self.engine_options(), flipped)
        self.assertEqual(self.stored(name), "medium")
        self.assertEqual(self.run_op("rollback", change, "reorder_back")["status"], "applied")
        self.assertEqual(self.engine_options(), SIZES)
        self.assertEqual(self.stored(name), "medium")
        self.assert_ready_on(1)

    def test_2_a_field_reorder_and_its_rollback(self) -> None:
        before = self.engine_fields()
        self.assertEqual(before, [_sanitize_custom_fieldname(k) for k in ("size", "note", "code")])
        fields = f"/entities/{self.entity}/fields"
        fwd = self.step(1, "field.reorder", fields, 6, {"order": ["code", "note", "size"], "previousOrder": ["size", "note", "code"]})
        back = self.step(1, "field.reorder", fields, 6, {"order": ["size", "note", "code"], "previousOrder": ["code", "note", "size"]})
        change = self.art([fwd], [back])
        self.assertEqual(self.run_op("apply", change, "fields")["status"], "applied")
        self.assertEqual(self.engine_fields(), list(reversed(before)))
        self.assertEqual(self.run_op("rollback", change, "fields_back")["status"], "applied")
        self.assertEqual(self.engine_fields(), before)
        self.assert_ready_on(1)

    def removal(self) -> dict:
        """`medium` removed with the reorder derived both ways: forward reorder then quarantine, inverse add then reorder,
        and the `order_equals` check the compiler adds for an option step (the compiler's own shape: test_9)."""
        gone = f"{self.opts}/medium"
        return self.art([self.reorder(["small", "large", "medium"], SIZES, [gone]), self.quarantine("medium")],
                        [self.add("medium"), self.reorder(SIZES, ["small", "large", "medium"], [gone])],
                        checks=[{"id": "pc_001", "check": "order_equals", "pointer": self.opts, "expected": ["small", "large"]}])

    def test_3_a_removal_keeps_stored_values_and_the_rollback_puts_the_option_back_in_place(self) -> None:
        name = self.record("medium")
        change = self.removal()
        self.assertEqual(self.run_op("apply", change, "removal")["status"], "applied")
        self.assertEqual(self.engine_options(), ["small", "large"])
        self.assertEqual(self.stored(name), "medium", "the stored value stays while its option is quarantined")
        # Known limit (written down, not changed here): saving that record again through the engine's own checks asks
        # for one of the offered values, so a person editing it must pick one; the stored value itself is never dropped.
        doc = frappe.get_doc(self.doctype, name)
        try:
            doc.save(ignore_permissions=True)
            resaved = "saved"
        except frappe.ValidationError:
            resaved = "refused"
        frappe.db.rollback()
        print(f"BPL-050 bench: re-save of a record holding a quarantined option: {resaved}")
        self.assertEqual(self.stored(name), "medium")
        self.assertEqual(self.run_op("rollback", change, "removal_back")["status"], "applied")
        self.assertEqual(self.engine_options(), SIZES, "back in its former place")
        self.assertEqual(self.stored(name), "medium")
        self.assert_ready_on(1)

    def test_4_a_re_add_after_quarantine_keeps_the_former_place_and_both_roll_back(self) -> None:
        name = self.record("medium")
        removal = self.removal()
        self.assertEqual(self.run_op("apply", removal, "readd_removal")["status"], "applied")
        self.assertEqual(self.engine_options(), ["small", "large"])
        back = f"{self.opts}/medium"
        readd = self.art([self.add("medium"), self.reorder(SIZES, ["small", "large", "medium"], [back])],
                         [self.reorder(["small", "large", "medium"], SIZES, [back]), self.quarantine("medium")], base=2)
        self.assertEqual(self.run_op("apply", readd, "readd")["status"], "applied")
        self.assertEqual(self.engine_options(), SIZES, "the re-added option is back in its former place")
        self.assertEqual(self.stored(name), "medium")
        self.assertEqual(self.run_op("rollback", readd, "readd_back")["status"], "applied")
        self.assertEqual(self.engine_options(), ["small", "large"])
        self.assertEqual(self.run_op("rollback", removal, "readd_removal_back")["status"], "applied")
        self.assertEqual(self.engine_options(), SIZES)
        self.assertEqual(self.stored(name), "medium")
        self.assert_ready_on(1)

    def test_5_a_fault_after_every_step_compensates_to_the_engine_list_before(self) -> None:
        self.adapter.fault("reconcile")  # both steps ran; the post-condition is made to fail, so the run compensates
        out = self.run_op("apply", self.removal(), "fault")
        self.assertEqual(out["status"], "compensated", out)
        self.assertEqual(self.engine_options(), SIZES, "the engine's own list, not only the record")
        self.assert_ready_on(1)

    def removal_of_two(self) -> dict:
        """`medium` and `large` removed, as the compiler emits a removal of two options (checked against a compile of the
        sample Blueprint): forward derived reorder, then a quarantine of each; inverse an add of each, then the derived
        reorder; post-conditions as the compiler writes them for the forward."""
        o = self.opts
        derived = [f"{o}/large", f"{o}/medium"]
        return self.art([self.reorder(SIZES, SIZES, derived), self.quarantine("large"), self.quarantine("medium")],
                        [self.add("large"), self.add("medium"), self.reorder(SIZES, ["small", "large", "medium"], derived)],
                        checks=[{"id": "pc_001", "check": "exists", "pointer": o},
                                {"id": "pc_002", "check": "order_equals", "pointer": o, "expected": ["small"]},
                                {"id": "pc_003", "check": "quarantined", "pointer": f"{o}/large"},
                                {"id": "pc_004", "check": "quarantined", "pointer": f"{o}/medium"}])

    def test_7_a_removal_of_two_options_applies_rolls_back_and_compensates(self) -> None:
        name = self.record("large")
        change = self.removal_of_two()
        self.assertEqual(self.run_op("apply", change, "two")["status"], "applied")
        self.assertEqual(self.engine_options(), ["small"])
        self.assertEqual(self.stored(name), "large")
        self.assertEqual(self.run_op("rollback", change, "two_back")["status"], "applied")
        self.assertEqual(self.engine_options(), SIZES, "both back in their former places")
        self.assertEqual(self.stored(name), "large")
        self.assert_ready_on(1)
        self.adapter.fault("reconcile")
        out = self.run_op("apply", self.removal_of_two(), "two_fault")
        self.assertEqual(out["status"], "compensated", out)
        self.assertEqual(self.engine_options(), SIZES, "the engine's own list, not only the record")
        self.assert_ready_on(1)

    def test_6_an_older_artifact_of_a_single_removal_is_refused_at_plan(self) -> None:
        """Forward quarantine, inverse add with no reorder (the compiler before ADR-0196): never plans."""
        single = self.art([self.quarantine("medium")], [self.add("medium")])
        plan = self.adapter.call("plan", self.ctx("single_plan"), {"artifact": single})["result"]
        self.assertEqual(plan["verdict"], "rejected", plan)
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["steps"]],
                         [("blocked", "definition_conflict")], plan)
        self.assertEqual(self.engine_options(), SIZES)
        self.assert_ready_on(1)

    def compiled_removal(self, value: str) -> dict:
        """One option removed, in the shape the compiler emits since ADR-0196 (checked against a compile of the sample
        Blueprint): forward derived reorder (`order` = the rest then the removed one, impact destructive), then the
        quarantine; inverse the add, then the derived reorder back; the compiler's post-conditions for the list both ways."""
        o, gone = self.opts, f"{self.opts}/{value}"
        rest = [v for v in SIZES if v != value]
        return self.art([self.reorder([*rest, value], SIZES, [gone], impact="destructive"), self.quarantine(value)],
                        [self.add(value), self.reorder(SIZES, [*rest, value], [gone])],
                        checks=[{"id": "pc_001", "check": "exists", "pointer": o},
                                {"id": "pc_002", "check": "order_equals", "pointer": o, "expected": rest},
                                {"id": "pc_003", "check": "quarantined", "pointer": gone}],
                        back_checks=[{"id": "pc_001", "check": "exists", "pointer": o},
                                     {"id": "pc_002", "check": "order_equals", "pointer": o, "expected": SIZES},
                                     {"id": "pc_003", "check": "exists", "pointer": gone}])

    def test_9_a_single_removal_as_the_compiler_emits_it_applies_and_rolls_back(self) -> None:
        for value in ("medium", "large"):  # a middle option, and the last (its forward reorder changes nothing)
            with self.subTest(value=value):
                name = self.record(value)
                change = self.compiled_removal(value)
                self.assertEqual(self.run_op("apply", change, f"single_{value}")["status"], "applied")
                self.assertEqual(self.engine_options(), [v for v in SIZES if v != value])
                self.assertEqual(self.stored(name), value, "the stored value stays while its option is quarantined")
                self.assertEqual(self.run_op("rollback", change, f"single_{value}_back")["status"], "applied")
                self.assertEqual(self.engine_options(), SIZES, "back in its former place")
                self.assertEqual(self.stored(name), value)
                self.assert_ready_on(1)

    def test_8_an_option_step_on_a_type_the_engine_lacks_is_refused_at_plan(self) -> None:
        """The plan's read of the option list meets a type the engine does not hold: a refusal, never an error."""
        ghost = f"/entities/bpl050_ghost_{self._run_tag}/fields/size/options"  # a reorder: read on the engine at plan
        step = self.step(1, "option.reorder", ghost, 6, {"order": ["b", "a"], "previousOrder": ["a", "b"]})
        plan = self.adapter.call("plan", self.ctx("ghost_plan"), {"artifact": self.art([step], None)})
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["result"]["verdict"], "rejected", plan)
        self.assertEqual([(s["disposition"], s.get("reasonCode")) for s in plan["result"]["steps"]],
                         [("blocked", "subject_missing")], plan)
        self.assertEqual(self.engine_options(), SIZES)
        self.assert_ready_on(1)


if __name__ == "__main__":
    unittest.main()
