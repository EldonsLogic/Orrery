"""ERP-008 DENY-63 (ADR-0039 items 23 and 24): a hidden field is never a filter, sort, group-by, count or sum.

The one list route a caller can reach is `GET /api/resource/<type>` for the types in `route_guard.READ_ROUTE_DOCTYPES`.
This module is an `auth_hooks` entry: the engine runs it inside its own authentication step, after an API key or
token has set the user and before the request is dispatched, so it judges the real caller. It authenticates nobody
and changes no user. Every other path returns at once, so the adapter's own reads and background jobs never pass here.

On the list route every name the caller sends in `fields`, `filters`, `or_filters`, `order_by` and `group_by` must
resolve, by exact spelling, to a column this user may read: on the type itself, on one of its child tables (and then
every table field of the type that holds that child table must be readable too), or, in `fields` only, through a link
or table field of the type that the user may read. The meta columns `_user_tags`, `_assign`, `_liked_by` and `_seen`
of the type stay usable; `_comments` never is. Filter values must be plain values (or a flat list of them), and a tree
operator's value one record name. Anything else is refused: an unknown name, a hidden one, a name in
another spelling, an expression, a quote, a comment, an alias that matches a column, a shape this module does not
expect, or any error while deciding. Hidden and unknown names reach the same refusal: the route guard's bare 404,
with no field name and no engine text. A caller who may read every name sent gets the engine's own answer unchanged.

Why the engine's own checks are not enough (frappe 15.131.0 at 60bcacf2, `model/db_query.py`):
- `validate_fieldlevel_permissions_for_sort` gates a sort or group-by name only when `meta.get_field` finds it with a
  level above 0, and the database matches column names in any case: `CUSTOM_X desc` sorts by the hidden `custom_x`.
  A bare sort name that is no field of the listed type is not checked at all, yet resolves to a joined link table.
- `can_read_field` passes a filter whose name is no field, so `ifnull(custom_x, '.name.')` filters by the hidden
  value: `reportview.is_standard` reads the text after the first dot as `name` and skips its own check.
- `can_read_field` and `is_permitted_column` read only a child field's own level, never the level of the table field
  that holds the child table.
- `prepare_filter_condition` looks a tree operator's value up on the link's tree type with no permission check, so
  `["territory", "descendants of", {"hidden": [">", 100]}]` filters by a hidden field of that type.
- An alias is resolved after a real column in a group-by, so `name as _COMMENTS` grouped by `_COMMENTS` groups by the
  comment cache column; aliases are therefore checked against the table's own columns, not only the metadata's.
- A hidden name is refused with a 403 that names it, an unknown one with a 417 or 500, and `sum(hidden)` answers 200.
"""
from __future__ import annotations

import json
import re
from typing import Any, Protocol

from werkzeug.exceptions import NotFound
from werkzeug.wrappers import Response

from change_engine.api.route_guard import READ_ROUTE_DOCTYPES

try:
    import frappe
except ImportError:  # the offline tests hand in a stand-in schema
    frappe = None

LIST_PARAMS = ("fields", "filters", "or_filters", "order_by", "group_by")
_LIST_PATH = re.compile(r"/api/resource/([^/]+)")
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_DOCTYPE = r"[A-Za-z0-9][A-Za-z0-9 _-]*"


def _ref(n: str = "") -> str:
    """A column reference: bare or quoted, with an optional `tabType` (quoted, or unquoted without spaces) or field
    prefix. `n` keeps the group names apart when two references sit in one pattern."""
    return (rf"(?:`tab(?P<qt{n}>{_DOCTYPE})`\.|(?P<up{n}>{_NAME})\.)?"
            rf"(?:`(?P<qf{n}>{_NAME})`|(?P<uf{n}>{_NAME}))")


_ALIAS = rf"(?:\s+(?i:as)\s+(?:`(?P<qa>{_NAME})`|(?P<ua>{_NAME})))?"
_FIELD_ITEM = re.compile(
    rf"\s*(?:(?P<agg>(?i:count|sum|avg|min|max))\(\s*(?P<distinct>(?i:distinct)\s+)?(?:(?P<inner_star>\*)|{_ref()})\s*\)"
    rf"|(?P<star>\*)|{_ref('2')}){_ALIAS}\s*")
