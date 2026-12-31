"""ERP-008 DENY-63 offline: the list route guard against a stand-in site (no bench).

`list_field_guard.check` decides on names alone; `enforce_list_fields` is the engine hook around it. The stand-in
schema follows the engine's rules: a child type is read on its parent's levels, the engine's permitted list holds the
standard columns and `_comments`. The bench class (`test_erp_008_hidden_field_real_bench`) runs the same cases over
HTTP on the pinned engine.
"""
from __future__ import annotations

import ast
import json
import types
import unittest
from pathlib import Path
from unittest import mock

from werkzeug.exceptions import NotFound

from change_engine.api import list_field_guard as g
from change_engine.api import route_guard
from change_engine.api.route_guard import READ_ROUTE_DOCTYPES

STANDARD = {"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx"}
OPTIONAL = {"_user_tags", "_comments", "_assign", "_liked_by"}
CHILD_COLUMNS = {"parent", "parentfield", "parenttype"}
SITE = {  # type: {"levels": {field: level}, "tables": [(fieldname, child, level)], "links": {field: target}}
    "Customer": {"levels": {"customer_name": 0, "custom_credit_limit": 1, "territory": 0, "account_manager": 1},
                 "tables": [("credit_limits", "Customer Credit Limit", 0)],
                 "links": {"territory": "Territory", "account_manager": "User"}},
    "Customer Credit Limit": {"levels": {"company": 0, "credit_limit": 1}, "tables": [], "links": {}},
    "Territory": {"levels": {"territory_name": 0, "territory_secret": 1}, "tables": [], "links": {}},
    "User": {"levels": {"full_name": 0}, "tables": [], "links": {}},
}
HIDDEN, FULL = {0}, {0, 1}


class FakeSchema:
    def __init__(self, levels: set[int], table_level: int = 0) -> None:
        self.levels, self.table_level = levels, table_level

    def permitted(self, doctype: str, parenttype: str | None) -> set[str]:
        is_child = doctype == "Customer Credit Limit"
        if is_child and not parenttype:
            return set(STANDARD)
        readable = {f for f, level in SITE[doctype]["levels"].items() if level in self.levels}
        return STANDARD | (CHILD_COLUMNS if is_child else set()) | readable  # the engine lists no meta columns

    def table_fields(self, doctype: str) -> list[tuple[str, str, int]]:
        if doctype == "Customer":
            return [(f, child, self.table_level) for f, child, _level in SITE[doctype]["tables"]]
        return list(SITE[doctype]["tables"])

    def link_fields(self, doctype: str) -> dict[str, str]:
        return dict(SITE[doctype]["links"])

    def readable_levels(self, doctype: str) -> set[int]:
        return set(self.levels)


def allowed(params: dict, levels: set[int] = FULL, table_level: int = 0) -> bool:
    try:
        g.check("Customer", params, FakeSchema(levels, table_level))
        return True
    except g.Refused:
        return False


