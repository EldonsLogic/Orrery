"""Shape checks for the stored-set fields the checker cannot recompute without the Blueprint (OPR-021, ADR-0116
finding 2): tool and transition keys, labels, description, version, `requires`, approval blocks, `field_access`,
`output_schema` and `requires_by_value`. A field must have exactly the generator's shape; anything else is refused.
Every function only reads, never raises on odd JSON values, and reports through `add(code, pointer, fact)`."""
from __future__ import annotations

import re

from .gen_util import is_transition_tool
from .made_of import UNKNOWN, UNREAD, Hidden, rows_of
from .result import SET_VERSION, canonical

_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}\Z")
_TOOL_LOCALES = {"ar", "en"}
BASE_KEYS = frozenset({"name", "version", "kind", "labels", "description", "entity", "requires", "approval",
                       "idempotency", "input_schema", "output_schema", "limits", "effects", "risk_class",
                       "agent_creatable", "source"})
ENTITY_KEYS = BASE_KEYS | {"entity_class", "field_access"}
BY_VALUE_TOOLS = frozenset({"report.run", "metric.query"})
APPROVAL_KEYS = frozenset({"required", "rule", "rules", "conditional", "approver_roles", "self_approval",
                           "agent_required"})
TRANSITION_KEYS = frozenset({"id", "from", "to", "kind", "labels", "risk_class", "agent_creatable", "allowed_roles",
                             "approval", "guards", "from_state_kind", "to_state_kind", "approval_step",
                             "declared_kind"})
REQUIRES_KEYS = frozenset({"permission", "roles", "scope", "scopes_by_role"})
FIELD_ACCESS_KEYS = frozenset({"hidden_by_role", "read_only_by_role"})
# Blueprint `$defs/scope` and `$defs/guard` (contracts/blueprint.schema.json), copied by the generator unchanged.
_SCOPE_TYPES = {"company", "branch", "warehouse", "department", "own_records", "assigned_records"}
_SCOPE_WITH_VALUES = {"branch", "warehouse", "department"}
_GUARD_FIELD = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?\Z")
_GUARD_OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "is_set", "is_not_set"}
_MONEY_OPS = {"eq", "neq", "gt", "gte", "lt", "lte"}
_MONEY_AMOUNT = re.compile(r"^-?[0-9]{1,15}(\.[0-9]{1,6})?\Z")
_CURRENCY = re.compile(r"^[A-Z]{3}\Z")


def same(a, b) -> bool:
    """Equal as JSON, types included: Python's 1 == True and 120.0 == 120 must not let a stored value pass."""
    try:
        return canonical(a) == canonical(b)
    except (ValueError, TypeError):
        return False


def _scope_ok(v) -> bool:
    if v is None:
        return True
    if not isinstance(v, dict) or not set(v) <= {"type", "values"} or v.get("type") not in _SCOPE_TYPES:
        return False
    if v["type"] in _SCOPE_WITH_VALUES:
        return "values" in v and isinstance(v["values"], list) and all(
            isinstance(x, str) and _ID.match(x) for x in v["values"])
    return "values" not in v


def _guard_ok(g) -> bool:
    if not isinstance(g, dict) or not set(g) <= {"field", "op", "value", "money"} or not {"field", "op"} <= set(g):
        return False
    if not isinstance(g["field"], str) or not _GUARD_FIELD.match(g["field"]) or g["op"] not in _GUARD_OPS:
        return False
    if "money" in g:
        m = g["money"]
        return ("value" not in g and g["op"] in _MONEY_OPS and isinstance(m, dict) and set(m) == {"amount", "currency"}
                and isinstance(m["amount"], str) and bool(_MONEY_AMOUNT.match(m["amount"]))
                and isinstance(m["currency"], str) and bool(_CURRENCY.match(m["currency"])))
    return True


def _id_list(v, allow_empty=True) -> bool:
    """A sorted list of distinct snake_case ids, as the generator writes them."""
    return (isinstance(v, list) and (allow_empty or bool(v)) and all(isinstance(x, str) and _ID.match(x) for x in v)
            and v == sorted(set(v)))


def _field_list(v) -> bool:
    """A sorted list of distinct field ids; `lines.unit_price` is a field of the rows in `lines` (set format 0.3.0)."""
    return (isinstance(v, list) and bool(v) and all(isinstance(x, str) for x in v) and v == sorted(set(v))
            and all(len(x.split(".")) <= 2 and all(_ID.match(i) for i in x.split(".")) for x in v))


def _marks(fields: dict, add, p) -> None:
    """Every field that is no table of rows says what it is made of (`made_of.py`): `*` or fields beside it, sorted."""
    for name, s in fields.items():
        if isinstance(s, dict) and rows_of(s) is None:
            made = s.get("x-made-of")
            if not (isinstance(made, list) and all(isinstance(x, str) and (x == UNKNOWN or x in fields) for x in made)
                    and made == sorted(set(made))):
                add("TAPI-SHAPE-005", f"{p}/{name}/x-made-of", "must list what the field is made of")