_SORT_ITEM = re.compile(rf"\s*{_ref()}(?:\s+(?P<dir>(?i:asc|desc)))?\s*")
_GROUP_ITEM = re.compile(rf"\s*{_ref()}\s*")
_NEVER = frozenset({"_comments"})  # the engine's comment cache column: never a name a caller may send
# The engine's other meta columns on the listed type: no level, readable by every reader (not in the field list).
_META_COLUMNS = frozenset({"_user_tags", "_assign", "_liked_by", "_seen"})
# frappe `database/utils.py` NestedSetHierarchy: the value names one record of the link's tree type, which the engine
# looks up with no permission check (`db_query.py` `prepare_filter_condition`), so a filter dict there would be read.
TREE_OPERATORS = frozenset({"ancestors of", "descendants of", "not ancestors of", "not descendants of",
                            "descendants of (inclusive)"})
_SCALAR = (str, int, float, bool, type(None))


class Refused(Exception):
    """A list request that names something this caller may not use. Always answered with the same bare 404."""


class Schema(Protocol):
    """What the decision needs to know about the site and the caller (the bench uses `FrappeSchema`)."""

    def permitted(self, doctype: str, parenttype: str | None) -> set[str]: ...
    def table_fields(self, doctype: str) -> list[tuple[str, str, int]]: ...  # (fieldname, child type, level)
    def link_fields(self, doctype: str) -> dict[str, str]: ...  # Link fieldname -> target type
    def readable_levels(self, doctype: str) -> set[int]: ...
    def columns(self, doctype: str) -> set[str]: ...


def _refusal() -> NotFound:
    return NotFound(response=Response("Not Found", status=404, mimetype="text/plain"))


def _load(value: Any, kinds: tuple[type, ...]) -> Any:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise Refused("shape") from None
    if not isinstance(value, kinds):
        raise Refused("shape")
    return value


class _Request:
    def __init__(self, doctype: str, schema: Schema) -> None:
        self.doctype, self.s = doctype, schema
        self.children = {}
        for fieldname, child, level in schema.table_fields(doctype):
            self.children.setdefault(child, []).append((fieldname, level))

    def child_readable(self, child: str) -> bool:
        levels = self.s.readable_levels(self.doctype)
        return all(level in levels for _fieldname, level in self.children[child])

    def column(self, doctype: str, fieldname: str) -> None:
        """Refuse unless `fieldname` is a column of `doctype` (the listed type or one of its child types) the caller
        may read, spelled exactly as the site spells it."""
        if fieldname in _NEVER:
            raise Refused("name")
        if doctype == self.doctype:
            if fieldname in _META_COLUMNS or fieldname in self.s.permitted(doctype, None):
                return
        elif doctype in self.children and self.child_readable(doctype):
            if fieldname in self.s.permitted(doctype, self.doctype):
                return
        raise Refused("name")

    def ref(self, m: re.Match, suffix: str = "", via: bool = False) -> None:
        table, prefix = m.group("qt" + suffix), m.group("up" + suffix)
        fieldname = m.group("qf" + suffix) or m.group("uf" + suffix)
        if table is not None:
            return self.column(table, fieldname)
        if prefix is None:
            return self.column(self.doctype, fieldname)
        if via and prefix in self.s.link_fields(self.doctype):  # `link.field`: the engine joins the target type
            self.column(self.doctype, prefix)
            if fieldname in _NEVER or fieldname not in self.s.permitted(self.s.link_fields(self.doctype)[prefix], None):
                raise Refused("name")
            return None
        for table_field, child, _level in self.s.table_fields(self.doctype):
            if via and prefix == table_field:  # `table.field`: the engine reads it as the child type
                return self.column(child, fieldname)
        if prefix.startswith("tab") and " " not in prefix:  # unquoted `tabType.field`
            return self.column(prefix[3:], fieldname)
        raise Refused("name")

    def scope_columns(self) -> set[str]:
        names = set(self.s.columns(self.doctype))
        for child in self.children:
            names |= self.s.columns(child)
        for target in self.s.link_fields(self.doctype).values():
            names |= self.s.columns(target)
        return {n.casefold() for n in names}

    def fields(self, raw: Any) -> set[str]:
        """Check `fields`; return the aliases it defines (a sort or group-by may name them)."""
        aliases: set[str] = set()
        for item in _load(raw, (list,)):
            if not isinstance(item, str) or not item.isascii():
                raise Refused("shape")
            m = _FIELD_ITEM.fullmatch(item)
            if not m:
                raise Refused("shape")
            if m.group("agg"):
                if m.group("inner_star"):
                    if m.group("agg").lower() != "count" or m.group("distinct"):
                        raise Refused("shape")
                else:
                    self.ref(m)
            elif m.group("star"):
                if m.group("qa") or m.group("ua"):
                    raise Refused("shape")
            else:
                self.ref(m, "2", via=True)
            alias = m.group("qa") or m.group("ua")
            if alias is not None:
                if alias.casefold() in self.scope_columns():  # MariaDB groups by a column before an alias
                    raise Refused("alias")
                aliases.add(alias)
        return aliases

    def filters(self, raw: Any) -> None:
        conditions = _load(raw, (list, dict))
        if isinstance(conditions, dict):  # {field: value} or {field: [operator, value]}, as `make_filter_tuple` reads it
            pairs = []
            for key, value in conditions.items():
                if isinstance(value, (list, tuple)) and len(value) != 2:
                    raise Refused("shape")
                pairs.append([key, *value] if isinstance(value, (list, tuple)) else [key, "=", value])
            conditions = pairs
        for cond in conditions:
            if not isinstance(cond, (list, tuple)):
                raise Refused("shape")
            if len(cond) == 3:
                doctype, fieldname, operator, value = self.doctype, *cond
            elif len(cond) == 4:
                doctype, fieldname, operator, value = cond
            else:
                raise Refused("shape")
            if not isinstance(doctype, str) or not isinstance(fieldname, str) or not isinstance(operator, str):
                raise Refused("shape")
            if operator.lower() in TREE_OPERATORS:
                if not isinstance(value, str):
                    raise Refused("shape")
            elif isinstance(value, (list, tuple)):
                if not all(isinstance(v, _SCALAR) for v in value):
                    raise Refused("shape")
            elif not isinstance(value, _SCALAR):
                raise Refused("shape")
            self.column(doctype, fieldname)

    def ordering(self, raw: Any, pattern: re.Pattern, aliases: set[str]) -> None:
        if not isinstance(raw, str) or not raw.isascii():
            raise Refused("shape")
        for item in raw.split(","):
            m = pattern.fullmatch(item)
            if not m:
                raise Refused("shape")
            name = m.group("qf") or m.group("uf")
            if m.group("qt") is None and m.group("up") is None and name in aliases:
                continue
            self.ref(m)