HIDDEN_CASES = (  # each is refused for the hidden user and allowed for the full user
    {"filters": [["custom_credit_limit", ">", 100]]},
    {"filters": {"custom_credit_limit": [">", 100]}},
    {"filters": json.dumps([["Customer", "custom_credit_limit", ">", 100]])},
    {"or_filters": [["custom_credit_limit", ">", 100]]},
    {"order_by": "custom_credit_limit desc"},
    {"order_by": "`tabCustomer`.`custom_credit_limit` asc"},
    {"order_by": "name asc, custom_credit_limit desc"},
    {"group_by": "custom_credit_limit", "fields": ["count(name)"]},
    {"fields": ["sum(custom_credit_limit)"]},
    {"fields": ["max(`tabCustomer`.custom_credit_limit)"]},
    {"fields": ["count(distinct custom_credit_limit)"]},
    {"fields": ["name", "custom_credit_limit"]},
    {"fields": ["count(name)"], "filters": [["custom_credit_limit", ">", 100]]},
    {"filters": [["Customer Credit Limit", "credit_limit", ">", 100]]},
    {"fields": ["name", "`tabCustomer Credit Limit`.credit_limit"]},
    {"fields": ["name", "credit_limits.credit_limit"]},
    {"fields": ["sum(`tabCustomer Credit Limit`.`credit_limit`)"]},
    {"fields": ["name", "`tabCustomer Credit Limit`.company"], "order_by": "`tabCustomer Credit Limit`.credit_limit desc"},
    {"fields": ["name", "territory.territory_secret"]},
    {"fields": ["name", "account_manager.full_name"]},  # the link field itself is hidden: its value would show
    {"filters": [["account_manager", "descendants of", "x"]]},
)
REFUSED_FOR_EVERYONE = (  # an unknown name, another spelling, an expression or a shape the guard does not expect
    {"filters": [["custom_erp008_nosuch", ">", 100]]},
    {"filters": [["ifnull(custom_credit_limit, '.name.')", ">", 100]]},
    {"filters": [["Customer", "ifnull(custom_credit_limit, '.name.')", ">", 100]]},
    {"or_filters": {"ifnull(custom_credit_limit, 0)": [">", 100]}},
    {"filters": [["`tabCustomer`.`custom_credit_limit`", ">", 100]]},
    {"filters": [["CUSTOM_CREDIT_LIMIT", ">", 100]]},
    {"filters": [["credit_limit", ">", 100]]},  # a child field without its type: the engine would guess the table
    {"filters": [["Territory", "territory_name", "=", "x"]]},  # a type that is no child table of the listed one
    {"filters": ["custom_credit_limit", ">", 100]},  # a flat condition: the engine would swap fields and filters
    {"filters": [["name", "=", "x", "y", "z"]]},
    {"filters": "not json"},
    {"filters": [["_comments", "like", "%x%"]]},
    {"order_by": "CUSTOM_CREDIT_LIMIT desc"},
    {"order_by": "`tabCustomer`.`Custom_Credit_Limit` desc"},
    {"order_by": "abs(custom_credit_limit) desc"},
    {"order_by": "-custom_credit_limit"},
    {"order_by": "(custom_credit_limit)"},
    {"order_by": "name desc -- x"},
    {"order_by": "name /* x */ desc"},
    {"order_by": "name desc; select 1"},
    {"order_by": "nam\u0435 desc"},  # a Cyrillic letter
    {"order_by": "name\u00a0desc"},  # a no-break space, which the pattern's spaces would match
    {"order_by": "tabTerritory.name desc"},  # an unquoted table that is no child table of the listed type
    {"order_by": ["name desc"]},
    {"order_by": "`tabCustomer_1`.`custom_credit_limit` desc"},  # a link table alias
    {"order_by": "custom_erp008_nosuch desc"},
    {"order_by": "_comments desc"},
    {"group_by": "CUSTOM_CREDIT_LIMIT"},
    {"group_by": "custom_credit_limit desc"},
    {"group_by": "_comments"},
    {"fields": ["custom_credit_limit > 100 as big"]},
    {"fields": ["custom_credit_limit > 100"]},  # the expression alone, now that every alias is refused anyway
    {"fields": ["customer_name + 0"]},
    {"fields": ["sum(name * 0 + custom_credit_limit)"]},
    {"fields": ["sum(*)"]},
    {"fields": ["count(distinct *)"]},
    {"fields": ["* as x"]},
    {"fields": [["name"]]},  # a list of lists: the engine would read it as filters
    {"fields": [{"credit_limits": ["credit_limit"]}]},
    {"fields": "name, custom_credit_limit"},
    {"fields": ["_comments"]},
    {"fields": ["name as CUSTOM_CREDIT_LIMIT"], "group_by": "CUSTOM_CREDIT_LIMIT"},  # an alias spelled like a column
    {"fields": ["customer_name as Territory_Secret"]},  # a column of a linked type, in another case
    {"fields": ["customer_name as company"]},  # a column of a child type
    {"fields": ["name", "territory.TERRITORY_NAME"]},
    {"fields": ["name", "nosuch.territory_name"]},
    {"fields": ["name", "`customer`.territory_name"]},
    {"fields": ["count(name) as n", "name as _COMMENTS"], "group_by": "_COMMENTS"},  # a meta column of the table
    {"fields": ["name as Custom_Old_Secret"], "order_by": "Custom_Old_Secret"},  # a removed field's column
    # The first read of DENY-63, L1: every alias, also one that matches no column (else the answer tells which names
    # exist)
    {"fields": ["name as custom_nosuch"]},
    {"fields": ["count(*) as n", "territory"], "group_by": "territory", "order_by": "n desc"},
    {"fields": ["`tabCustomer`.`customer_name` as label"], "order_by": "label asc"},
    {"fields": ["customer_name AS `label`"]},
    {"fields": ["sum(idx) as total"]},
    # The same aliases written without `as` (`x y`), which the database reads as an alias too; each case is refused
    # by its alias alone (no group or order name that would be refused anyway)
    {"fields": ["name custom_nosuch"]},
    {"fields": ["name CUSTOM_CREDIT_LIMIT"]},
    {"fields": ["count(*) n", "territory"], "group_by": "territory"},
    {"fields": ["`tabCustomer`.`customer_name` label"]},
    {"fields": ["customer_name `label`"]},
    {"fields": ["sum(idx) total"]},
    # L6: `fields` is ASCII only (the pattern's spaces would match a no-break or em space)
    {"fields": ["customer_name\u00a0"]},
    {"fields": ["count(\u2003name)"]},
    {"filters": [["territory", "descendants of", {"territory_secret": [">", 100]}]]},  # read with no level check
    {"filters": [["territory", "descendants of (inclusive)", ["x"]]]},
    {"filters": {"territory": ["ancestors of", {"name": "x"}]}},
    # A tree operator in capitals is still a tree operator (the engine lowers the operator): its value is one name
    {"filters": [["territory", "DESCENDANTS OF (INCLUSIVE)", ["x"]]]},
    {"filters": {"territory": ["Ancestors Of", ["x"]]}},
    {"filters": [["customer_name", "=", {"name": "x"}]]},
    {"filters": [["customer_name", "in", [["x"]]]]},
    {"filters": [["customer_name", ["="], "x"]]},
    {"filters": {"customer_name": ["=", "x", "y"]}},
    {"filters": {"customer_name": ["="]}},
    {"filters": {"Customer Credit Limit": ["company", "=", "x"]}},  # the engine reads only the first two
)
ALLOWED_FOR_EVERYONE = (
    {},
    {"fields": ["*"]},
    {"fields": json.dumps(["name", "customer_name"]), "order_by": "name desc", "filters": [["name", "like", "C%"]]},
    {"fields": ["count(*)", "territory"], "group_by": "territory", "order_by": "territory desc"},
    {"fields": ["`tabCustomer`.`customer_name`", "sum(idx)", "count(distinct territory)"], "order_by": "customer_name asc"},
    {"filters": {"customer_name": "x"}, "or_filters": [["Customer", "name", "=", "y"]]},
    {"fields": ["name", "`tabCustomer Credit Limit`.company"], "order_by": "`tabCustomer Credit Limit`.`company` asc"},
    {"fields": ["name", "credit_limits.company", "territory.territory_name"]},
    {"filters": [["Customer Credit Limit", "parent", "like", "C%"]]},
    {"order_by": "tabCustomer.customer_name asc"},
    {"order_by": "modified desc", "group_by": "", "filters": "", "fields": None},
    {"filters": [["_user_tags", "like", "%vip%"]], "order_by": "_assign asc"},
    {"fields": ["name", "_liked_by", "_seen"], "group_by": "_user_tags"},
    {"filters": [["territory", "descendants of (inclusive)", "All Territories"], ["name", "in", ["a", "b"]],
                 ["creation", "between", ["2024-01-01", "2024-12-31"]], ["customer_name", "is", "set"]]},
    {"filters": {"customer_name": ["like", "%x%"], "territory": "North", "idx": 1, "docstatus": None}},
)


