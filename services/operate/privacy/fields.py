"""Field-level permissions on tool results before they reach the model or a search result (OPR-026). Pure.

Source of truth is the generated Tool API definition (toolapi/generate.py `field_access`, from the Blueprint's
`hiddenFields` and `visibleToRoles`), not a second reading of the Blueprint. A field hidden from any of the caller's
roles is dropped (the union of the roles' hidden fields: the strictest reading), and so is what code makes out of it
(`toolapi/made_of.py`). Salary, identity and bank fields
are dropped for everyone (words that are ordinary outside HR, such as `deduction` or `visa`, only on HR
entities), and a whole payroll or identity document is withheld. Keys the tool's output schema does not declare are
dropped. Fail closed: an entity tool with no readable `field_access`, missing or malformed roles, no caller role in
the tool's `requires.roles`, or a definition with no `entity` key gives nothing.
This is defence in depth: the Tool API's own field stripping (OPR-004) stays the enforcement point."""
from __future__ import annotations

from toolapi.classify import schema_sensitivity, tokens
from toolapi.made_of import rows_of, with_made

from . import policy as P
from .mask import mask

WITHHELD = {"withheld": "personal_data"}  # what the model sees instead of an excluded or unreadable result
MAX_DEPTH = 8
COLUMN_NAME_KEYS = ("id", "name", "fieldname", "label")  # where a column object in `columns` carries its name


def _has_run(toks, phrases) -> bool:
    return any(tuple(toks[i:i + len(p)]) == p for p in phrases for i in range(len(toks) - len(p) + 1))


def _hit(name, tok_map, phrase_map, order) -> str | None:
    toks = tokens(name)
    return next((c for c in order if set(toks) & tok_map.get(c, frozenset())
                 or _has_run(toks, phrase_map.get(c, frozenset()))), None)


def is_hr_entity(entity_id) -> bool:
    """True for an HR entity (employee, staff, applicant, dependent ...) and for None (unknown: fail closed)."""
    return entity_id is None or bool(set(tokens(entity_id)) & P.HR_ENTITY_TOKENS)


def entity_class(entity_id) -> str | None:
    """`payroll_document`, `identity_document` or None, from the entity id."""
    return _hit(entity_id, P.ENTITY_TOKENS, P.ENTITY_PHRASES, P.EXCLUDED_ENTITY_CLASSES)


def field_class(name, schema=None, entity=None) -> str | None:
    """`salary`, `identity_document` or a Tool API class (bank_details, access, contact_details), or None.
    `entity` is the tool's entity id; None (no entity, or not given) applies the HR-only words too (fail closed)."""
    order = ("salary", "identity_document", "access")
    return _hit(name, P.FIELD_TOKENS, P.FIELD_PHRASES, order) or \
        (_hit(name, P.HR_ONLY_FIELD_TOKENS, P.HR_ONLY_FIELD_PHRASES, order) if is_hr_entity(entity) else None) or \
        schema_sensitivity(name, schema or {})


