"""BPL-068 bench proof (DENY-23 read probe): a hidden child-table field read as the masked role on the pinned bench.

DENY-23 (docs/architecture/role-and-permission-mapping.md) is "hidden child-table field via parent form, report and
API". Each probe reads one stored Sales Order through the desk form load (`getdoc`), `frappe.client.get`, a list
of its lines (`get_list` with `parent_doctype`), Report View with child columns (`reportview.execute`) and REST
`GET /api/resource/Sales Order/<name>` through the live worker and the route guard. Every negative read has a
positive control: another user of the same kind reads the same document, field and surface.

- TestBpl068ChildReadProbe: the engine facts fix B rests on, with hand-written rules and no adapter (design note
  section 6 step 1). A child row is judged on its parent's rules and levels: a child field on level 1 is read by a
  user whose role reads the parent at level 1 and by no other, and rules written on the child type change nothing.
- TestBpl068FixBOnBench: the adapter's fix B through `FrappeRuntimeBackend` `role.upsert` on the real site (step 3).
  A masked child grant leaves no rule on the child or the parent, and that role reads nothing; a parent-only grant
  reads every level-0 child field (the accepted asymmetry, ADR-0051 item 3); a parent layout gives up a level a child
  field takes; every reviewed parent type upserts over the real child types (the nested walk on real metadata).

Same skip and fail-closed rules as the CE-SEC-005 live suites (RealBenchTestCase, `CE_SEC_005_REAL_BENCH=1`). Stored
rows are written with `db_insert` (synthetic data, no ledger or stock effect); everything made here is removed after.
"""
from __future__ import annotations

import json
import os
import unittest
import urllib.error
import urllib.parse
import urllib.request

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

# Import the module, not its classes: a TestCase class bound by name here would be collected again from this module.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from frappe.client import get as client_get
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.desk.form.load import getdoc
    from frappe.desk.reportview import execute as reportview_execute
    from frappe.permissions import add_permission, reset_perms

    from change_engine.adapter import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver
    from change_engine.adapter.mapping import ENTITY_TO_DOCTYPE, engine_role_name, reviewed_grant_doctype

PARENT, CHILD = "Sales Order", "Sales Order Item"
DENIED = "denied"


def _stored_order(tag: str, line: dict, parent: dict | None = None) -> str:
    """A Sales Order with one line, stored without validation: the probes need stored rows, not a valid document."""
    doc = frappe.get_doc({"doctype": PARENT, "customer": f"BPL068 Customer {tag}", "currency": "SAR",
                          "transaction_date": "2024-01-01", "delivery_date": "2024-01-02", **(parent or {}),
                          "items": [{"item_code": f"BPL068-{tag}", "item_name": f"BPL068 {tag}", "uom": "Nos",
                                     "qty": 3, "rate": 7, **line}]})
    doc.name = f"BPL068-SO-{tag}"
    doc.db_insert()
    for i, row in enumerate(doc.items):
        row.parent, row.name = doc.name, f"{doc.name}-{i}"
        row.db_insert()
    frappe.db.commit()  # the live worker reads it from another process
    return doc.name


def _user(email: str, roles: list[str]) -> str:
    """A System or Website User holding exactly `roles`, with an API token; returns the REST authorization value."""
    user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "BPL068", "enabled": 1,
                           "send_welcome_email": 0, "roles": [{"role": r} for r in roles]}).insert(ignore_permissions=True)
    api_key, api_secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
    user.api_key, user.api_secret = api_key, api_secret
    user.save(ignore_permissions=True)  # masks user.api_secret: keep the local value
    frappe.db.commit()
    return f"token {api_key}:{api_secret}"


def _remove(doctype: str, names: list[str]) -> None:
    for name in names:
        if frappe.db.exists(doctype, name):
            frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)


