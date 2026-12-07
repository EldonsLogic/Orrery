"""Field-level permissions on tool results before they reach the model or a search result (OPR-026). Pure.

Source of truth is the generated Tool API definition (toolapi/generate.py `field_access`, from the Blueprint's
`hiddenFields` and `visibleToRoles`), not a second reading of the Blueprint. A field hidden from any of the caller's
roles is dropped (intersection, as for agent calls in agent-least-privilege 3.2). Salary, identity and bank fields
are dropped for everyone, and a whole payroll or identity document is withheld. Keys the tool's output schema does not
declare are dropped. Fail closed: an entity tool with no readable `field_access` gives nothing.
This is defence in depth: the Tool API's own field stripping (OPR-004) stays the enforcement point."""
from __future__ import annotations

from toolapi.classify import schema_sensitivity, tokens

from . import policy as P

WITHHELD = {"withheld": "personal_data"}  # what the model sees instead of an excluded or unreadable result
MAX_DEPTH = 8


def _hit(name, tok_map, phrase_map, order) -> str | None:
    toks = tokens(name)
    pairs = set(zip(toks, toks[1:]))
    return next((c for c in order if set(toks) & tok_map.get(c, frozenset()) or pairs & phrase_map.get(c, frozenset())),
                None)


def entity_class(entity_id) -> str | None:
    """`payroll_document`, `identity_document` or None, from the entity id."""
    return _hit(entity_id, P.ENTITY_TOKENS, P.ENTITY_PHRASES, P.EXCLUDED_ENTITY_CLASSES)


def field_class(name, schema=None) -> str | None:
    """`salary`, `identity_document` or a Tool API class (bank_details, access, contact_details), or None."""
    return _hit(name, P.FIELD_TOKENS, P.FIELD_PHRASES, ("salary", "identity_document")) or \
        schema_sensitivity(name, schema or {})


def _hidden(tool_def: dict, role_ids) -> frozenset | None:
    fa = tool_def.get("field_access")
    by_role = fa.get("hidden_by_role") if isinstance(fa, dict) else None
    if not isinstance(by_role, dict) or isinstance(role_ids, str):
        return None
    out = set()
    for rid in role_ids or ():
        v = by_role.get(rid, [])
        if not isinstance(v, list):
            return None
        out.update(x for x in v if isinstance(x, str))
    return frozenset(out)


def _keep(value, schema, hidden: frozenset, depth: int):
    if depth > MAX_DEPTH or not isinstance(schema, dict):
        return None
    if isinstance(value, dict):
        props = schema.get("properties")
        if not isinstance(props, dict):
            return None
        out = {}
        for k, v in value.items():
            s = props.get(k)
            if s is None or k in hidden or field_class(k, s) in P.EXCLUDED_BY_DEFAULT:
                continue
            kept = _keep(v, s, hidden, depth + 1)
            if kept is not None or v is None:
                out[k] = kept
        return out
    if isinstance(value, list):
        items = schema.get("items")
        return [x for x in (_keep(v, items, hidden, depth + 1) for v in value) if x is not None]
    if schema.get("type") in ("object", "array") or "properties" in schema or "items" in schema:
        return None  # a scalar where the schema expects a record or a list: wrong shape, left out
    return value if isinstance(value, (str, int, float, bool)) else None


def _keys_only(value, depth: int):
    """For tools with no entity (`report.run`, `approval.list_mine`, `metric.query`): free-form rows, so every key
    whose name is a salary, identity or bank field is dropped at any depth, and so is that name in a `columns` list."""
    if depth > MAX_DEPTH:
        raise ValueError("too deep")
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str) or field_class(k) in P.EXCLUDED_BY_DEFAULT:
                continue
            if k == "columns" and isinstance(v, list):
                v = [c for c in v if not (isinstance(c, str) and field_class(c) in P.EXCLUDED_BY_DEFAULT)
                     and not (isinstance(c, dict) and field_class(c.get("id") or c.get("name") or "")
                              in P.EXCLUDED_BY_DEFAULT)]
            out[k] = _keys_only(v, depth + 1)
        return out
    if isinstance(value, list):
        return [_keys_only(v, depth + 1) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("not JSON")


def filter_result(tool_def, role_ids, result):
    """The part of a tool result this caller's AI context or search may hold. Tools with no entity get the key-only
    filter; their text is still masked before a model call. Anything malformed is withheld."""
    if not isinstance(tool_def, dict):
        return dict(WITHHELD)
    entity = tool_def.get("entity")
    if entity is None:
        try:
            return _keys_only(result, 0)
        except (ValueError, RecursionError):
            return dict(WITHHELD)
    hidden = _hidden(tool_def, role_ids)
    if not isinstance(entity, str) or entity_class(entity) is not None or hidden is None:
        return dict(WITHHELD)
    kept = _keep(result, tool_def.get("output_schema"), hidden, 0)
    return dict(WITHHELD) if kept is None else kept
