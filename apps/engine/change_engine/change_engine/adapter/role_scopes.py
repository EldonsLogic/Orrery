"""ERP-008 slice S1: the scope planner (ADR-0039 item 4, item 14, RM-015, RM-019). Pure code, no engine call, no caller yet.

For every role a member holds and every entity the role grants it says one of three things:
- no place limit: a well-formed `company` or `own_records` scope (the owner-only flag is ADR-0051's, not this file's);
- class 1 (rows for the engine's User Permission table), class 2 (`item`, read only) or class 3 (withheld, one reason code);
- a refusal of the whole role or member (`ScopeRefusal`): unreadable, missing or odd input is never "no limit".

Today every entity a branch, warehouse or department role grants is class 3 (ADR-0039 Consequences): the place guard inside
the site does not exist (`GUARDED_ENTITIES` is empty), `item`'s shown list is not built and the item 14 gates have not passed.
Reason and refusal codes are internal; no customer-visible text is made here, and nothing here names the engine to a customer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from change_engine.adapter.mapping import entity_to_doctype, is_protected_entity, is_valid_entity_id

PLACE_KINDS = ("branch", "warehouse", "department")  # contracts/blueprint.schema.json location.kind and scope.type
ENGINE_PLACE_TYPE = {"branch": "Branch", "warehouse": "Warehouse", "department": "Department"}

# Closed: a type the place guard checks on every place link, before and after every write, with DENY-16, 60, 61 and 65
# passed for it (ADR-0039 item 4 class 1). Empty until that slice of ERP-008 lands; never a caller argument.
GUARDED_ENTITIES: frozenset[str] = frozenset()
# `item`'s server-side shown list (ADR-0039 item 4 class 2) is built and DENY-62 passes with a field added outside an apply.
ITEM_SHOWN_LIST_BUILT = False
# ADR-0039 item 14: the fence and its wait are built and DENY-16, 34, 35, 39, 58 to 63 and 65 pass on the bench.
SCOPE_GATES_PASSED = False

REASONS = frozenset({
    "item_fields_not_hidden",  # class 2 not built: no shown list, or a field on the hidden list cannot be hidden
    "line_type",               # a child type; its rows are judged on the parent (BPL-068)
    "single_type",             # read with strict user permissions off (ADR-0039 item 4 class 1)
    "no_place_field",          # no Link field of the scope's kind on the type itself (RM-019)
    "unchecked_place_field",   # such a field has the engine's ignore-user-permissions flag on
    "other_kind_place_link",   # a Link field to another kind of place on the type itself
    "dynamic_place_link",      # a Dynamic Link, on the type or its lines, read as able to name a place
    "line_place_link",         # a place link on a line (bench test_03: the list does not check lines)
    "place_guard_missing",     # the engine alone would do for reading, but no type opens before the place guard
    "scope_gates_pending",     # ADR-0039 item 14 gates (fence, wait, bench cases) not passed
    "place_no_record",         # the adapter writes no engine record for a branch or department yet
    "entity_not_reviewed",     # an applied entity (an `entity.add`) with no entry in the reviewed table
})
REFUSALS = frozenset({
    "config_unreadable", "role_unknown", "scope_unknown_kind", "unsupported_value_type", "scope_values_empty",
    "scope_values_unexpected", "subject_missing", "place_kind_mismatch", "protected_subject", "entity_unknown",
    "definition_conflict", "action_needs_read", "scope_conflict",
})


class ScopeRefusal(Exception):
    """The role or member is refused as a whole; `code` is internal."""

    def __init__(self, code: str) -> None:
        if code not in REFUSALS:
            raise ValueError(code)
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PlaceLink:
    field: str     # engine field; on a line `<table field>.<field>`
    kind: str      # branch, warehouse, department, or dynamic (a Dynamic Link)
    line: bool     # on a child table of the type
    checked: bool  # the engine's ignore-user-permissions flag is off


@dataclass(frozen=True)
class Entry:
    doctype: str
    links: tuple[PlaceLink, ...] = ()
    table: bool = False
    single: bool = False


@dataclass(frozen=True)
class Row:
    """One User Permission row. `location` is the Blueprint id: S3 resolves the engine record name (a warehouse carries a
    company suffix) and refuses when it cannot. `hide_descendants`: the place rule takes the nearest location of the
    scope's kind, so a child warehouse is not inside its group (bench test_04; gateway `near`)."""
    allow: str
    location: str
    applicable_for: str
    hide_descendants: bool = True