class _ProbeCase(_sec005_bench.RealBenchTestCase):
    """Reads one stored Sales Order as a user on every DENY-23 surface."""

    _users: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        if not os.environ.get("ENGINE_INTERNAL_TOKEN"):  # the REST probe goes through the route guard
            raise AssertionError("BPL-068 bench probe needs ENGINE_INTERNAL_TOKEN (the runner passes it)")
        cls._users = {}

    def reads(self, label: str, so: str, fields: tuple[str, ...]) -> tuple[dict, str]:
        """({surface: [line dicts] or DENIED}, everything each surface returned) as the user `label`."""
        email, auth = self._users[label]
        out: dict = {}
        raw: list[str] = []
        frappe.set_user(email)
        try:
            for surface, read in (
                ("form", lambda: (getdoc(PARENT, so), frappe.response.docs[0].as_dict()["items"])[1]),
                ("client.get", lambda: client_get(PARENT, so)["items"]),
                ("list", lambda: frappe.get_list(CHILD, parent_doctype=PARENT, filters={"parent": so},
                                                 fields=["name", *fields])),
                ("report", lambda: reportview_execute(PARENT, filters={"name": so},
                                                      fields=["name", *(f"`tab{CHILD}`.`{f}`" for f in fields)])),
            ):
                frappe.local.response = frappe._dict(docs=[])
                try:
                    rows = read()
                    raw.append(frappe.as_json({"rows": rows, "response": frappe.local.response}))
                    out[surface] = [{f: r.get(f) for f in fields} for r in rows]
                except frappe.PermissionError:
                    out[surface] = DENIED
                frappe.clear_messages()
        finally:
            frappe.set_user("Administrator")
        status, text = self._rest(auth, so)
        self.assertIn(status, (200, 403), text[:300])  # 404 would be the route guard, not a field-level result
        raw.append(text)
        out["rest"] = [{f: r.get(f) for f in fields} for r in json.loads(text)["data"]["items"]] if status == 200 else DENIED
        return out, "\n".join(raw)

    def _rest(self, auth: str, so: str) -> tuple[int, str]:
        port = os.environ.get("ENGINE_PORT", "8000")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/resource/{urllib.parse.quote(PARENT)}/{urllib.parse.quote(so)}",
            headers={"Host": self._site, "Accept": "application/json", "Authorization": auth})
        req.add_unredirected_header("X-Internal-Token", os.environ["ENGINE_INTERNAL_TOKEN"])
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, (resp.read() or b"{}").decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            return err.code, (err.read() or b"").decode("utf-8", "replace")

    def assert_reads(self, label: str, so: str, expected: dict, unseen: tuple[str, ...] = ()) -> None:
        """Every surface returns exactly `expected` for the one line (a field absent from the row reads as None),
        and no value in `unseen` appears anywhere in what any surface returned."""
        got, raw = self.reads(label, so, tuple(expected))
        self.assertEqual(got, {s: [expected] for s in ("form", "client.get", "list", "report", "rest")}, label)
        for value in unseen:
            self.assertNotIn(value, raw, label)

    def assert_denied(self, label: str, so: str, fields: tuple[str, ...], unseen: tuple[str, ...] = ()) -> None:
        got, raw = self.reads(label, so, fields)
        self.assertEqual(got, {s: DENIED for s in ("form", "client.get", "list", "report", "rest")}, label)
        for value in unseen:
            self.assertNotIn(value, raw, label)