class CheckTests(unittest.TestCase):
    def test_a_hidden_name_is_refused_only_for_the_user_who_cannot_read_it(self) -> None:
        for params in HIDDEN_CASES:
            with self.subTest(params=params):
                self.assertFalse(allowed(params, HIDDEN))
                self.assertTrue(allowed(params, FULL))

    def test_unknown_names_other_spellings_expressions_and_odd_shapes_are_refused_for_everyone(self) -> None:
        for params in REFUSED_FOR_EVERYONE:
            with self.subTest(params=params):
                self.assertFalse(allowed(params, HIDDEN))
                self.assertFalse(allowed(params, FULL))

    def test_plain_lists_keep_working_for_everyone(self) -> None:
        for params in ALLOWED_FOR_EVERYONE:
            with self.subTest(params=params):
                self.assertTrue(allowed(params, HIDDEN))
                self.assertTrue(allowed(params, FULL))

    def test_a_hidden_table_field_hides_every_field_of_its_child_table(self) -> None:
        for params in ({"filters": [["Customer Credit Limit", "company", "=", "x"]]},
                       {"fields": ["name", "credit_limits.company"]},
                       {"fields": ["name", "`tabCustomer Credit Limit`.company"],
                        "order_by": "`tabCustomer Credit Limit`.company asc"}):
            with self.subTest(params=params):
                self.assertTrue(allowed(params, HIDDEN, table_level=0))
                self.assertFalse(allowed(params, HIDDEN, table_level=1))
                self.assertTrue(allowed(params, FULL, table_level=1))


