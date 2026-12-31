"""ERP-008 slice S4 bench proof: built-in and automatic roles hold nothing off the reviewed list (ADR-0191; ADR-0039
items 1, 15 and 24; DENY-13, DENY-37).

What the offline fake cannot show: the real engine's denial. A Website User holding no role of ours (only the automatic
`All` and `Guest`) reads Country, its own ToDo and Contact, and File before the clean-up (so the probes are not empty),
and nothing after it; a member's shadow user made by `sync_members` still reads the Customer its managed role grants.
The clean-up runs where the adapter runs it, inside a real `role.upsert`. A second run writes nothing. test_06 is the
undo ADR-0191 describes (each automatic role's custom rule back to its standard rule) and checks that the rules in force
are again exactly those before. test_07 (fix round 1, M1): a clean-up that fails after a role disable leaves the role
disabled in the database, and the clean-up's own writes rolled back. Same skip and fail-closed rules as the CE-SEC-005 live suites
(`CE_SEC_005_REAL_BENCH=1`); synthetic data only. Users, the role, the customer, the ToDo and the Contact are removed
after; the copied custom rules of the types the clean-up touched stay (equal to the standard ones after the undo).
"""
from __future__ import annotations

import time
import unittest
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

# Import the module, not its classes: a TestCase class bound by name here would be collected again from this module.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from change_engine.adapter import FrappeRuntimeBackend, FrappeSiteResolver
    from change_engine.adapter.builtin_role_allowlist import AUTOMATIC_ROLES
    from change_engine.adapter.frappe_backend import AUTOMATIC_FLAGS, shadow_user_email
    from change_engine.adapter.mapping import ENTITY_TO_DOCTYPE, engine_role_name

# `User` is not here: the engine lets every user read its own User record whatever its rules (measured), so the probe
# reads another user's record instead (test_03).
PROBES = ("File", "ToDo", "Event", "Notification Log", "Tag", "Country", "Communication", "Address", "Contact",
          "Version", "Comment", "GL Entry", "Prepared Report", "Letter Head", "Company")


def in_force() -> dict:
    """{(type, role, level, owner only): rights} the automatic roles hold, read the engine's way: a type's custom rules
    when it has any, else its standard ones. Plain SQL, independent of the adapter."""
    flags = ", ".join(f"`{k}`" for k in AUTOMATIC_FLAGS)
    roles = tuple(AUTOMATIC_ROLES)
    custom = frappe.db.sql(f"SELECT parent, role, permlevel, if_owner, {flags} FROM `tabCustom DocPerm` WHERE role IN %s", (roles,),
                           as_dict=True)
    std = frappe.db.sql(f"SELECT parent, role, permlevel, if_owner, {flags} FROM `tabDocPerm` WHERE role IN %s AND parent NOT IN "
                        "(SELECT DISTINCT parent FROM `tabCustom DocPerm`)", (roles,), as_dict=True)
    out: dict = {}
    for r in [*custom, *std]:
        held = {k for k in AUTOMATIC_FLAGS if int(r[k] or 0)}
        if held:
            out.setdefault((r["parent"], r["role"], int(r["permlevel"] or 0), int(r["if_owner"] or 0)), set()).update(held)
    return out