def _ruled(tool_def: dict, role_ids) -> set | None:
    """What a rule of one of these roles hides in this tool; None when the rules cannot be read."""
    fa, out = tool_def.get("field_access"), set()
    by_role = fa.get("hidden_by_role") if isinstance(fa, dict) else None
    if not isinstance(by_role, dict):
        return None
    for rid in role_ids:
        v = by_role.get(rid, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            return None
        out.update(v)
    return out


def _hidden(tool_def: dict, role_ids, tools=None) -> frozenset | None:
    """The fields to keep from a caller with these roles: by a rule, or made of something hidden. `tools` are all
    definitions of the plan; with them the rules on other records count too, as in a tool call (ADR-0153 item 14)."""
    req = tool_def.get("requires").get("roles") if isinstance(tool_def.get("requires"), dict) else None
    if not isinstance(role_ids, (list, tuple)) or not role_ids \
            or not all(isinstance(r, str) and r for r in role_ids) or not isinstance(req, list) \
            or not all(isinstance(r, str) for r in req) or not set(role_ids) & set(req):
        return None  # no roles, a malformed one, or none the tool grants (`requires.roles`): nothing is shown
    out, entity, telling = _ruled(tool_def, role_ids), tool_def.get("entity"), set()
    if out is None:
        return None
    anything = bool(out)
    try:
        for t in tools or ():
            if not isinstance(t.get("entity"), str) or t.get("name") != f"{t['entity']}.get":
                continue
            rules = _ruled(t, role_ids)  # `get` holds every rule there is on a record
            if rules is None:
                return None
            unread = not set(role_ids) & set(t["requires"]["roles"])
            if rules or unread and any(t["field_access"]["hidden_by_role"].values()):
                telling.add(t["entity"])
            anything = anything or bool(rules)
            out |= rules if t["entity"] == entity else set()
        if not anything and not telling:
            return frozenset()
        shown = tool_def["output_schema"]
        listed = shown["properties"].get("rows") if "id" not in shown["properties"] else None
        record = listed["items"] if listed and rows_of(listed) is not None else shown
        return frozenset(with_made(record, out, entity, anything=anything,
                                   hides=lambda other: tools is None or other in telling))
    except (KeyError, TypeError, AttributeError):
        return None


def _keep(value, schema, hidden: frozenset, depth: int, entity=None, inside: str = ""):
    """`hidden` holds field ids, dropped at any depth, and `lines.unit_price`: a field of the rows directly in `lines`."""
    if depth > MAX_DEPTH or not isinstance(schema, dict):
        return None
    if isinstance(value, dict):
        props = schema.get("properties")
        if not isinstance(props, dict):
            return None
        out = {}
        for k, v in value.items():
            s = props.get(k)
            if s is None or k in hidden or f"{inside}.{k}" in hidden or field_class(k, s, entity) in P.EXCLUDED_BY_DEFAULT:
                continue
            kept = _keep(v, s, hidden, depth + 1, entity, k)
            if kept is not None or v is None:
                out[k] = kept
        return out
    if isinstance(value, list):
        items = schema.get("items")
        return [x for x in (_keep(v, items, hidden, depth + 1, entity, inside) for v in value) if x is not None]
    if schema.get("type") in ("object", "array") or "properties" in schema or "items" in schema:
        return None  # a scalar where the schema expects a record or a list: wrong shape, left out
    return value if isinstance(value, (str, int, float, bool)) else None


def _keys_only(value, depth: int):
    """For the reviewed tools with no entity (`report.run`, `approval.list_mine`, `metric.query`): free-form rows, so
    every key whose name is a salary, identity, bank or access field (HR-only words included) is dropped at any depth,
    and so is that name in a `columns` list. A `rows` list must hold objects only: in array rows a value keeps its
    position after its column name is removed, so such a result is withheld whole, and so is any list of lists at any
    key or depth. A flat list is positional too: once any `columns` entry is dropped, a result that also holds a list
    with a non-object item (outside `columns`) is withheld whole. Rows must be keyed by the column's name: each dropped
    `columns` entry (a string, or the object's `id`, `name` or `fieldname`, else its `label`) needs that name dropped
    as a key somewhere outside the header's own name scalars (a key nested inside a kept column object counts as
    proof), else the whole result is withheld (index keys, a renamed key, a list under another `columns` key or a
    delimited string would keep the value); a result with no data outside its header (strings and column-object
    names in the `columns` list that dropped an entry) passes. The matching key may be dropped anywhere in the
    result, and the dropped-key set is global across sheets and lists, so this is not proof that the rows are keyed
    by that name. A key that is itself an
    identifier (`mask(k) != k`) is dropped: keys are not masked later."""
    seen = {"dropped_column": False, "flat_list": False, "data": False, "dropped_cols": [], "dropped_keys": set()}
    out = _walk_keys(value, depth, seen, False, False)
    if seen["dropped_column"] and seen["flat_list"]:
        raise ValueError("positional list beside a dropped column")
    if seen["data"] and any(not names & seen["dropped_keys"] for names in seen["dropped_cols"]):
        raise ValueError("a dropped column whose rows are not keyed by its name")
    return out


def _column_names(c) -> set:
    if isinstance(c, str):
        return {c}
    names = {c[n] for n in ("id", "name", "fieldname") if isinstance(c.get(n), str)}
    return names or ({c["label"]} if isinstance(c.get("label"), str) else set())


def _walk_keys(value, depth: int, seen: dict, in_columns: bool, header: bool):
    """`header`: inside a `columns` list that dropped an entry; its names are not data and its keys are no proof."""
    if depth > MAX_DEPTH:
        raise ValueError("too deep")
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str) or field_class(k) in P.EXCLUDED_BY_DEFAULT or mask(k) != k:
                if isinstance(k, str) and not header:
                    seen["dropped_keys"].add(k)
                continue
            if k == "rows" and isinstance(v, list) and not all(isinstance(r, dict) for r in v):
                raise ValueError("rows that are not objects")
            if k == "columns" and isinstance(v, list):
                kept = [c for c in v if not (isinstance(c, str) and field_class(c) in P.EXCLUDED_BY_DEFAULT)
                        and not (isinstance(c, dict) and any(field_class(c.get(n)) in P.EXCLUDED_BY_DEFAULT
                                                             for n in COLUMN_NAME_KEYS
                                                             if isinstance(c.get(n), str)))]
                dropped = [c for c in v if not any(c is x for x in kept)]
                seen["dropped_column"] = seen["dropped_column"] or bool(dropped)
                seen["dropped_cols"].extend(_column_names(c) for c in dropped)
                out[k] = _walk_keys(kept, depth + 1, seen, True, bool(dropped))
                continue
            # only a column object's name scalars are header; any other value under it is data
            out[k] = _walk_keys(v, depth + 1, seen, False, header and k in COLUMN_NAME_KEYS
                                and not isinstance(v, (dict, list)))
        return out
    if isinstance(value, list):
        if any(isinstance(v, list) for v in value):
            raise ValueError("array rows")
        if not in_columns and any(not isinstance(v, dict) for v in value):
            seen["flat_list"] = True
        return [_walk_keys(v, depth + 1, seen, False, header and isinstance(v, (str, dict))) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        seen["data"] = seen["data"] or (value is not None and not header)
        return value
    raise ValueError("not JSON")


def filter_result(tool_def, role_ids, result, tools=None):
    """The part of a tool result this caller's AI context or search may hold. The reviewed tools with no entity
    (policy.ENTITYLESS_TOOLS, `entity` present and None) get the key-only filter; their text is still masked before a
    model call. Anything else without an entity, and anything malformed, is withheld. `tools`: all definitions of the plan,
    from a caller that holds them (`_hidden`)."""
    if not isinstance(tool_def, dict) or "entity" not in tool_def:
        return dict(WITHHELD)
    entity = tool_def["entity"]
    if entity is None:
        if tool_def.get("name") not in P.ENTITYLESS_TOOLS or \
                _hidden({**tool_def, "field_access": {"hidden_by_role": {}}}, role_ids) is None:
            return dict(WITHHELD)
        try:
            return _keys_only(result, 0)
        except (ValueError, RecursionError):
            return dict(WITHHELD)
    hidden = _hidden(tool_def, role_ids, tools)
    if not isinstance(entity, str) or entity_class(entity) is not None or hidden is None:
        return dict(WITHHELD)
    kept = _keep(result, tool_def.get("output_schema"), hidden, 0, entity)
    return dict(WITHHELD) if kept is None else kept