class TwoTableFields(FakeSchema):
    """One child type under two table fields of the listed type, the second on level 1 (the first read of DENY-63,
    L6)."""

    def table_fields(self, doctype: str) -> list[tuple[str, str, int]]:
        extra = [("old_credit_limits", "Customer Credit Limit", 1)] if doctype == "Customer" else []
        return super().table_fields(doctype) + extra


class ChildUnderTwoTableFieldsTests(unittest.TestCase):
    def test_a_child_type_is_read_only_when_every_table_field_holding_it_is_readable(self) -> None:
        for params in ({"filters": [["Customer Credit Limit", "company", "=", "x"]]},
                       {"fields": ["name", "`tabCustomer Credit Limit`.company"]},
                       {"order_by": "`tabCustomer Credit Limit`.company asc"}):
            with self.subTest(params=params):
                self.assertRaises(g.Refused, g.check, "Customer", params, TwoTableFields(HIDDEN))
                g.check("Customer", params, TwoTableFields(FULL))  # allowed control


class CommentsListed(FakeSchema):
    """An engine whose permitted list carries `_comments` (it lists meta columns found in the metadata)."""

    def permitted(self, doctype: str, parenttype: str | None) -> set[str]:
        return super().permitted(doctype, parenttype) | OPTIONAL


class CommentsTests(unittest.TestCase):
    def test_comments_are_never_a_name_even_when_the_engine_lists_them(self) -> None:
        for params in ({"filters": [["_comments", "like", "%x%"]]}, {"order_by": "_comments desc"},
                       {"fields": ["name", "_comments"]}, {"fields": ["name", "territory._comments"]}):
            with self.subTest(params=params):
                self.assertRaises(g.Refused, g.check, "Customer", params, CommentsListed(FULL))
        g.check("Customer", {"filters": [["_user_tags", "like", "%x%"]]}, CommentsListed(FULL))


class FakeFrappe:
    """Just enough of the engine for the hook: the request, the parsed parameters, the session user and a logger."""

    def __init__(self, path: str, params: dict, method: str = "GET") -> None:
        self.local = types.SimpleNamespace(request=types.SimpleNamespace(path=path, method=method))
        self.form_dict = dict(params)
        self.session = types.SimpleNamespace(user="u@example.invalid")
        self.logged: list[str] = []

    def logger(self, _name: str) -> "FakeFrappe":
        return self

    def warning(self, fmt: str, *args: object) -> None:
        self.logged.append(fmt % args)


def run_hook(path: str, params: dict, levels: set[int] = HIDDEN, method: str = "GET", schema=None):
    fake = FakeFrappe(path, params, method)
    with mock.patch.object(g, "frappe", fake), \
            mock.patch.object(g, "FrappeSchema", lambda _user: schema or FakeSchema(levels)):
        try:
            g.enforce_list_fields()
        except NotFound as exc:
            resp = exc.get_response()
            return (resp.status_code, resp.mimetype, resp.get_data(as_text=True)), fake.logged
    return None, fake.logged


