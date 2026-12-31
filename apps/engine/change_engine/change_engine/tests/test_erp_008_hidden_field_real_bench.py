"""ERP-008 DENY-63 on the pinned bench: a hidden field is never a filter, sort, group-by, count or sum.

Every request goes through the live worker and the route guard, as a user with an API token, to the one list route a
caller can reach (`GET /api/resource/<type>`). Two records per type differ only in the hidden value, so an answer
that leaks through its row set, row order or group count is caught. Each refused request is also sent with the hidden
name replaced by an unknown one, and both answers must be the same bare 404 byte for byte. Every refusal has an allowed
control: a user whose role reads the field level gets the engine's own answer, in the right order.

Hidden fields: `custom_credit_limit` on Customer (the adapter's field for the Blueprint's credit limit), the native
child field `credit_limit` of the customer's credit limit table (hidden on its own level, then through the parent's
table field), `custom_erp008_cost` on Item (the second record type) and `custom_erp008_rank` on the territory a customer
links to (a tree filter's value). The guard is
`change_engine.api.list_field_guard`; without it the case-changed sort, the `ifnull(..., '.name.')` filter, the
joined-customer sort, the hidden table field, the tree filter and the meta-column alias answer with rows that depend on the hidden value (see the PR text).

Same skip and fail-closed rules as the CE-SEC-005 live suites (`CE_SEC_005_REAL_BENCH=1`). Stored rows are written
with `db_insert` (synthetic data, no ledger or stock effect); everything made here is removed after.
"""
from __future__ import annotations

import json
import os
import re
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
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.model import get_permitted_fields
    from frappe.permissions import add_permission, reset_perms

CUST, CL, ITEM, SO, TERR = "Customer", "Customer Credit Limit", "Item", "Sales Order", "Territory"
LIMIT, COST, RANK, UNKNOWN = "custom_credit_limit", "custom_erp008_cost", "custom_erp008_rank", "custom_erp008_nosuch"
REFUSED = (404, "text/plain; charset=utf-8", "Not Found")
TYPES = (CUST, CL, ITEM, SO, TERR)


def _user(email: str, roles: list[str]) -> str:
    user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "ERP008", "enabled": 1,
                           "send_welcome_email": 0, "roles": [{"role": r} for r in roles]}).insert(ignore_permissions=True)
    key, secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
    user.api_key, user.api_secret = key, secret
    user.save(ignore_permissions=True)  # masks user.api_secret: keep the local value
    frappe.db.commit()
    return f"token {key}:{secret}"


def _level(doctype: str, fieldname: str, value: int | None) -> None:
    """Set (or, with None, remove) this class's level setter on one field, and drop the cached metadata."""
    frappe.db.delete("Property Setter", {"doc_type": doctype, "field_name": fieldname, "property": "permlevel"})
    if value is not None:
        frappe.make_property_setter({"doctype": doctype, "fieldname": fieldname, "property": "permlevel",
                                     "value": value, "property_type": "Int"})
    frappe.db.commit()
    for dt in (CUST, CL):
        frappe.clear_cache(doctype=dt)