class TestBpl068ChildReadProbe(_ProbeCase):
    """Engine facts with hand-written rules (E1-E5, E9 of the BPL-068 design note), no adapter."""

    PROBE = "custom_bpl068_probe"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tag = cls._run_tag
        cls.secret = f"BPL068-SECRET-{tag}"
        cls.roles = {k: f"BPL068 Probe {k} {tag}" for k in ("R1", "R2", "R3")}
        cls.had_custom = {dt: bool(frappe.db.exists("Custom DocPerm", {"parent": dt})) for dt in (PARENT, CHILD)}
        create_custom_fields({CHILD: [{"fieldname": cls.PROBE, "label": "BPL068 Probe", "fieldtype": "Data",
                                       "insert_after": "item_name"}]}, update=True)
        # The way the pre-fix adapter hid a child field: a level setter on the child type (here level 1).
        frappe.make_property_setter({"doctype": CHILD, "fieldname": cls.PROBE, "property": "permlevel", "value": 1,
                                     "property_type": "Int"})
        for role in cls.roles.values():
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
        rules = {  # (doctype, role key): levels read
            (PARENT, "R1"): (0,), (CHILD, "R1"): (0, 1),  # a child-type rule that grants level 1: inert
            (PARENT, "R2"): (0, 1), (CHILD, "R2"): (0,),  # a child-type rule that withholds level 1: inert
            (CHILD, "R3"): (0, 1),                        # child-type rules only, no parent rule
        }
        for (doctype, key), levels in rules.items():
            for level in levels:
                add_permission(doctype, cls.roles[key], permlevel=level, ptype="read")
        frappe.clear_cache(doctype=PARENT)
        frappe.clear_cache(doctype=CHILD)
        cls.so = _stored_order(tag, {cls.PROBE: cls.secret})
        for key, role in cls.roles.items():
            email = f"bpl068-{key.lower()}-{tag}@example.invalid"
            cls._users[key] = (email, _user(email, [role]))

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "roles", None):
                frappe.set_user("Administrator")
                frappe.db.delete(CHILD, {"parent": getattr(cls, "so", "")})
                frappe.db.delete(PARENT, {"name": getattr(cls, "so", "")})
                _remove("User", [email for email, _ in cls._users.values()])
                for doctype in (PARENT, CHILD):
                    if cls.had_custom.get(doctype):
                        frappe.db.delete("Custom DocPerm", {"parent": doctype, "role": ["in", list(cls.roles.values())]})
                    else:
                        reset_perms(doctype)
                _remove("Role", list(cls.roles.values()))
                frappe.db.delete("Property Setter", {"doc_type": CHILD, "field_name": cls.PROBE})
                _remove("Custom Field", [f"{CHILD}-{cls.PROBE}"])
                frappe.clear_cache(doctype=PARENT)
                frappe.clear_cache(doctype=CHILD)
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def test_01_rules_and_levels_are_in_place(self) -> None:
        self.assertEqual(int(frappe.get_meta(CHILD).get_field(self.PROBE).permlevel), 1)
        written = {(r.role, int(r.permlevel)) for r in frappe.get_all(
            "Custom DocPerm", filters={"parent": CHILD, "read": 1}, fields=["role", "permlevel"])}
        self.assertLessEqual({(self.roles["R1"], 1), (self.roles["R2"], 0), (self.roles["R3"], 1)}, written)
        # The engine does not even load them: Meta.set_custom_permissions skips table types (frappe 15.126.0).
        loaded = {p.role for p in frappe.get_meta(CHILD).permissions}
        self.assertFalse(loaded & set(self.roles.values()), loaded)
        for key in ("R1", "R2", "R3"):
            self.assertEqual(frappe.db.get_value("User", self._users[key][0], "user_type"), "System User", key)

    def test_02_a_parent_level_one_reader_reads_the_child_level_one_field(self) -> None:
        # Positive control: R2 reads the parent at levels 0 and 1; its child-type rule stops at level 0 and hides nothing.
        self.assert_reads("R2", self.so, {"qty": 3, self.PROBE: self.secret})

    def test_03_a_parent_level_zero_reader_never_reads_it_whatever_the_child_type_grants(self) -> None:
        # R1 reads the parent at level 0 only; its child-type rule at level 1 grants nothing. A level-0 native child
        # field (qty) is read by any parent reader.
        self.assert_reads("R1", self.so, {"qty": 3, self.PROBE: None}, unseen=(self.secret,))

    def test_04_child_type_rules_alone_read_nothing(self) -> None:
        # R3 holds rules on the child type only (levels 0 and 1): child rows are judged on the parent, which it cannot read.
        self.assert_denied("R3", self.so, ("qty", self.PROBE), unseen=(self.secret,))