@dataclass(frozen=True)
class Verdict:
    role: str
    entity: str
    doctype: str
    scope: str
    klass: int | None = None     # None: no place limit (company, own_records)
    rows: tuple[Row, ...] = ()
    reason: str | None = None    # set only for class 3
    read_only: bool = False      # class 2: the grant is cut to read


def _h(field: str, checked: bool = True, kind: str = "warehouse") -> PlaceLink:
    return PlaceLink(field, kind, False, checked)


def _l(field: str, checked: bool = True, kind: str = "warehouse") -> PlaceLink:
    return PlaceLink(field, kind, True, checked)


_PACKED = (_l("packed_items.warehouse"), _l("packed_items.target_warehouse"))
_SALES_LINE = (_h("warehouse"), _h("target_warehouse", False))
_ADV = _l("advances.reference_name", True, "dynamic")  # the engine's ignore flag is unset on these Dynamic Links

# Reviewed table: every place link (a Link field to Branch, Warehouse or Department, and every Dynamic Link) on each mapped
# business type and on every child table under it, read from erpnext 733286eb doctype JSON on 2026-12-30 (not run).
# A test pins it to ENTITY_TO_DOCTYPE and to the place fields the contract examples name: a new mapped entity, or a new
# contract place field, without an entry fails. Fields only the engine has are not pinned offline (see the next line).
# Custom fields a site adds are not seen here: S3 compares the site's own metadata with this table and refuses a difference.
PLACE_LINKS: dict[str, Entry] = {
    "customer": Entry("Customer"),
    "supplier": Entry("Supplier"),
    "price_list": Entry("Price List"),
    "price_list_item": Entry("Item Price"),
    "item": Entry("Item", (_l("reorder_levels.warehouse_group", False), _l("reorder_levels.warehouse", False),
                           _l("item_defaults.default_warehouse", False))),
    "sales_order": Entry("Sales Order", (_h("set_warehouse"), _l("items.warehouse"),
                                         _l("items.target_warehouse", False), *_PACKED)),
    "delivery_note": Entry("Delivery Note", (_h("set_warehouse"), _h("set_target_warehouse", False), _l("items.warehouse"),
                                             _l("items.target_warehouse", False), *_PACKED)),
    "sales_invoice": Entry("Sales Invoice", (_h("set_warehouse"), _h("set_target_warehouse", False), _l("items.warehouse"),
                                             _l("items.target_warehouse", False), *_PACKED, _ADV)),
    "purchase_order": Entry("Purchase Order", (_h("set_warehouse"), _h("supplier_warehouse", False),
                                               _h("set_reserve_warehouse"), _h("set_from_warehouse", False),
                                               _l("items.warehouse"), _l("items.from_warehouse", False),
                                               _l("supplied_items.reserve_warehouse"))),
    "purchase_receipt": Entry("Purchase Receipt", (_h("set_warehouse"), _h("rejected_warehouse", False),
                                                   _h("supplier_warehouse", False), _h("set_from_warehouse", False),
                                                   _l("items.warehouse"), _l("items.rejected_warehouse"),
                                                   _l("items.from_warehouse", False))),
    "purchase_invoice": Entry("Purchase Invoice", (_h("set_warehouse"), _h("rejected_warehouse", False),
                                                   _h("supplier_warehouse", False), _h("set_from_warehouse", False),
                                                   _l("items.warehouse"), _l("items.rejected_warehouse", False),
                                                   _l("items.from_warehouse", False), _ADV,
                                                   _l("advance_tax.reference_name", True, "dynamic"))),
    "sales_order_line": Entry("Sales Order Item", _SALES_LINE, table=True),
    "delivery_note_line": Entry("Delivery Note Item", _SALES_LINE, table=True),
    "sales_invoice_line": Entry("Sales Invoice Item", _SALES_LINE, table=True),
    "purchase_order_line": Entry("Purchase Order Item", (_h("warehouse"), _h("from_warehouse", False)), table=True),
    "purchase_receipt_line": Entry("Purchase Receipt Item", (_h("warehouse"), _h("rejected_warehouse"),
                                                             _h("from_warehouse", False)), table=True),
    "purchase_invoice_line": Entry("Purchase Invoice Item", (_h("warehouse"), _h("rejected_warehouse", False),
                                                             _h("from_warehouse", False)), table=True),
}


