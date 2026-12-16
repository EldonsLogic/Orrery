"""Shape checks for the stored-set fields the checker cannot recompute without the Blueprint (OPR-021, ADR-0116
finding 2): tool and transition keys, labels, description, version, `requires`, approval blocks, `field_access`,
`output_schema` and `requires_by_value`. A field must have exactly the generator's shape; anything else is refused.
Every function only reads, never raises on odd JSON values, and reports through `add(code, pointer, fact)`."""
from __future__ import annotations

import re

from .result import SET_VERSION

_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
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


def _id_list(v, allow_empty=True) -> bool:
    """A sorted list of distinct snake_case ids, as the generator writes them."""
    return (isinstance(v, list) and (allow_empty or bool(v)) and all(isinstance(x, str) and _ID.match(x) for x in v)
            and v == sorted(set(v)))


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
    return ENTITY_KEYS | ({"transitions"} if str(name).endswith(".transition") else set())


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
            or rules != sorted(set(rules)) or ap["rule"] != (rules[0] if rules else None)):
        add("TAPI-SHAPE-005", p, "approval block values do not have the generator's shape")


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
    if not isinstance(sbr, dict) or set(sbr) != set(roles):
        add("TAPI-SHAPE-005", p + "/requires/scopes_by_role", "scopes_by_role must have exactly the tool's roles")
    return roles


def _field_access(fa, roles, add, p) -> None:
    if not _keys(fa, FIELD_ACCESS_KEYS, add, p, "field_access"):
        return
    for k in sorted(FIELD_ACCESS_KEYS):
        m = fa[k]
        if not (isinstance(m, dict) and set(m) <= set(roles)
                and all(_id_list(v, allow_empty=False) for v in m.values())):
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
        if not isinstance(tr["guards"], list):
            add("TAPI-SHAPE-005", tp + "/guards", "guards must be a list")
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
    roles = _requires(t, add, p)
    if t.get("entity") is None:
        if "requires_by_value" in want:
            _requires_by_value(t, roles, add, p + "/requires_by_value")
        return
    _approval(t.get("approval"), add, p + "/approval",
              frozenset({"per_transition"}) if "transitions" in want else frozenset())
    _field_access(t.get("field_access"), roles, add, p + "/field_access")
    if "transitions" in want:
        _transitions(t, roles, add, p)