def check_rings(tools: list, add) -> None:
    """A field that leads back to itself, over the whole set, must carry `*` beside the names."""
    try:
        plan = Hidden(t for t in tools if isinstance(t, dict))
        for entity, name in plan.rings():
            if UNKNOWN not in plan.marked[entity, name]:
                add("TAPI-SHAPE-005", f"/tools/{entity}.get/{name}/x-made-of", "is made of itself and must say `*`")
    except (KeyError, TypeError, AttributeError, ValueError):
        add("TAPI-SHAPE-005", "/tools", "what the fields are made of cannot be read")


def _row_tables(t, props: dict, add, p) -> None:
    """Each table of rows inside the record says which entity its rows are made of (0.3.0): who may see a field depends on
    it, and on what the field itself is made of. The `rows` of a list are the records themselves."""
    decides = str(t.get("name")).endswith(".get")  # the answer of `get` is what `authorize.py` reads the marks from
    if decides and isinstance(props, dict):
        _marks(props, add, p)
        for name, s in props.items():
            rows = rows_of(s) if isinstance(s, dict) else None
            if isinstance(rows, dict):
                _marks(rows, add, f"{p}/{name}/items/properties")
    if str(t.get("name")).endswith(".list"):
        rows = props.get("rows")
        record = rows.get("items") if isinstance(rows, dict) else None
        props, p = record.get("properties") if isinstance(record, dict) else None, f"{p}/rows/items/properties"
    for name, s in (props if isinstance(props, dict) else {}).items():
        items = s.get("items") if isinstance(s, dict) else None
        made_of = s.get("x-rows-of") if isinstance(s, dict) else None
        if isinstance(items, dict) and "properties" in items and not (isinstance(made_of, str) and _ID.match(made_of)):
            add("TAPI-SHAPE-005", f"{p}/{name}/x-rows-of", "must name the entity the rows are made of")


def _keys(obj, want, add, p, what) -> bool:
    if not isinstance(obj, dict):
        add("TAPI-SHAPE-005", p, f"{what} must be an object")
        return False
    got = set(obj)
    if got != set(want):
        add("TAPI-SHAPE-004", p, f"{what} keys differ from the generator's: missing {sorted(set(want) - got)}, "
                                 f"unknown {sorted(map(str, got - set(want)))}")
        return False
    return True


def check_set_version(defs, add) -> None:
    if isinstance(defs, dict) and defs.get("toolApiVersion") != SET_VERSION:
        add("TAPI-SHAPE-003", "/toolApiVersion", f"set format must be {SET_VERSION!r}")


def expected_keys(t: dict) -> frozenset:
    name, ent = t.get("name"), t.get("entity")
    if ent is None:
        return BASE_KEYS | ({"requires_by_value"} if name in BY_VALUE_TOOLS else set())
    return ENTITY_KEYS | ({"transitions"} if is_transition_tool(name) else set())


def _labels(v, add, p, locales=None) -> None:
    if (not isinstance(v, dict) or not all(isinstance(k, str) and isinstance(x, str) and x for k, x in v.items())
            or (locales is not None and not set(v) <= locales)):
        add("TAPI-SHAPE-005", p, "labels must map a known locale to non-empty text")


def _approval(ap, add, p, extra=frozenset()) -> None:
    if not _keys(ap, APPROVAL_KEYS | extra, add, p, "approval"):
        return
    flags = ["required", "conditional", "self_approval", "agent_required"] + sorted(extra)
    rules = ap["rules"]
    if (not all(isinstance(ap[k], bool) for k in flags) or not _id_list(ap["approver_roles"])
            or not isinstance(rules, list) or not all(isinstance(r, str) and r for r in rules)
            or rules != sorted(set(rules)) or ap["rule"] != (rules[0] if rules else None)
            or ap["required"] is not bool(rules)
            or (not rules and (ap["conditional"] or ap["self_approval"] or ap["approver_roles"]))
            or ("per_transition" in extra and (ap["per_transition"] is not True or ap["agent_required"] is not True))):
        add("TAPI-SHAPE-005", p, "approval block values do not have the generator's shape or disagree with its rules")


def _requires(t, add, p) -> list:
    req = t.get("requires")
    if not _keys(req, REQUIRES_KEYS, add, p + "/requires", "requires"):
        return []
    roles = req["roles"] if _id_list(req["roles"], allow_empty=False) else []
    if not roles:
        add("TAPI-SHAPE-005", p + "/requires/roles", "roles must be a sorted list of distinct role ids")
    perm, ent = req["permission"], t.get("entity")
    if not (isinstance(perm, dict) and set(perm) == {"entity", "action"} and perm["entity"] == ent
            and isinstance(perm["action"], str)
            and (perm["action"] == t.get("name") if ent is None else bool(_ID.match(perm["action"])))):
        add("TAPI-SHAPE-005", p + "/requires/permission", "permission must name this tool's own entity and action")
    sbr = req["scopes_by_role"]
    if not isinstance(sbr, dict) or set(sbr) != set(roles) or not all(_scope_ok(v) for v in sbr.values()):
        add("TAPI-SHAPE-005", p + "/requires/scopes_by_role",
            "scopes_by_role must give exactly the tool's roles a Blueprint scope")
    return roles