def _list_of_dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ScopeRefusal("config_unreadable")
    return value


def _by_id(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for it in items:
        key = it.get("id")
        if not isinstance(key, str) or not key or key in out:  # a list or dict id is unhashable: type first
            raise ScopeRefusal("config_unreadable")
        out[key] = it
    return out


def _classify(entity: str, entry: Entry, kind: str) -> tuple[int, str | None]:
    """Class and reason for one entity under a branch, warehouse or department scope (ADR-0039 item 4, class 2 first)."""
    if entity == "item":
        if not ITEM_SHOWN_LIST_BUILT:
            return 3, "item_fields_not_hidden"
        return (2, None) if SCOPE_GATES_PASSED else (3, "scope_gates_pending")
    if entry.table:
        return 3, "line_type"
    if entry.single:
        return 3, "single_type"
    own = [lk for lk in entry.links if not lk.line and lk.kind == kind]
    if not own:
        return 3, "no_place_field"
    if not all(lk.checked for lk in own):
        return 3, "unchecked_place_field"
    if entity not in GUARDED_ENTITIES:
        rest = [lk for lk in entry.links if lk not in own]
        if any(not lk.line and lk.kind != "dynamic" for lk in rest):
            return 3, "other_kind_place_link"
        if any(lk.kind == "dynamic" for lk in rest):
            return 3, "dynamic_place_link"
        if rest:
            return 3, "line_place_link"
        return 3, "place_guard_missing"  # for writing the engine alone never counts, also for a read-only grant
    if not SCOPE_GATES_PASSED:
        return 3, "scope_gates_pending"
    if kind != "warehouse":
        return 3, "place_no_record"
    return 1, None


# The keys the Blueprint schema allows on a role and on a grant; any other key (a second `scopes` list) is odd input.
_ROLE_KEYS = frozenset({"id", "labels", "function", "scope", "permissions", "homeView", "canUseChatActions", "isAdmin",
                        "provenance"})
_GRANT_KEYS = frozenset({"entity", "actions", "hiddenFields", "readOnlyFields"})


def plan_role(config: Any, role_id: Any) -> tuple[Verdict, ...]:
    """Verdicts, sorted by entity, for one role of the applied configuration (sections `locations`, `entities`, `roles`).

    "No place limit" is not a right to a type: an applied id such as `company`, `employee` or `payment_entry` gets it
    here, while the adapter's `_grant_doctype` refuses it unless the adapter made that type. Whoever writes rules from a
    verdict runs `_grant_doctype` first; the member sync slice (S2) must run it for every role a member holds before it
    writes."""
    if not isinstance(config, dict) or not isinstance(role_id, str):
        raise ScopeRefusal("config_unreadable")
    locations = _by_id(_list_of_dicts(config.get("locations", [])))
    if not all(loc.get("kind") in PLACE_KINDS for loc in locations.values()):  # tuple membership: no hashing
        raise ScopeRefusal("config_unreadable")
    role = _by_id(_list_of_dicts(config.get("roles"))).get(role_id)
    if role is None:
        raise ScopeRefusal("role_unknown")
    if not set(role) <= _ROLE_KEYS:
        raise ScopeRefusal("config_unreadable")
    scope = role.get("scope")
    stype = scope.get("type") if isinstance(scope, dict) else None
    if stype == "assigned_records":
        raise ScopeRefusal("unsupported_value_type")  # D-3: no engine mechanism
    if not isinstance(stype, str) or stype not in ("company", "own_records", *PLACE_KINDS):
        raise ScopeRefusal("scope_unknown_kind")
    if not set(scope) <= {"type", "values"}:  # a stray key (`value`, `warehouses`) is odd input, never ignored
        raise ScopeRefusal("config_unreadable")
    if stype in ("company", "own_records") and "values" in scope:  # the gateway's shape, stricter: `null` refuses too
        raise ScopeRefusal("scope_values_unexpected")
    applied = _by_id(_list_of_dicts(config.get("entities", [])))
    grants: dict[str, tuple[str, list[str]]] = {}
    for p in _list_of_dicts(role.get("permissions")):
        entity, actions = p.get("entity"), p.get("actions")
        if not set(p) <= _GRANT_KEYS or not isinstance(entity, str) or not entity or not isinstance(actions, list) \
                or not all(isinstance(a, str) for a in actions):
            raise ScopeRefusal("config_unreadable")
        if not is_valid_entity_id(entity):  # the id grammar: `sales order`, `customer ` or `Customer` never alias a type
            raise ScopeRefusal("config_unreadable")
        if is_protected_entity(entity):
            raise ScopeRefusal("protected_subject")
        if entity not in PLACE_LINKS and entity not in applied:
            raise ScopeRefusal("entity_unknown")
        doctype = PLACE_LINKS[entity].doctype if entity in PLACE_LINKS else entity_to_doctype(entity)
        if entity in grants or doctype in {d for d, _ in grants.values()}:  # by engine type, as `_role_grants` does
            raise ScopeRefusal("definition_conflict")
        if "read" not in actions:
            raise ScopeRefusal("action_needs_read")  # action table: every action needs read, for every scope (#412)
        grants[entity] = (doctype, actions)
    if stype in ("company", "own_records"):
        return tuple(Verdict(role_id, e, grants[e][0], stype) for e in sorted(grants))
    values = scope.get("values")
    if not isinstance(values, list) or not values:
        raise ScopeRefusal("scope_values_empty")  # ADR-0039 item 14, DENY-61
    if not all(isinstance(v, str) for v in values) or len(set(values)) != len(values):
        raise ScopeRefusal("config_unreadable")
    for v in values:
        if v not in locations:
            raise ScopeRefusal("subject_missing")  # DENY-10
        if locations[v]["kind"] != stype:
            raise ScopeRefusal("place_kind_mismatch")
    out = []
    for entity in sorted(grants):
        doctype, actions = grants[entity]
        entry = PLACE_LINKS.get(entity)
        if entry is None:  # an applied entity nobody reviewed: withheld, the role's other grants stay (item 4, 7)
            out.append(Verdict(role_id, entity, doctype, stype, 3, (), "entity_not_reviewed"))
            continue
        klass, reason = _classify(entity, entry, stype)
        if reason is not None and reason not in REASONS:
            raise ScopeRefusal("config_unreadable")
        rows = tuple(Row(ENGINE_PLACE_TYPE[stype], v, doctype) for v in sorted(values)) if klass == 1 else ()
        out.append(Verdict(role_id, entity, doctype, stype, klass, rows, reason,
                           read_only=klass == 2 and set(actions) != {"read"}))
    return tuple(out)


def plan_member(config: Any, role_ids: Any) -> tuple[Verdict, ...]:
    """Verdicts for every role one member holds. Different scopes on a shared engine type fail open under the engine's OR
    of roles, so they refuse the member (`scope_conflict`, RM-015, DENY-34); identical scopes or disjoint types pass."""
    if not isinstance(role_ids, list) or not role_ids or not all(isinstance(r, str) for r in role_ids) \
            or len(set(role_ids)) != len(role_ids):
        raise ScopeRefusal("config_unreadable")
    roles = _by_id(_list_of_dicts(config.get("roles") if isinstance(config, dict) else None))
    verdicts = [v for r in sorted(role_ids) for v in plan_role(config, r)]
    seen: dict[str, tuple[str, frozenset[str]]] = {}
    for v in verdicts:
        scope = roles[v.role]["scope"]
        key = (v.scope, frozenset(scope.get("values") or ()) if v.scope in PLACE_KINDS else frozenset())
        if seen.setdefault(v.doctype, key) != key:
            raise ScopeRefusal("scope_conflict")
    return tuple(verdicts)


def member_rows(verdicts: tuple[Verdict, ...]) -> tuple[Row, ...]:
    """The member's rows: two roles with the same scope share them (ADR-0039 item 14)."""
    return tuple(sorted({r for v in verdicts for r in v.rows}, key=lambda r: (r.applicable_for, r.allow, r.location)))