class TestBpl068FixBOnBench(_ProbeCase):
    """Fix B through the real backend on the real site (adapter/frappe_backend.py `_role_grants`, `_plan_rules`)."""

    COST, MARGIN = "custom_bpl068_cost", "custom_bpl068_margin"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tag = cls._run_tag
        cls.tenant = cls._site_tenant_id(f"t_bpl068_{tag}")  # ERP-039: the id the site was provisioned with
        cls.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={cls.tenant: cls._site}),
                                           sites_path=cls._sites_path)
        cls.ids = {k: f"bpl068_{k}_{tag}" for k in ("reader", "hider", "clerk", "wide")}
        cls.cost, cls.margin = f"BPL068-COST-{tag}", f"BPL068-MARGIN-{tag}"
        create_custom_fields({
            CHILD: [{"fieldname": cls.COST, "label": "BPL068 Cost", "fieldtype": "Data", "insert_after": "item_name"}],
            PARENT: [{"fieldname": cls.MARGIN, "label": "BPL068 Margin", "fieldtype": "Data", "insert_after": "customer"}],
        }, update=True)
        frappe.clear_cache(doctype=PARENT)
        frappe.clear_cache(doctype=CHILD)
        cls.so = _stored_order(tag, {cls.COST: cls.cost}, {cls.MARGIN: cls.margin})
        cls.upserted = []
        # The adapter copies a type's standard rules before its first custom rule; teardown undoes that copy.
        cls.had_custom = {dt: bool(frappe.db.exists("Custom DocPerm", {"parent": dt}))
                          for dt in {*ENTITY_TO_DOCTYPE.values(), CHILD}}

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "ids", None):
                frappe.set_user("Administrator")
                for rid in cls.upserted:  # role.disable clears the role's rules (ADR-0039 RM-008)
                    cls._step("role.disable", rid)
                names = [engine_role_name(rid) for rid in cls.upserted]
                frappe.db.delete(CHILD, {"parent": getattr(cls, "so", "")})
                frappe.db.delete(PARENT, {"name": getattr(cls, "so", "")})
                _remove("User", [email for email, _ in cls._users.values()])
                touched = set(frappe.get_all("Custom DocPerm", filters={"role": ["in", names or [""]]}, pluck="parent"))
                frappe.db.delete("Custom DocPerm", {"role": ["in", names or [""]]})
                for doctype in touched:
                    if cls.had_custom.get(doctype) is False:
                        reset_perms(doctype)
                _remove("Role", names)
                frappe.db.delete("Property Setter", {"field_name": ["in", [cls.COST, cls.MARGIN]]})
                _remove("Custom Field", [f"{CHILD}-{cls.COST}", f"{PARENT}-{cls.MARGIN}"])
                frappe.clear_cache(doctype=PARENT)
                frappe.clear_cache(doctype=CHILD)
                frappe.db.commit()
        finally:
            super().tearDownClass()

    @classmethod
    def _step(cls, kind: str, rid: str, perms: list | None = None) -> None:
        defn = {"id": rid, "labels": {"en": rid, "ar": rid}, "scope": {"type": "company"}, "permissions": perms or []}
        cls.backend.execute_step(cls.tenant, {"seq": 1, "kind": kind, "pointer": f"/roles/{rid}",
                                              "subject": {"kind": "role", "id": rid},
                                              "params": {"definition": defn} if kind == "role.upsert" else {}})
        if kind == "role.upsert" and rid not in cls.upserted:
            cls.upserted.append(rid)
        frappe.set_user("Administrator")

    def upsert(self, key: str, *perms: dict) -> str:
        self._step("role.upsert", self.ids[key], list(perms))
        email = f"bpl068-{key}-{self._run_tag}@example.invalid"
        if key not in self._users:
            self._users[key] = (email, _user(email, [engine_role_name(self.ids[key])]))
        return engine_role_name(self.ids[key])

    def granted(self, key: str, doctype: str) -> dict[int, set[str]]:
        """{level: flags set} of the role's rules on `doctype` (zeroed rows left out)."""
        out: dict[int, set[str]] = {}
        for r in frappe.get_all("Custom DocPerm", filters={"parent": doctype, "role": engine_role_name(self.ids[key])},
                                fields=["permlevel", "read", "write", "create"]):
            flags = {k for k in ("read", "write", "create") if int(r[k] or 0)}
            if flags:
                out.setdefault(int(r.permlevel), set()).update(flags)
        return out

    def level(self, doctype: str, fieldname: str) -> int:
        return int(frappe.get_meta(doctype).get_field(fieldname).permlevel or 0)

    def parent_field(self, key: str, fieldname: str):
        frappe.set_user(self._users[key][0])
        try:
            return client_get(PARENT, self.so).get(fieldname)
        finally:
            frappe.set_user("Administrator")

    def test_01_parent_only_grants_read_level_zero_child_fields_and_write_no_child_rules(self) -> None:
        self.upsert("reader", {"entity": "sales_order", "actions": ["read"]})
        self.upsert("hider", {"entity": "sales_order", "actions": ["read"], "hiddenFields": ["bpl068_margin"]})
        type(self).first_level = lvl = self.level(PARENT, self.MARGIN)
        self.assertGreaterEqual(lvl, 1)
        self.assertEqual(self.granted("reader", PARENT), {0: {"read"}, lvl: {"read"}})
        self.assertEqual(self.granted("hider", PARENT), {0: {"read"}})
        for key in ("reader", "hider"):
            self.assertEqual(self.granted(key, CHILD), {}, key)
            self.assertEqual(frappe.db.get_value("User", self._users[key][0], "user_type"), "Website User", key)
        # The accepted asymmetry (ADR-0051 item 3): a parent-only grant reads every level-0 child field.
        self.assert_reads("reader", self.so, {"qty": 3, self.COST: self.cost})
        self.assert_reads("hider", self.so, {"qty": 3, self.COST: self.cost}, unseen=(self.margin,))
        self.assertEqual(self.parent_field("reader", self.MARGIN), self.margin)  # the parent field, both ways

    def test_02_a_child_field_put_on_a_granted_parent_level_is_read_through_the_parent(self) -> None:
        # Set by hand or an app (Property Setter), not by the adapter: the drift window BPL-087 tracks. Positive
        # control for test_03: the engine reads a child field on the parent's level.
        lvl = self.first_level
        frappe.make_property_setter({"doctype": CHILD, "fieldname": self.COST, "property": "permlevel", "value": lvl,
                                     "property_type": "Int"})
        frappe.clear_cache(doctype=CHILD)
        frappe.db.commit()
        self.assertEqual(self.level(CHILD, self.COST), lvl)
        self.assert_reads("reader", self.so, {"qty": 3, self.COST: self.cost})
        self.assert_reads("hider", self.so, {"qty": 3, self.COST: None}, unseen=(self.cost, self.margin))

    def test_03_the_next_upsert_gives_up_the_parent_level_the_child_field_took(self) -> None:
        self.upsert("hider", {"entity": "sales_order", "actions": ["read"], "hiddenFields": ["bpl068_margin"]})
        old, new = self.first_level, self.level(PARENT, self.MARGIN)
        self.assertNotEqual(new, old)
        self.assertNotIn(old, self.granted("reader", PARENT))
        self.assertEqual(self.granted("reader", PARENT), {0: {"read"}, new: {"read"}})
        self.assert_reads("reader", self.so, {"qty": 3, self.COST: None}, unseen=(self.cost,))
        self.assert_reads("hider", self.so, {"qty": 3, self.COST: None}, unseen=(self.cost, self.margin))
        self.assertEqual(self.parent_field("reader", self.MARGIN), self.margin)  # the new level reads

    def test_04_a_masked_child_grant_leaves_no_rule_on_the_child_or_its_parent_and_reads_nothing(self) -> None:
        self.upsert("clerk", {"entity": "sales_order", "actions": ["read", "update"]},
                    {"entity": "sales_order_line", "actions": ["read"], "hiddenFields": ["quantity"]},
                    {"entity": "customer", "actions": ["read"]})
        self.assertEqual(self.granted("clerk", PARENT), {})
        self.assertEqual(self.granted("clerk", CHILD), {})
        self.assertEqual(self.granted("clerk", "Customer"), {0: {"read"}})  # grants on unrelated types are kept
        self.assert_denied("clerk", self.so, ("qty", self.COST), unseen=(self.cost, self.margin))
        self.assert_reads("reader", self.so, {"qty": 3, self.COST: None}, unseen=(self.cost,))  # control: same surfaces

    def test_05_every_reviewed_parent_type_upserts_over_the_real_child_types(self) -> None:
        # Round 3 "not checked": the nested walk and its existence probe on real metadata (no subject_missing refusal).
        parents = sorted(e for e, dt in ENTITY_TO_DOCTYPE.items()
                         if reviewed_grant_doctype(e) and frappe.db.exists("DocType", dt)
                         and not int(frappe.get_meta(dt).istable or 0))
        self.assertGreaterEqual(len(parents), 8, parents)
        try:
            self.upsert("wide", *({"entity": e, "actions": ["read"]} for e in parents))
        except FrappeBackendError as exc:
            self.fail(f"role.upsert refused on the real site: {exc.details}")
        for e in parents:
            doctype = ENTITY_TO_DOCTYPE[e]
            self.assertEqual(self.granted("wide", doctype).get(0), {"read"}, doctype)
            walked = FrappeRuntimeBackend._embedded_children(frappe, doctype, frappe.get_meta(doctype))
            expected, todo = set(), [doctype]
            while todo:  # the test's own walk over the engine's table fields
                for df in frappe.get_meta(todo.pop()).get_table_fields():
                    if df.options != doctype and df.options not in expected:
                        expected.add(df.options)
                        todo.append(df.options)
            self.assertEqual(set(walked or {}), expected, doctype)
        self.assertIn(CHILD, FrappeRuntimeBackend._embedded_children(frappe, PARENT, frappe.get_meta(PARENT)))