def check(doctype: str, params: dict, schema: Schema) -> None:
    """Raise Refused unless every name in the list parameters `params` is one the caller may read."""
    req = _Request(doctype, schema)
    aliases: set[str] = set()
    if params.get("fields") not in (None, ""):
        aliases = req.fields(params["fields"])
    for key in ("filters", "or_filters"):
        if params.get(key) not in (None, ""):
            req.filters(params[key])
    if params.get("order_by") not in (None, ""):
        req.ordering(params["order_by"], _SORT_ITEM, aliases)
    if params.get("group_by") not in (None, ""):
        req.ordering(params["group_by"], _GROUP_ITEM, aliases)


class FrappeSchema:
    """The site's own metadata and the session user's rights, read through the engine's permission helpers."""

    def __init__(self, user: str) -> None:
        self.user = user

    def permitted(self, doctype: str, parenttype: str | None) -> set[str]:
        from frappe.model import get_permitted_fields
        return set(get_permitted_fields(doctype, parenttype=parenttype, user=self.user, ignore_virtual=True))

    def table_fields(self, doctype: str) -> list[tuple[str, str, int]]:
        return [(df.fieldname, df.options, int(df.permlevel or 0)) for df in frappe.get_meta(doctype).get_table_fields()]

    def link_fields(self, doctype: str) -> dict[str, str]:
        return {df.fieldname: df.options for df in frappe.get_meta(doctype).get_link_fields() if df.fieldtype == "Link"}

    def readable_levels(self, doctype: str) -> set[int]:
        return {int(level) for level in frappe.get_meta(doctype).get_permlevel_access("read", user=self.user)}

    def columns(self, doctype: str) -> set[str]:
        """Every column name in play: the metadata's and the table's own (meta columns and the columns a removed
        custom field leaves behind are only in the table). A type with no table (virtual) has only the first."""
        names = set(frappe.get_meta(doctype).get_valid_columns())
        try:
            names |= set(frappe.db.get_table_columns(doctype))
        except frappe.db.TableMissingError:
            pass
        return names


def _list_doctype(request: Any) -> str | None:
    """The listed type when this request is the caller list route, else None."""
    if request.method != "GET":
        return None
    match = _LIST_PATH.fullmatch(request.path or "")
    if match is None or match[1] not in READ_ROUTE_DOCTYPES:
        return None
    return match[1]


def enforce_list_fields() -> None:
    """`auth_hooks` entry: refuse a list read that names a field the caller may not read (bare 404)."""
    try:
        request = frappe.local.request
        doctype = _list_doctype(request)
        if doctype is None:
            return
        params = {key: frappe.form_dict.get(key) for key in LIST_PARAMS}
        if all(value in (None, "") for value in params.values()):
            return
        check(doctype, params, FrappeSchema(frappe.session.user))
        return
    except Exception:
        pass
    try:
        frappe.logger("route_guard").warning("blocked request: list_field")
    except Exception:
        pass
    raise _refusal()
