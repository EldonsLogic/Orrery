"""Search across CRM, inbox and records for one verified caller (OPR-025). No database here: the store is the
injected `SearchBackend` port (normalised columns plus the database's own full-text or prefix index; `memory.py` is
the reference). The service decides what may be searched and checks what comes back.

What a caller may search, per source:
- an entity: only when the caller holds a role in its generated `<entity>.list` tool (search is a filtered list),
  the entity is not a payroll or identity document (OPR-026 `entity_class`), and every scope of the caller's roles
  on that tool has a shape we know and all of them are the same scope (the caller's roles on a tool must share one
  scope; differing scopes leave the entity out, RM-015, since their union would fail open); the searched fields are the list tool's filter fields that are strings, not
  hidden from any of the caller's roles (the generated `field_access`, as OPR-026 reads it) and not salary, identity,
  bank or access (credential) fields. Rows come back only inside the caller's one scope (`scopes_by_role`), which
  the backend applies. A list tool the caller holds a role in whose hidden-field metadata is unreadable refuses the whole
  search (`definition_invalid`), never a search without it.
- the inbox: the caller's own pending approvals (`approval.list_mine`, a read tool with `entity` None), keyed on the
  verified user id; only the approval's `summary` is searched, only id, summary and status are returned, and an
  approval that is no longer pending is dropped. A summary is free text and may hold any figure of the record, so the
  inbox is left out for whom the tool calls hold back the platform's lists: a caller with a narrower scope than the
  company, or from whom the plan hides anything (ADR-0153 item 7).
Every entity row returned is passed through OPR-026 `filter_result`; an inbox row is not, and keeps instead only the
fixed allow-list of id, summary and status, each a string. Then salary, identity, bank and access fields are dropped
here again from every row (top-level keys, read for the row's entity) and bidi and zero-width controls removed from
every string shown, nested ones included; each row is matched again on the
permitted fields only, so a backend that matched a hidden column gives nothing away. Results carry no totals; a backend
that answers more than the limit fails the search; the limit is applied again after the check; ranking reads
permitted fields only. Tenant, user and roles come from the verified principal only; the service is built for one
tenant and refuses a principal of any other (`caller_invalid`). Any backend failure, a row for
another tenant or an approval for another user fails the whole search closed. An entity
row's scope is the backend's job (the service cannot see where a row sits); the conformance suite tests it. The audit event holds no query text."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from functools import cached_property
from itertools import islice

from privacy import policy as PP
from privacy.fields import WITHHELD, _hidden, entity_class, field_class, filter_result
from toolapi.made_of import Hidden

from . import normalise as N

INBOX = "inbox"
INBOX_TOOL = "approval.list_mine"
INBOX_FIELDS = ("summary",)
INBOX_RETURN = ("id", "summary", "status")
MAX_LIMIT = 50
SCOPE_TYPES = ("company", "branch", "warehouse", "department", "own_records", "assigned_records")
_LOCATION_SCOPES = ("branch", "warehouse", "department")


class SearchError(Exception):
    """The search was refused or failed closed. `reason` is closed: `query_invalid`, `caller_invalid`,
    `definition_invalid`, `backend_failed`."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Scope:
    type: str
    values: tuple = ()


@dataclass(frozen=True)
class Query:
    """What the backend gets. `fields` are the only columns it may match; `scopes` (any of them) bound the rows."""
    tenant_id: str
    user_id: str
    source: str                   # an entity id, or INBOX
    fields: tuple
    scopes: tuple                 # of Scope; empty for the inbox (keyed on user_id)
    terms: tuple                  # normalised, from normalise.terms: one tuple of alternatives per term
    limit: int


@dataclass(frozen=True)
class Found:
    tenant_id: str
    row: dict
    recipient: str = ""           # for the inbox: the user the approval waits for (checked again here)


@dataclass(frozen=True)
class Hit:
    source: str
    id: str
    fields: dict                  # the permitted fields of the record, after the OPR-026 filter
    matched: tuple                # permitted field ids that matched a term
    rank: int


@dataclass(frozen=True)
class _Plan:
    source: str
    tool: dict
    fields: tuple
    scopes: tuple = field(default=())


def _scope(raw) -> Scope | None:
    if not isinstance(raw, dict) or raw.get("type") not in SCOPE_TYPES or set(raw) - {"type", "values"}:
        return None
    vals = raw.get("values")
    if raw["type"] in _LOCATION_SCOPES:
        if not isinstance(vals, list) or not vals or not all(isinstance(v, str) and v for v in vals):
            return None
        return Scope(raw["type"], tuple(sorted(set(vals))))
    return None if vals is not None else Scope(raw["type"])


def _caller_roles(tool: dict, role_ids: tuple) -> tuple:
    req = (tool.get("requires") or {}).get("roles") if isinstance(tool.get("requires"), dict) else None
    return tuple(r for r in role_ids if isinstance(req, list) and r in req)