class TestErp008DefaultDenyBench(_sec005_bench.RealBenchTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        try:
            cls._fixture()
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def _fixture(cls) -> None:
        tag = cls._run_tag
        cls.tenant = cls._site_tenant_id(f"t_erp008s4_{tag}")
        cls.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={cls.tenant: cls._site}),
                                           sites_path=cls._sites_path)
        cls.found = in_force()
        if ("Country", "All", 0, 0) not in cls.found:  # a role write of an earlier class cleaned the site: undo it first
            cls._standard_rights_back(set())
        cls.before = in_force()
        # the before-image the undo needs: every custom rule of these roles
        cls.image = {r["name"]: {k: int(r[k] or 0) for k in AUTOMATIC_FLAGS} for r in frappe.get_all(
            "Custom DocPerm", filters={"role": ["in", list(AUTOMATIC_ROLES)]}, fields=["name", *AUTOMATIC_FLAGS])}
        cls.rid, cls.ref = f"erp008s4_{tag}", f"m_erp008s4{tag}"
        cls.bare = f"erp008s4-bare-{tag}@example.invalid"
        frappe.get_doc({"doctype": "User", "email": cls.bare, "first_name": "ERP008 S4", "enabled": 1,
                        "user_type": "Website User", "send_welcome_email": 0}).insert(ignore_permissions=True)
        cls.customer = frappe.get_doc({"doctype": "Customer", "customer_name": f"ERP008 S4 {tag}",
                                       "customer_type": "Company"}).insert(ignore_permissions=True).name
        todo = frappe.get_doc({"doctype": "ToDo", "description": "erp008 s4", "allocated_to": cls.bare})
        todo.insert(ignore_permissions=True)
        contact = frappe.get_doc({"doctype": "Contact", "first_name": f"ERP008 S4 {tag}"}).insert(ignore_permissions=True)
        frappe.db.set_value("ToDo", todo.name, "owner", cls.bare)
        frappe.db.set_value("Contact", contact.name, "owner", cls.bare)
        cls.todo, cls.contact = todo.name, contact.name
        frappe.db.commit()

    @classmethod
    def _standard_rights_back(cls, keep: set) -> None:
        """Each automatic role's custom rule not named in `keep` takes the rights of its standard rule (same type, role,
        level, owner-only flag), when there is one: a type may hold an owner-only and a plain rule on one level."""
        std = {(r["parent"], r["role"], int(r["permlevel"] or 0), int(r["if_owner"] or 0)):
               {k: int(r[k] or 0) for k in AUTOMATIC_FLAGS}
               for r in frappe.get_all("DocPerm", filters={"role": ["in", list(AUTOMATIC_ROLES)]},
                                       fields=["parent", "role", "permlevel", "if_owner", *AUTOMATIC_FLAGS])}
        for r in frappe.get_all("Custom DocPerm", filters={"role": ["in", list(AUTOMATIC_ROLES)]},
                                fields=["name", "parent", "role", "permlevel", "if_owner"]):
            key = (r["parent"], r["role"], int(r["permlevel"] or 0), int(r["if_owner"] or 0))
            if r["name"] not in keep and key in std:
                frappe.db.set_value("Custom DocPerm", r["name"], std[key], update_modified=False)
        frappe.db.commit()
        frappe.clear_cache()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "tenant", None):
                frappe.set_user("Administrator")
                if frappe.db.get_value("Role", engine_role_name(cls.rid), "disabled") == 0:  # test_06 did not run
                    cls._step("role.disable")
                if not getattr(cls, "found", True):  # the site was clean when this class came: leave it clean
                    with cls.backend._site_session(cls.tenant) as (f, _):
                        cls.backend._strip_automatic_roles(f)
                        f.db.commit()
                    frappe.clear_cache()
                for doctype, name in (("ToDo", getattr(cls, "todo", None)), ("Contact", getattr(cls, "contact", None)),
                                      ("Customer", getattr(cls, "customer", None)), ("User", cls.bare),
                                      ("User", shadow_user_email(cls.ref)), ("Role", engine_role_name(cls.rid))):
                    if name and frappe.db.exists(doctype, name):
                        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                frappe.db.delete("Custom DocPerm", {"role": engine_role_name(cls.rid)})
                frappe.db.commit()
                cls._drop_site_state(cls.tenant)
        finally:
            super().tearDownClass()

    @classmethod
    def _step(cls, kind: str, defn: dict | None = None) -> None:
        cls.backend.execute_step(cls.tenant, {"seq": 1, "kind": kind, "pointer": f"/roles/{cls.rid}",
                                              "subject": {"kind": "role", "id": cls.rid},
                                              "params": {"definition": defn} if defn else {}})
        frappe.set_user("Administrator")

    def can(self, user: str, doctype: str, doc: str | None = None) -> bool:
        frappe.clear_cache(user=user)
        if doc:
            return bool(frappe.has_permission(doctype, "read", doc=frappe.get_doc(doctype, doc), user=user))
        return bool(frappe.has_permission(doctype, "read", user=user))

    def test_01_before_the_clean_up_a_user_with_only_automatic_roles_reads_through_them(self) -> None:
        self.assertEqual(set(frappe.get_roles(self.bare)), {"All", "Guest"})
        for doctype in ("Country", "File", "ToDo", "Notification Log"):
            self.assertTrue(self.can(self.bare, doctype), doctype)
        self.assertTrue(self.can(self.bare, "Contact", self.contact))
        self.assertTrue(self.before)

    def test_02_a_role_write_leaves_no_automatic_right_off_the_list(self) -> None:
        started = time.monotonic()
        self._step("role.upsert", {"id": self.rid, "labels": {"en": "r", "ar": "r"}, "scope": {"type": "company"},
                                   "permissions": [{"entity": "customer", "actions": ["read"]}]})
        print(f"\nfirst clean-up inside role.upsert: {time.monotonic() - started:.2f} s, "
              f"{len(self.before)} automatic rules before")
        self.assertEqual(in_force(), {})
        self.backend.sync_members(self.tenant, [{"memberRef": self.ref, "status": "active", "roleIds": [self.rid]}],
                                  "delta", {self.ref: {"status": "active", "roleIds": [self.rid]}})

    def test_03_deny_37_the_automatic_roles_read_nothing(self) -> None:
        for doctype in PROBES:
            self.assertFalse(self.can(self.bare, doctype), doctype)
        self.assertFalse(self.can(self.bare, "Contact", self.contact))
        self.assertFalse(self.can(self.bare, "ToDo", self.todo))
        self.assertFalse(self.can(self.bare, "User", "Administrator"))
        self.assertTrue(self.can(self.bare, "User", self.bare))  # the engine's own self-read, not a role rule
        frappe.set_user(self.bare)
        try:
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list("ToDo", fields=["name"])
        finally:
            frappe.set_user("Administrator")

    def test_04_deny_13_no_mapped_type_without_a_managed_role_and_the_member_still_reads_its_grant(self) -> None:
        # `User` (a protected entity in the mapping): the engine's own self-read only; another user's record is test_03
        mapped = sorted({dt for dt in ENTITY_TO_DOCTYPE.values() if frappe.db.exists("DocType", dt)} - {"User"})
        self.assertIn("Customer", mapped)
        for doctype in mapped:
            self.assertFalse(self.can(self.bare, doctype), doctype)
        member = shadow_user_email(self.ref)
        self.assertEqual(set(frappe.get_roles(member)), {engine_role_name(self.rid), "All", "Guest"})
        self.assertTrue(self.can(member, "Customer", self.customer))  # allowed control
        frappe.set_user(member)
        try:
            self.assertEqual(frappe.get_list("Customer", filters={"name": self.customer}, pluck="name"), [self.customer])
        finally:
            frappe.set_user("Administrator")
        for doctype in ("ToDo", "File", "Country", "Sales Order"):
            self.assertFalse(self.can(member, doctype), doctype)

    def test_05_a_second_run_writes_nothing(self) -> None:
        with self.backend._site_session(self.tenant) as (f, _):
            self.assertEqual(self.backend._strip_automatic_roles(f), set())
        self.assertEqual(in_force(), {})

    def test_06_the_undo_brings_back_exactly_the_rules_in_force_before(self) -> None:
        """ADR-0191 undo: a custom rule that stood before takes its before-image rights again; a rule the clean-up
        copied (its type had no custom rule before) takes the rights of its standard rule (same type, role, level). The
        role is disabled first: a role write cleans up again."""
        self._step("role.disable")
        self.assertEqual(in_force(), {})
        self._rules_back()
        self.assertEqual(in_force(), self.before)
        self.assertTrue(self.can(self.bare, "Country"))

    def _rules_back(self) -> None:
        for name, rights in self.image.items():
            frappe.db.set_value("Custom DocPerm", name, rights, update_modified=False)
        self._standard_rights_back(keep=set(self.image))  # rules the clean-up copied (no custom rule before)

    def test_07_a_clean_up_that_fails_after_a_disable_leaves_the_role_disabled(self) -> None:
        """M1 of the RULES 42 read: the disable commits first; its clean-up runs in a transaction of its own. Here the
        clean-up's read-back fails after it wrote: its writes roll back, the disable stands in the database, and the
        member loses the role's read. A second disable then cleans without an error (the clean-up's own transaction works on
        the real engine, and a retry is not refused). The site is left as test_06 left it."""
        role_name, member = engine_role_name(self.rid), shadow_user_email(self.ref)
        self._step("role.upsert", {"id": self.rid, "labels": {"en": "r", "ar": "r"}, "scope": {"type": "company"},
                                   "permissions": [{"entity": "customer", "actions": ["read"]}]})  # cleans in one go
        self.assertEqual(in_force(), {})
        self.assertTrue(self.can(member, "Customer", self.customer))  # allowed control
        self._rules_back()
        self.assertEqual(in_force(), self.before)
        real, calls = FrappeRuntimeBackend._automatic_excess, []

        def excess(f):
            calls.append(1)
            if len(calls) == 3:  # the clean-up's read-back, after it set rights to 0
                raise RuntimeError("forced: the clean-up's read-back fails")
            return real(f)
        with mock.patch.object(FrappeRuntimeBackend, "_automatic_excess", staticmethod(excess)), \
                self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
            self._step("role.disable")
        self.assertEqual(len(calls), 3)
        self.assertIn("automatic_role_cleanup_failed", logs.output[0])
        frappe.db.rollback()  # read only what is committed
        self.assertEqual(frappe.db.get_value("Role", role_name, "disabled"), 1)
        rows = frappe.get_all("Custom DocPerm", filters={"role": role_name}, fields=list(AUTOMATIC_FLAGS))
        self.assertTrue(rows)
        self.assertEqual({k for r in rows for k in AUTOMATIC_FLAGS if int(r[k] or 0)}, set())
        self.assertEqual(in_force(), self.before, "the clean-up's writes were rolled back")
        self.assertFalse(self.can(member, "Customer", self.customer))
        self.assertIn(self._site, logs.output[0], "the line names the site")
        with self.assertNoLogs("change_engine.adapter.frappe_backend", "ERROR"):  # a retry cleans on the real engine
            self._step("role.disable")
        frappe.db.rollback()
        self.assertEqual(in_force(), {})
        self.assertEqual(frappe.db.get_value("Role", role_name, "disabled"), 1)
        self._rules_back()  # leave the site as test_06 left it
        self.assertEqual(in_force(), self.before)


if __name__ == "__main__":
    unittest.main()