class TestDeny63HiddenFieldOnBench(_sec005_bench.RealBenchTestCase):
    """DENY-63 through the caller list route, with a hidden and a full user per record type."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        if not os.environ.get("ENGINE_INTERNAL_TOKEN"):  # every request goes through the route guard
            raise AssertionError("DENY-63 bench class needs ENGINE_INTERNAL_TOKEN (the runner passes it)")
        tag = cls._run_tag
        cls.tag, cls.made = tag, []
        cls.roles = {k: f"ERP008 D63 {k} {tag}" for k in ("hidden", "full")}
        cls.had_custom = {dt: bool(frappe.db.exists("Custom DocPerm", {"parent": dt})) for dt in TYPES}
        existing = frappe.get_all("Property Setter", filters={"doc_type": ["in", [CUST, CL]], "property": "permlevel",
                                                              "field_name": ["in", ["credit_limit", "credit_limits"]]})
        if existing:  # this class sets and removes those setters; it must not remove someone else's
            raise AssertionError("A level setter on the credit limit fields already exists on this site")
        fields = ((CUST, LIMIT, "Credit Limit"), (ITEM, COST, "ERP008 Cost"), (TERR, RANK, "ERP008 Rank"))
        if any(frappe.db.exists("Custom Field", f"{dt}-{fieldname}") for dt, fieldname, _label in fields):
            raise AssertionError("A hidden field this class adds already exists on this site")
        for dt, fieldname, label in fields:
            create_custom_fields({dt: [{"fieldname": fieldname, "label": label, "fieldtype": "Currency",
                                        "permlevel": 1, "insert_after": "parent_territory" if dt == TERR else "disabled"}]},
                                 update=True)
            cls.made.append(f"{dt}-{fieldname}")
        for role in cls.roles.values():
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
        for dt in (CUST, ITEM, SO, TERR):
            add_permission(dt, cls.roles["hidden"], permlevel=0, ptype="read")
            add_permission(dt, cls.roles["full"], permlevel=0, ptype="read")
            add_permission(dt, cls.roles["full"], permlevel=1, ptype="read")
        for dt in TYPES:
            frappe.clear_cache(doctype=dt)
        cls.p = f"ERP008-D63-{tag}-"
        # A territory tree: a root whose hidden rank is high, a branch under it for each customer (nested set via insert).
        cls.territories = [cls.p + "Root", cls.p + "T-Low", cls.p + "T-High"]
        frappe.get_doc({"doctype": TERR, "territory_name": cls.territories[0], "is_group": 1, RANK: 9000}).insert(
            ignore_permissions=True)
        for territory in cls.territories[1:]:
            frappe.get_doc({"doctype": TERR, "territory_name": territory, "parent_territory": cls.territories[0],
                            RANK: 10}).insert(ignore_permissions=True)
        for key, value in (("Low", 10), ("High", 9000)):
            name = cls.p + key
            cust = frappe.get_doc({"doctype": CUST, "customer_name": name, LIMIT: value, "territory": cls.p + "T-" + key})
            cust.name = name
            cust.db_insert()
            line = frappe.get_doc({"doctype": CL, "parent": name, "parenttype": CUST, "parentfield": "credit_limits",
                                   "company": "ERP008", "credit_limit": value})
            line.name = name + "-CL"
            line.db_insert()
            item = frappe.get_doc({"doctype": ITEM, "item_code": name, "item_name": name, "stock_uom": "Nos", COST: value})
            item.name = name
            item.db_insert()
            order = frappe.get_doc({"doctype": SO, "customer": name, "currency": "SAR",
                                    "transaction_date": "2024-01-01", "delivery_date": "2024-01-02"})
            order.name = name + "-SO"
            order.db_insert()
        frappe.db.commit()
        cls.auth = {}
        for key, role in cls.roles.items():
            cls.auth[key] = _user(f"erp008-d63-{key}-{tag}@example.invalid", [role])

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None and getattr(cls, "roles", None):
                frappe.set_user("Administrator")
                prefix = getattr(cls, "p", None)
                if prefix:
                    for dt in (CUST, CL, ITEM, SO):
                        frappe.db.delete(dt, {"name": ["like", prefix + "%"]})
                    for territory in reversed(getattr(cls, "territories", [])):  # leaves first, through the tree code
                        if frappe.db.exists(TERR, territory):
                            frappe.delete_doc(TERR, territory, ignore_permissions=True, force=True)
                for key in cls.roles:
                    email = f"erp008-d63-{key}-{cls.tag}@example.invalid"
                    if frappe.db.exists("User", email):
                        frappe.delete_doc("User", email, ignore_permissions=True, force=True)
                for dt in TYPES:
                    if cls.had_custom.get(dt):
                        frappe.db.delete("Custom DocPerm", {"parent": dt, "role": ["in", list(cls.roles.values())]})
                    else:
                        reset_perms(dt)
                for role in cls.roles.values():
                    if frappe.db.exists("Role", role):
                        frappe.delete_doc("Role", role, ignore_permissions=True, force=True)
                _level(CL, "credit_limit", None)
                _level(CUST, "credit_limits", None)
                for name in cls.made:
                    frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
                for dt in TYPES:
                    frappe.clear_cache(doctype=dt)
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def tearDown(self) -> None:
        _level(CL, "credit_limit", None)
        _level(CUST, "credit_limits", None)

    def get(self, who: str, doctype: str, params: dict) -> tuple[int, str, str]:
        port = os.environ.get("ENGINE_PORT", "8000")
        query = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in params.items()})
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/resource/{urllib.parse.quote(doctype)}?{query}",
                                     headers={"Host": self._site, "Accept": "application/json",
                                              "Authorization": self.auth[who]})
        req.add_unredirected_header("X-Internal-Token", os.environ["ENGINE_INTERNAL_TOKEN"])
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Content-Type", ""), err.read().decode("utf-8", "replace")

    def data(self, who: str, doctype: str, params: dict) -> list:
        status, _type, body = self.get(who, doctype, params)
        self.assertEqual(status, 200, body[:300])
        return json.loads(body)["data"]

    def mine(self, extra: dict) -> dict:
        return {"filters": [["name", "like", self.p + "%"]], **extra}

    def assert_refused(self, doctype: str, params: dict, hidden: str) -> None:
        """The hidden user gets the bare refusal, the same as for the same request naming an unknown field."""
        word = re.compile(rf"(?<![A-Za-z0-9_]){hidden}(?![A-Za-z0-9_])", re.IGNORECASE)
        unknown = json.loads(word.sub(lambda m: UNKNOWN.upper() if m[0].isupper() else UNKNOWN, json.dumps(params)))
        self.assertNotEqual(unknown, params)
        got, other = self.get("hidden", doctype, params), self.get("hidden", doctype, unknown)
        self.assertEqual(got, REFUSED, f"{doctype} {params}: {got[2][:300]}")
        self.assertEqual(other, REFUSED, f"{doctype} {unknown}: {other[2][:300]}")

    def names(self, rows: list) -> list:
        return [r["name"].removeprefix(self.p) for r in rows]

    def test_01_levels_are_in_place(self) -> None:
        for who, sees in (("hidden", False), ("full", True)):
            user = f"erp008-d63-{who}-{self.tag}@example.invalid"
            self.assertEqual(LIMIT in get_permitted_fields(CUST, user=user), sees)
            self.assertEqual(COST in get_permitted_fields(ITEM, user=user), sees)

    def test_02_customer_credit_limit_never_filters_sorts_groups_or_sums(self) -> None:
        name_like = ["name", "like", self.p + "%"]
        for params in (
            {"filters": [[LIMIT, ">", 100]]},
            {"filters": {LIMIT: [">", 100]}},
            {"filters": [[CUST, LIMIT, ">", 100]]},
            {"filters": [name_like], "or_filters": [[LIMIT, ">", 100]]},
            {"filters": [[f"ifnull({LIMIT}, '.name.')", ">", 100]]},  # the engine's own check skips this one
            {"filters": [name_like], "or_filters": [[f"ifnull({LIMIT}, '.name.')", ">", 100]]},
            self.mine({"order_by": f"{LIMIT} desc"}),
            self.mine({"order_by": f"{LIMIT.upper()} desc"}),  # the engine sorts by the hidden value here
            self.mine({"order_by": f"{LIMIT.upper()} asc"}),
            self.mine({"order_by": f"`tabCustomer`.`{LIMIT}` desc"}),
            self.mine({"group_by": LIMIT, "fields": ["count(name)"]}),
            self.mine({"group_by": LIMIT.upper(), "fields": ["count(name)"]}),  # and groups by it here
            self.mine({"fields": [f"sum({LIMIT})"]}),
            self.mine({"fields": [f"max({LIMIT})"]}),
            {"filters": [[LIMIT, ">", 100]], "fields": ["count(name)"]},
            self.mine({"fields": ["name", LIMIT]}),
        ):
            with self.subTest(params=params):
                self.assert_refused(CUST, params, LIMIT)
        # Every alias is refused for everyone (the first read of DENY-63, L1): one spelled like a column (the database
        # groups by the column first) and one that matches no column (else the two answers would tell which names
        # exist).
        like_a_column = {"fields": ["count(name)", f"customer_name as {LIMIT.upper()}"], "group_by": LIMIT.upper()}
        for alias in (self.mine(like_a_column), self.mine({"fields": [f"name as {LIMIT}"]}),
                      self.mine({"fields": [f"name as {UNKNOWN}"]})):
            with self.subTest(alias=alias):
                self.assertEqual(self.get("hidden", CUST, alias), REFUSED)
                self.assertEqual(self.get("full", CUST, alias), REFUSED)
        # Allowed control: the full user's answers depend on the value, in the right order.
        self.assertEqual(self.names(self.data("full", CUST, {"filters": [name_like, [LIMIT, ">", 100]]})), ["High"])
        self.assertEqual(self.names(self.data("full", CUST, self.mine({"order_by": f"{LIMIT} desc"}))), ["High", "Low"])
        self.assertEqual(self.names(self.data("full", CUST, self.mine({"order_by": f"{LIMIT} asc"}))), ["Low", "High"])
        self.assertEqual([list(r.values()) for r in self.data("full", CUST, self.mine({"fields": [f"sum({LIMIT})"]}))],
                         [[9010.0]])
        self.assertEqual(len(self.data("full", CUST, self.mine({"group_by": LIMIT, "fields": ["count(name)"]}))), 2)
        # A list with no hidden name still works for the hidden user, without the value.
        rows = self.data("hidden", CUST, self.mine({"fields": ["*"], "order_by": "name asc"}))
        self.assertEqual(self.names(rows), ["High", "Low"])
        self.assertTrue(all(LIMIT not in r for r in rows))

    def test_03_hidden_child_field_credit_limit(self) -> None:
        _level(CL, "credit_limit", 1)  # the native credit limit, hidden on its own level
        table = f"`tab{CL}`"
        for params in (
            {"filters": [[CL, "credit_limit", ">", 100]]},
            self.mine({"fields": ["name", f"{table}.company"], "order_by": f"{table}.`CREDIT_LIMIT` desc"}),
            self.mine({"fields": ["name", f"{table}.company"], "order_by": f"{table}.`CREDIT_LIMIT` asc"}),
            self.mine({"fields": ["name", f"{table}.credit_limit"]}),
            self.mine({"fields": ["name", "credit_limits.credit_limit"]}),
            self.mine({"fields": [f"sum({table}.credit_limit)"]}),
        ):
            with self.subTest(params=params):
                self.assert_refused(CUST, params, "credit_limit")
        self.assertEqual(self.names(self.data("full", CUST, {"filters": [["name", "like", self.p + "%"],
                                                                         [CL, "credit_limit", ">", 100]]})), ["High"])
        rows = self.data("full", CUST, self.mine({"fields": ["name", f"{table}.credit_limit"], "order_by": "name asc"}))
        self.assertEqual([r["credit_limit"] for r in rows], [9000.0, 10.0])

    def test_04_child_table_hidden_through_its_table_field(self) -> None:
        _level(CUST, "credit_limits", 1)  # the table field hidden, its child field left on level 0
        table = f"`tab{CL}`"
        for params in (  # without the guard the engine answers all of these from the child rows
            {"filters": [[CL, "credit_limit", ">", 100]]},
            self.mine({"fields": ["name", f"{table}.company"], "order_by": f"{table}.`credit_limit` desc"}),
            self.mine({"fields": ["name", f"{table}.credit_limit"]}),
            self.mine({"fields": ["name", "credit_limits.credit_limit"]}),
        ):
            with self.subTest(params=params):
                self.assert_refused(CUST, params, "credit_limit")
        rows = self.data("full", CUST, self.mine({"fields": ["name", f"{table}.company"],
                                                   "order_by": f"{table}.`credit_limit` desc"}))
        self.assertEqual(self.names(rows), ["High", "Low"])

    def test_05_item_hidden_cost(self) -> None:
        for params in (
            {"filters": [[COST, ">", 100]]},
            {"filters": [[f"ifnull({COST}, '.name.')", ">", 100]]},
            self.mine({"order_by": f"{COST.upper()} desc"}),
            self.mine({"order_by": f"{COST.upper()} asc"}),
            self.mine({"group_by": COST.upper(), "fields": ["count(name)"]}),
            self.mine({"fields": [f"sum({COST})"]}),
        ):
            with self.subTest(params=params):
                self.assert_refused(ITEM, params, COST)
        self.assertEqual(self.names(self.data("full", ITEM, self.mine({"order_by": f"{COST} desc"}))), ["High", "Low"])
        self.assertEqual([list(r.values()) for r in self.data("full", ITEM, self.mine({"fields": [f"sum({COST})"]}))],
                         [[9010.0]])

    def test_06_sales_order_sorted_by_the_joined_customers_hidden_field(self) -> None:
        for params in (
            self.mine({"fields": ["name", "customer.customer_name"], "order_by": f"{LIMIT} desc"}),
            self.mine({"fields": ["name", "customer.customer_name"], "order_by": f"{LIMIT} asc"}),
            self.mine({"fields": ["name", f"customer.{LIMIT}"]}),
        ):
            with self.subTest(params=params):
                self.assert_refused(SO, params, LIMIT)
        rows = self.data("full", SO, self.mine({"fields": ["name", f"customer.{LIMIT}"], "order_by": "name asc"}))
        self.assertEqual([r[LIMIT] for r in rows], [9000.0, 10.0])

    def test_07_other_list_and_count_routes_are_closed_to_callers(self) -> None:
        """No guard here: the route guard answers its bare 404 before any field is read."""
        port = os.environ.get("ENGINE_PORT", "8000")
        listing = {"doctype": CUST, "filters": json.dumps([[LIMIT, ">", 100]]), "fields": json.dumps(["name"])}
        for method, path in (
            ("POST", "/api/method/frappe.client.get_list"), ("GET", "/api/method/frappe.client.get_list"),
            ("POST", "/api/method/frappe.client.get_count"), ("POST", "/api/method/frappe.client.get_value"),
            ("POST", "/api/method/frappe.desk.reportview.get"), ("POST", "/api/method/frappe.desk.reportview.get_count"),
            ("POST", "/api/method/frappe.desk.reportview.export_query"),
            ("POST", "/api/method/frappe.desk.query_report.run"),
            ("GET", "/api/v2/document/Customer"), ("GET", f"/api/resource/{urllib.parse.quote(CL)}"),
            ("HEAD", "/api/resource/Customer"),
        ):
            body = urllib.parse.urlencode(listing).encode() if method == "POST" else None
            url = f"http://127.0.0.1:{port}{path}" + ("" if body else "?" + urllib.parse.urlencode(listing))
            req = urllib.request.Request(url, data=body, method=method, headers={
                "Host": self._site, "Authorization": self.auth["hidden"],
                "Content-Type": "application/x-www-form-urlencoded"})
            req.add_unredirected_header("X-Internal-Token", os.environ["ENGINE_INTERNAL_TOKEN"])
            with self.subTest(method=method, path=path):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(req, timeout=60)
                self.assertEqual(caught.exception.code, 404)

    def test_08_a_single_record_read_is_not_touched(self) -> None:
        status, _type, body = self.get("hidden", f"{CUST}/{self.p}High", {})
        self.assertEqual(status, 200, body[:300])
        self.assertIn(json.loads(body)["data"].get(LIMIT), (None, 0, 0.0))  # the engine blanks the hidden value

    def test_09_a_tree_filter_value_is_one_record_name_never_a_filter(self) -> None:
        """The engine looks a tree operator's value up with no level check; a filter dict there reads the hidden rank."""
        mine = ["name", "like", self.p + "%"]
        for params in (
            {"filters": [mine, ["territory", "descendants of", {RANK: [">", 100]}]]},
            {"filters": [mine, ["territory", "descendants of", {RANK: [">", 100000]}]]},
            {"filters": [mine], "or_filters": {"territory": ["descendants of", {RANK: [">", 100]}]}},
        ):
            with self.subTest(params=params):
                self.assert_refused(CUST, params, RANK)
        rows = self.data("hidden", CUST, {"filters": [mine, ["territory", "descendants of", self.territories[0]]],
                                          "order_by": "name asc"})
        self.assertEqual(self.names(rows), ["High", "Low"])

    def test_10_meta_columns_stay_usable_and_never_hide_behind_an_alias(self) -> None:
        rows = self.data("hidden", CUST, self.mine({"fields": ["name", "_user_tags"], "order_by": "_assign asc",
                                                     "group_by": "name"}))
        self.assertEqual(sorted(self.names(rows)), ["High", "Low"])
        alias = self.mine({"fields": ["count(name)", "name as _COMMENTS"], "group_by": "_COMMENTS"})
        self.assertEqual(self.get("hidden", CUST, alias), REFUSED)  # the database groups by the real column first
        self.assertEqual(self.get("full", CUST, alias), REFUSED)