class HookTests(unittest.TestCase):
    LIST = "/api/resource/Customer"

    def test_hidden_and_unknown_names_get_the_same_bare_refusal(self) -> None:
        answers = set()
        for params in ({"order_by": "custom_credit_limit desc"}, {"order_by": "custom_erp008_nosuch desc"},
                       {"filters": [["custom_credit_limit", ">", 1]]}, {"filters": [["custom_erp008_nosuch", ">", 1]]},
                       {"fields": ["sum(custom_credit_limit)"]}, {"fields": ["sum(custom_erp008_nosuch)"]}):
            answer, logged = run_hook(self.LIST, params)
            answers.add(answer)
            self.assertEqual(logged, ["blocked request: list_field"])  # no name, no value in the log line
        self.assertEqual(answers, {(404, "text/plain", "Not Found")})

    def test_the_full_user_and_plain_lists_pass_through(self) -> None:
        self.assertEqual(run_hook(self.LIST, {"order_by": "custom_credit_limit desc"}, FULL), (None, []))
        self.assertEqual(run_hook(self.LIST, {"limit_page_length": "20"}), (None, []))

    def test_only_the_caller_list_route_is_judged(self) -> None:
        bad = {"order_by": "CUSTOM_CREDIT_LIMIT desc", "filters": "not json"}
        for path, method in (("/api/resource/Customer/CUST-1", "GET"), ("/api/resource/Customer", "POST"),
                             ("/api/resource/ToDo", "GET"), ("/api/method/frappe.client.get_list", "POST"),
                             ("/api/method/change_engine.api.endpoints.get_runtime_policies", "POST")):
            with self.subTest(path=path, method=method):
                self.assertEqual(run_hook(path, bad, method=method), (None, []))
        for doctype in READ_ROUTE_DOCTYPES:
            with self.subTest(doctype=doctype):
                self.assertIsNotNone(run_hook(f"/api/resource/{doctype}", bad)[0])

    def test_an_error_while_deciding_refuses(self) -> None:
        class Broken(FakeSchema):
            def permitted(self, doctype, parenttype):
                raise RuntimeError("metadata unavailable")

        answer, _logged = run_hook(self.LIST, {"order_by": "name desc"}, schema=Broken(FULL))
        self.assertEqual(answer, (404, "text/plain", "Not Found"))

    def test_every_path_the_route_guard_lets_through_as_a_list_is_judged_and_no_other(self) -> None:
        # The first read of DENY-63, L3: the field guard's path rule and `route_guard._RESOURCE` must agree. A path is
        # a list here when the route guard lets a GET through and it names no record (nothing after
        # `/api/resource/<type>`). Widening either pattern alone (a trailing slash, `//`, a version prefix, a second
        # segment) turns this red.
        token = "t" * 40
        doctypes = (*READ_ROUTE_DOCTYPES, "ToDo", "customer", "Sales%20Order", "Customer%2F")
        prefixes = ("/api/resource/", "/api/v1/resource/", "/api/v2/resource/", "/api/resource//", "/API/resource/",
                    "/api/Resource/", "//api/resource/", "/api/resource")
        suffixes = ("", "/", "//", "/CUST-1", "/CUST-1/", "/a/b", "%2F", "/%2F", ";x", "/ ", " ", "/.", "\n")
        lists = judged = 0
        for doctype in doctypes:
            for prefix in prefixes:
                for suffix in suffixes:
                    path = f"{prefix}{doctype}{suffix}"
                    lets_through = route_guard.decide("GET", path, token, token).allowed
                    names_a_record = path.startswith("/api/resource/") and path.count("/") >= 4 and \
                        path.split("/", 4)[4] != ""
                    is_list = lets_through and not names_a_record
                    found = g._list_doctype(types.SimpleNamespace(method="GET", path=path))
                    with self.subTest(path=path):
                        self.assertEqual(found is not None, is_list)
                    lists += is_list
                    judged += found is not None
        self.assertEqual((lists, judged), (len(READ_ROUTE_DOCTYPES), len(READ_ROUTE_DOCTYPES)))

    def test_the_engine_runs_it_as_an_auth_hook(self) -> None:
        tree = ast.parse((Path(g.__file__).parents[1] / "hooks.py").read_text())
        hooks = {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name) and t.id in ("auth_hooks", "before_request")}
        self.assertEqual(hooks["auth_hooks"], ["change_engine.api.list_field_guard.enforce_list_fields"])
        self.assertNotIn("change_engine.api.list_field_guard.enforce_list_fields", hooks["before_request"])
        self.assertTrue(callable(g.enforce_list_fields))


if __name__ == "__main__":
    unittest.main()