def _field_access(fa, roles, add, p, any_role=False) -> None:
    """`any_role`: the hide rules of `get` also name roles that give no tool, and records that no tool reads. A `get` that
    says nothing of such records (not even `{}`) is refused: nobody knows whether there are none."""
    if not _keys(fa, FIELD_ACCESS_KEYS | ({UNREAD} if any_role else set()), add, p, "field_access"):
        return
    if any_role and not (isinstance(fa[UNREAD], dict) and all(
            isinstance(r, str) and _ID.match(r) and _id_list(v, allow_empty=False) for r, v in fa[UNREAD].items())):
        add("TAPI-SHAPE-005", f"{p}/{UNREAD}", "must map role ids to sorted lists of distinct entity ids")
    for k in sorted(FIELD_ACCESS_KEYS):
        m = fa[k]
        ours = isinstance(m, dict) and (set(m) <= set(roles) or any_role and k == "hidden_by_role"
                                        and all(isinstance(r, str) and _ID.match(r) for r in m))
        if not (ours and all(_field_list(v) for v in m.values())):
            add("TAPI-SHAPE-005", f"{p}/{k}", "must map the tool's roles to sorted lists of distinct field ids")


def _requires_by_value(t, roles, add, p) -> None:
    rbv = t.get("requires_by_value")
    props = (t.get("input_schema") or {}).get("properties") if isinstance(t.get("input_schema"), dict) else None
    arg = rbv.get("argument") if isinstance(rbv, dict) else None
    spec = props.get(arg) if isinstance(props, dict) and isinstance(arg, str) else None
    enum = spec.get("enum") if isinstance(spec, dict) else None
    m = rbv.get("roles") if isinstance(rbv, dict) else None
    if (not isinstance(rbv, dict) or set(rbv) != {"argument", "roles"} or not isinstance(enum, list)
            or not all(isinstance(e, str) for e in enum) or not isinstance(m, dict) or set(m) != set(enum)
            or not all(_id_list(v, allow_empty=False) and set(v) <= set(roles) for v in m.values())):
        add("TAPI-ROLE-003", p, "requires_by_value must map every allowed argument value to some of the tool's roles")


def _transitions(t, roles, add, p) -> None:
    trs = t.get("transitions")
    if not isinstance(trs, list) or not trs:
        add("TAPI-SHAPE-005", p + "/transitions", "transitions must be a non-empty list")
        return
    for j, tr in enumerate(trs):
        tp = f"{p}/transitions/{tr.get('id', j) if isinstance(tr, dict) else j}"
        if not _keys(tr, TRANSITION_KEYS, add, tp, "transition"):
            continue
        _labels(tr["labels"], add, tp + "/labels")
        if not isinstance(tr["guards"], list) or not all(_guard_ok(g) for g in tr["guards"]):
            add("TAPI-SHAPE-005", tp + "/guards", "guards must be a list of Blueprint guards")
        if not _id_list(tr["allowed_roles"], allow_empty=False) or not set(tr["allowed_roles"]) <= set(roles):
            add("TAPI-ROLE-003", tp + "/allowed_roles", "allowed roles must be some of the tool's roles")
        _approval(tr["approval"], add, tp + "/approval")


def check_tool_shape(t: dict, add, p: str) -> None:
    """`t` is a dict with a string name. Platform tools' approval blocks are recomputed in check.py, not here."""
    want = expected_keys(t)
    if set(t) != want:
        add("TAPI-SHAPE-004", p, f"tool keys differ from the generator's: missing {sorted(want - set(t))}, "
                                 f"unknown {sorted(map(str, set(t) - want))}")
    _labels(t.get("labels"), add, p + "/labels", _TOOL_LOCALES)
    if not isinstance(t.get("description"), str) or not t.get("description"):
        add("TAPI-SHAPE-005", p + "/description", "description must be non-empty text")
    v = t.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        add("TAPI-SHAPE-005", p + "/version", "version must be a positive integer")
    out = t.get("output_schema")
    if not isinstance(out, dict) or out.get("type") != "object" or not isinstance(out.get("properties", {}), dict):
        add("TAPI-SCHEMA-002", p + "/output_schema", "output_schema must be an object schema")
    elif t.get("entity") is not None:
        _row_tables(t, out.get("properties", {}), add, p + "/output_schema/properties")
    roles = _requires(t, add, p)
    if t.get("entity") is None:
        if "requires_by_value" in want:
            _requires_by_value(t, roles, add, p + "/requires_by_value")
        return
    _approval(t.get("approval"), add, p + "/approval",
              frozenset({"per_transition"}) if "transitions" in want else frozenset())
    _field_access(t.get("field_access"), roles, add, p + "/field_access", str(t.get("name")).endswith(".get"))
    if "transitions" in want:
        _transitions(t, roles, add, p)