class TestBpl033HiddenMarkOnLevel0(_ProbeCase):
    """BPL-033 held point 5 (written for the bench, not run where it was written): the adapter puts a field aside with
    the engine's `hidden` mark and leaves its level. A restored field on level 0 is judged harmless because a role that
    reads level 0 read it while it was put aside already; that holds only if the mark stops no record read. If this test
    goes red, the mark does stop a read, and a restore of such a field opens one until its role step: held point 5 is
    then open (adapter README, "Inside one apply")."""

    PROBE = "custom_bpl033_hidden"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tag = cls._run_tag
        cls.secret = f"BPL033-HIDDEN-{tag}"
        cls.role = f"BPL033 Hidden Reader {tag}"
        cls.had_custom = bool(frappe.db.exists("Custom DocPerm", {"parent": PARENT}))
        create_custom_fields({PARENT: [{"fieldname": cls.PROBE, "label": "BPL033 Hidden", "fieldtype": "Data",
                                        "insert_after": "customer"}]}, update=True)
        frappe.make_property_setter({"doctype": PARENT, "fieldname": cls.PROBE, "property": "hidden", "value": 1,
                                     "property_type": "Check"})
        frappe.get_doc({"doctype": "Role", "role_name": cls.role, "desk_access": 1}).insert(ignore_permissions=True)
        add_permission(PARENT, cls.role, permlevel=0, ptype="read")
        frappe.clear_cache(doctype=PARENT)
        cls.so = _stored_order(f"H{tag}", {}, {cls.PROBE: cls.secret})
        for key, roles in (("reader", [cls.role]), ("nobody", [])):
            email = f"bpl033-{key}-{tag}@example.invalid"
            cls._users[key] = (email, _user(email, roles))

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "role", None):
                frappe.set_user("Administrator")
                frappe.db.delete(CHILD, {"parent": getattr(cls, "so", "")})
                frappe.db.delete(PARENT, {"name": getattr(cls, "so", "")})
                _remove("User", [email for email, _ in cls._users.values()])
                if cls.had_custom:
                    frappe.db.delete("Custom DocPerm", {"parent": PARENT, "role": cls.role})
                else:
                    reset_perms(PARENT)
                _remove("Role", [cls.role])
                frappe.db.delete("Property Setter", {"doc_type": PARENT, "field_name": cls.PROBE})
                _remove("Custom Field", [f"{PARENT}-{cls.PROBE}"])
                frappe.clear_cache(doctype=PARENT)
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def read_as(self, label: str) -> dict:
        email, _auth = self._users[label]
        out: dict = {}
        frappe.set_user(email)
        try:
            for surface, read in (("client.get", lambda: client_get(PARENT, self.so).get(self.PROBE)),
                                  ("list", lambda: next((r.get(self.PROBE) for r in frappe.get_list(
                                      PARENT, filters={"name": self.so}, fields=["name", self.PROBE])), DENIED))):
                try:
                    out[surface] = read()
                except frappe.PermissionError:
                    out[surface] = DENIED
                frappe.clear_messages()
        finally:
            frappe.set_user("Administrator")
        return out

    def test_the_hidden_mark_stops_no_read_on_level_0(self) -> None:
        self.assertEqual(int(frappe.get_meta(PARENT).get_field(self.PROBE).hidden), 1)
        self.assertEqual(int(frappe.get_meta(PARENT).get_field(self.PROBE).permlevel or 0), 0)
        self.assertEqual(self.read_as("reader"), {"client.get": self.secret, "list": self.secret})
        self.assertEqual(self.read_as("nobody"), {"client.get": DENIED, "list": DENIED}, "control: no rule, no read")

if __name__ == "__main__":
    unittest.main()