def _record_props(tool: dict) -> dict | None:
    out = tool.get("output_schema")
    try:
        props = out["properties"]["rows"]["items"]["properties"]
    except (TypeError, KeyError):
        return None
    return props if isinstance(props, dict) else None


def _filter_fields(tool: dict) -> tuple:
    try:
        enum = tool["input_schema"]["properties"]["filter"]["items"]["properties"]["field"]["enum"]
    except (TypeError, KeyError):
        return ()
    return tuple(f for f in enum if isinstance(f, str)) if isinstance(enum, list) else ()


def _is_string(schema) -> bool:
    t = schema.get("type") if isinstance(schema, dict) else None
    return t == "string" or (isinstance(t, list) and "string" in t and not {"object", "array"} & set(t))


class SearchService:
    def __init__(self, tenant_id, tool_defs, backend, audit=None, sources=None):
        """`tenant_id`: the one tenant this service serves (ValueError if not a non-empty string); a principal of any
        other tenant is refused. `tool_defs`: that tenant's generated Tool API definitions for one applied Blueprint
        revision, copied and frozen here (two with the same name: `definition_invalid`). Built for one tenant and one
        applied Blueprint revision: the caller rebuilds it on every apply and never shares it across tenants.
        `sources`: optional mapping of a group name (for example `crm`, `records`) to entity ids, for the caller's
        `sources` filter; `inbox` is always its own."""
        if not isinstance(tenant_id, str) or not tenant_id:
            raise ValueError("tenant_id must be a non-empty string")
        named = [d for d in (tool_defs or ()) if isinstance(d, dict) and isinstance(d.get("name"), str)]
        self.tenant_id = tenant_id
        self.defs = {d["name"]: copy.deepcopy(d) for d in named}
        if len(self.defs) != len(named):
            raise SearchError("definition_invalid")  # two definitions with one name: which one rules is a guess
        self.backend, self.audit = backend, audit
        self.groups = {k: tuple(v) for k, v in (sources or {}).items() if isinstance(k, str) and k != INBOX}

    @cached_property
    def _graph(self) -> Hidden:
        """What each role may not see, over all definitions at once; they are frozen, so it is built once."""
        try:
            return Hidden(self.defs.values())
        except (KeyError, TypeError, AttributeError, ValueError):
            raise SearchError("definition_invalid") from None

    def _entity_plan(self, eid: str, role_ids: tuple) -> _Plan | None:
        tool = self.defs.get(f"{eid}.list")
        if eid == INBOX or not isinstance(tool, dict) or tool.get("entity") != eid or tool.get("kind") != "read" \
                or entity_class(eid) is not None:
            return None
        roles = _caller_roles(tool, role_ids)
        if not roles:
            return None
        hidden = _hidden(tool, role_ids, self._graph)
        if hidden is None:
            raise SearchError("definition_invalid")  # malformed hidden-field metadata: refuse, never search without it
        props = _record_props(tool)
        if props is None:
            return None
        by_role = (tool.get("requires") or {}).get("scopes_by_role")
        if not isinstance(by_role, dict):
            return None
        scopes = {_scope(by_role.get(r)) for r in roles}
        if None in scopes or len(scopes) != 1:
            return None  # a scope we cannot read, or differing scopes (RM-015: a union fails open): left out
        fields = tuple(sorted(f for f in _filter_fields(tool) if f in props and _is_string(props[f])
                              and f not in hidden and field_class(f, props[f]) not in PP.EXCLUDED_BY_DEFAULT))
        if not fields:
            return None
        return _Plan(eid, tool, fields, tuple(scopes))

    def _inbox_plan(self, role_ids: tuple) -> _Plan | None:
        tool = self.defs.get(INBOX_TOOL)
        if not isinstance(tool, dict) or tool.get("kind") != "read" or "entity" not in tool \
                or tool["entity"] is not None or not _caller_roles(tool, role_ids):
            return None
        by_role = tool["requires"].get("scopes_by_role")
        if not isinstance(by_role, dict) or {_scope(by_role.get(r)) for r in _caller_roles(tool, role_ids)} != {Scope("company")}:
            return None
        try:
            hides = any(self._graph.of(role_ids).values())
        except (KeyError, TypeError, AttributeError, ValueError):
            raise SearchError("definition_invalid") from None
        return None if hides else _Plan(INBOX, tool, INBOX_FIELDS)

    def _plans(self, role_ids: tuple, sources) -> list:
        entities = sorted({d["entity"] for d in self.defs.values()
                           if isinstance(d.get("entity"), str) and d["name"] == f"{d['entity']}.list"})
        want_inbox = True
        if sources is not None:
            if not isinstance(sources, (list, tuple, set, frozenset)) or not all(isinstance(s, str) for s in sources):
                raise SearchError("query_invalid")
            names = set(sources)
            want_inbox = INBOX in names
            allowed = {e for g in names & set(self.groups) for e in self.groups[g]}
            entities = [e for e in entities if e in allowed]
        plans = [p for p in (self._entity_plan(e, role_ids) for e in entities) if p]
        inbox = self._inbox_plan(role_ids) if want_inbox else None
        return plans + ([inbox] if inbox else [])

    def _check(self, plan: _Plan, tenant_id: str, user_id: str, role_ids: tuple, terms: tuple, found) -> list:
        inbox = plan.tool.get("name") == INBOX_TOOL
        rows = []
        for f in found:
            if not isinstance(f, Found) or f.tenant_id != tenant_id or not isinstance(f.row, dict) \
                    or (inbox and f.recipient != user_id):
                raise SearchError("backend_failed")  # another tenant's or user's row, or a malformed answer
            rows.append(f.row)
        if inbox:
            kept = [{k: r.get(k) for k in INBOX_RETURN if isinstance(r.get(k), str)} for r in rows
                    if r.get("status") == "pending"]  # decided approvals and nested payloads dropped
        else:
            out = filter_result(plan.tool, role_ids, {"rows": rows}, self._graph)
            kept = [] if out == WITHHELD or not isinstance(out, dict) else out.get("rows") or []
        hits = []
        for r in kept:
            if not isinstance(r, dict):
                continue
            entity = None if inbox else plan.source  # the entity's own HR-only reading, as filter_result applies it
            r = {k: N.clean(v) for k, v in r.items()
                 if field_class(k, None, entity) not in PP.EXCLUDED_BY_DEFAULT}  # again, whatever the filter kept
            if not isinstance(r.get("id"), str) or not r["id"]:
                continue
            keys = {f: N.key(r[f]) for f in plan.fields if isinstance(r.get(f), str)}
            if not N.matches(terms, " ".join(keys.values())):
                continue  # matched only on something the caller may not see, or a backend error: dropped
            matched = tuple(f for f, k in keys.items() if N.term_matches_any(terms, k))
            exact = sum(1 for t in terms if any(set(t) & N.words(k) for k in keys.values()))
            hits.append(Hit(plan.source, r["id"], r, matched, exact))
        return hits

    def search(self, principal, query, sources=None, limit: int = 20) -> list:
        """Hits for this caller, best first: rank (whole-word term matches) desc, then source order, then id.
        A refused or failed search raises SearchError and is audited as `search.refused` (reason, no query text)."""
        try:
            return self._search(principal, query, sources, limit)
        except SearchError as e:
            if self.audit is not None:
                tid = getattr(principal, "tenant_id", None)
                uid = getattr(principal, "subject", None) or getattr(principal, "user_id", None)
                self.audit({"type": "search.refused", "tenant_id": tid if isinstance(tid, str) else None,
                            "user_id": uid if isinstance(uid, str) else None, "reason": e.reason})
            raise

    def _search(self, principal, query, sources, limit) -> list:
        tenant_id = getattr(principal, "tenant_id", None)
        user_id = getattr(principal, "subject", None) or getattr(principal, "user_id", None)
        role_ids = getattr(principal, "role_ids", None)
        if not (isinstance(tenant_id, str) and tenant_id and isinstance(user_id, str) and user_id
                and isinstance(role_ids, tuple) and role_ids and all(isinstance(r, str) and r for r in role_ids)):
            raise SearchError("caller_invalid")
        if tenant_id != self.tenant_id:
            raise SearchError("caller_invalid")  # a service holds one tenant's rules; never applied to another's
        terms = N.terms(query)
        if not terms or not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
            raise SearchError("query_invalid")
        plans = self._plans(role_ids, sources)
        hits = []
        for i, plan in enumerate(plans):
            q = Query(tenant_id, user_id, plan.source, plan.fields, plan.scopes, terms, limit)
            try:
                found = list(islice(self.backend.find(q), limit + 1))
            except SearchError:
                raise
            except Exception:  # noqa: BLE001 - any backend fault fails the search closed
                raise SearchError("backend_failed") from None
            if len(found) > limit:
                raise SearchError("backend_failed")  # more than asked: the backend broke the contract
            hits += [(h, i) for h in self._check(plan, tenant_id, user_id, role_ids, terms, found)]
        hits.sort(key=lambda x: (-x[0].rank, x[1], x[0].id))
        out = [h for h, _ in hits[:limit]]
        if self.audit is not None:
            self.audit({"type": "search.run", "tenant_id": tenant_id, "user_id": user_id,
                        "sources": [p.source for p in plans], "terms": len(terms), "query_chars": len(query),
                        "hits": len(out)})
        return out
