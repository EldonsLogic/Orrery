"""ChangeEngineAdapter implementing contracts/engine-adapter.md v0.1.2 (BPL-012).

Bridges Blueprint compiled artifacts to change_engine guarded-apply primitives
(ddl_plan_gate, safety_guardrails, schema_reconciler) and an AdapterStore holding the durable
per-tenant state (MariaDB on the tenant database in production, ADR-0041; SQLite for dev and
tests only), step journaling, and additive-only non-destructive schema state.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import pickle
import re
import secrets
import time
import uuid
from typing import Any, Callable

from change_engine.adapter.contracts_support import (
    artifact_hashes,
    canon,
    sha,
    validate_context,
    validate_operation_request,
)
from change_engine.adapter.mapping import (
    PROTECTED_ENTITY_IDS,
    SEMANTIC_PROPS,
    SUPPORTED_BLUEPRINT_TYPES,
    _sanitize_custom_fieldname,
    bounded_site_lock_key,
    entity_to_doctype,
    grant_plan_reason,
    has_prohibited_expression,
    inspect_field_ddl,
    is_protected_entity,
    is_valid_entity_id,
    plan_statements_for_step,
)
from change_engine.adapter.role_scopes import PLACE_KINDS, ScopeRefusal, plan_member, plan_role
from change_engine.adapter.storage import SQLiteAdapterStore, SiteRecord, TenantMismatch
from change_engine.adapter.store_api import AdapterStore, StoreRefused, assert_store_allowed, is_production
from change_engine.guarded_apply.action_policy_enforcer import ActionPolicyEnforcer, ActionRequest, AuthorizedAction
from change_engine.guarded_apply.safety_guardrails import is_locked_doctype

_LOGGER = logging.getLogger(__name__)

ADAPTER_ID = "change_engine"
# Q-53 / ADR-0086 (Proposed): "frappe" is the legacy target id. It is still accepted so old
# artifacts and stored state keep working; remove it when ADR-0086 is Accepted.
LEGACY_ADAPTER_IDS = frozenset({"frappe"})
ACCEPTED_ADAPTER_IDS = frozenset({ADAPTER_ID}) | LEGACY_ADAPTER_IDS
ADAPTER_VERSION = "0.1.0"
# 0.3 (ADR-0106, ERP-046): component eligibility (4.4) and the 9.4 reorder key check. 0.2 stays unlisted (BPL-050).
CONTRACT_VERSIONS = ["0.1.2", "0.3.0"]
ARTIFACT_SCHEMA_VERSIONS = ["0.1.0", "0.3.0"]
# BPL-050 fix round 2: the phase of each step kind in the artifact schemas this adapter takes (0.1.0 to 0.3.0:
# compiled-artifact `$defs.phasesV1`, contract 9.4 item 2), kept here so the order check needs no schema at run time
STEP_PHASES_V1: dict[str, int] = {
    "settings.set": 1, "component.enable": 2, "component.configure": 2, "location.upsert": 3, "entity.add": 4,
    "field.add": 5, "relation.add": 5, "option.add": 5, "binding.add": 5,
    "entity.set_property": 6, "field.set_property": 6, "relation.set_property": 6, "binding.set_property": 6,
    "field.reorder": 6, "option.reorder": 6, "role.upsert": 7, "workflow.upsert": 8, "approval.upsert": 9,
    "report.upsert": 10, "report.disable": 11, "approval.disable": 12, "workflow.disable": 13, "role.disable": 14,
    "binding.disable": 15, "option.quarantine": 15, "relation.quarantine": 15, "field.quarantine": 15,
    "entity.quarantine": 16, "location.disable": 17, "component.disable": 18,
}
PRE_BINDING_SCHEMAS = ("0.1.0", "0.2.0")
# The input key holding the artifact each operation runs (rollback runs the inverse of `forwardArtifact`). Every check
# reads the artifact through this map, never `artifact or forwardArtifact` (RULES 42 H1 on ERP-046).
ARTIFACT_INPUT_KEY = {"plan": "artifact", "preview": "artifact", "apply": "artifact", "rollback": "forwardArtifact"}
# Contract 4.4: the certification levels a site class allows (the registry's environment table, ADR-0034); draft is
# allowed for no class and a class not listed here allows nothing.
ELIGIBLE_LEVELS = {"sandbox": ("tested", "reviewed", "certified", "regulated"), "production": ("certified", "regulated")}
# Contract 4.4 (ERP-046): on a production site every component a step adds, enables, configures or binds stands in its
# part's list. The kinds whose params can name one (Blueprint `componentId`: a component entry, an entity's bindings,
# compliance.eInvoicing.componentId, a module's component and its invoicing component); removals put none to work;
# every other kind names none. A test walks both schemas against these three sets.
COMPONENT_NAMING_KINDS = frozenset({"component.enable", "component.configure", "binding.add", "binding.set_property",
                                    "entity.add", "entity.set_property", "settings.set", "module.enable",
                                    "module.configure"})
COMPONENT_REMOVAL_KINDS = frozenset({"component.disable", "binding.disable", "entity.quarantine", "module.disable"})
COMPONENT_FREE_KINDS = frozenset({
    "location.upsert", "location.disable", "field.add", "field.set_property", "field.reorder", "field.quarantine",
    "option.add", "option.reorder", "option.quarantine", "relation.add", "relation.set_property", "relation.quarantine",
    "role.upsert", "role.disable", "workflow.upsert", "workflow.disable", "approval.upsert", "approval.disable",
    "report.upsert", "report.disable"})
_E_INVOICING_COMPONENT = ("compliance", "eInvoicing", "componentId")
# Contract 4.4 (BPL-050): the Blueprint entities whose engine document type posts to the ledger or to stock
# (`ledgerEffect` other than `none` in the engine mapping contract; a test pins this set to every
# contracts/examples/engine-mapping-*.json). A bound document type names its component (`_unbound_posting_steps`).
POSTING_ENTITY_IDS = frozenset({"delivery_note", "purchase_invoice", "purchase_receipt", "sales_invoice",
                                "subcontracting_receipt"})
# Engine document types that post and that no mapping example names yet; an id is judged by the type it resolves to.
POSTING_ENGINE_TYPES = frozenset({"journal entry", "payment entry", "pos invoice", "stock entry", "stock reconciliation",
                                  "landed cost voucher", "asset", "expense claim"})


def _posting_type(entity_id: str) -> bool:
    """True when `entity_id` resolves (`entity_to_doctype`, compared case-folded with spaces collapsed) to the engine type
    of a `POSTING_ENTITY_IDS` entity or to one of `POSTING_ENGINE_TYPES`, so `sales__invoice` counts as `sales_invoice`."""
    def norm(name: str) -> str:
        return " ".join(str(name).split()).casefold()
    return norm(entity_to_doctype(entity_id)) in {norm(entity_to_doctype(e)) for e in POSTING_ENTITY_IDS} | POSTING_ENGINE_TYPES


_NOTHING = object()  # a step that puts no new value in the record
_KEY, _ANY = "\0key", "\0any"  # a list element keyed by the component it names, or by its own id
# Where the site's record holds a component id (Blueprint `componentId`), with the field a value there must carry.
_COMPONENT_PLACES = (("components", _KEY, "id"), ("entities", _ANY, "components", _KEY, "component"),
                     ("settings", "compliance", "eInvoicing", "componentId"))
_REQUIRED_ENDS = frozenset({"id", "component"})
_CONFIGURABLE = frozenset({"versionRange", "parameters", "provenance"})  # Blueprint componentUse, never its id


def _write_form(kind: str) -> str:
    """How the step runner (`_exec`) writes a step of `kind` into the site's record (contract 5.6): `settings` and
    `property` put `params.after` at `params.property` below the node, `definition` puts `params.definition` at the
    node, `remove` takes the node out, `order` reorders it. Shared by `_exec` and the component check."""
    if kind == "settings.set":
        return "settings"
    if kind.endswith((".set_property", ".configure")):
        return "property"
    if kind.endswith(".reorder"):
        return "order"
    if kind.endswith((".quarantine", ".disable")):
        return "remove"
    return "definition"


def _write_node(kind: str, segs: list[str]) -> list[str]:
    """The record node a step writes: the settings document named by the pointer's first segment for `settings.set`,
    the node at the pointer for every other kind. Shared by `_exec` and the component check."""
    return ["settings", segs[0]] if kind == "settings.set" else segs


def _step_write(step: dict[str, Any]) -> tuple[str, list[str], Any]:
    """(form, record path, value) of what `step` writes, read as `_exec` writes it; the value is `_NOTHING` when the
    step puts none. Raises on a shape the step runner cannot write (a property that is not a pointer)."""
    kind, params = step["kind"], step["params"]
    form, node = _write_form(kind), _write_node(kind, _segs(step["pointer"]))
    if form in ("settings", "property"):
        prop = params["property"]
        if not isinstance(prop, str) or not prop.startswith("/"):
            raise ValueError("property")
        return form, node + _segs(prop), params["after"] if "after" in params else _NOTHING
    return form, node, params["definition"] if form == "definition" else _NOTHING


def _refs_below(prefix: tuple, value: Any, rest: tuple, element: bool, required: bool) -> dict | None:
    if element and not isinstance(value, dict):
        return None  # a list element is an object
    if not rest:
        if isinstance(value, str) and value:
            return {prefix: value}
        return {} if value is None and not required else None
    if value is None:
        return {}
    head, nxt = rest[0], rest[1:]
    if head in (_KEY, _ANY):
        if not isinstance(value, list):
            return None
        out: dict = {}
        for i, item in enumerate(value):
            field = nxt[0] if head == _KEY else "id"
            if field != "id" and isinstance(item, dict) and ("id" in item or "order" in item):
                return None  # a binding is keyed by its component alone, never by a key the step runner matches
            key = item.get(field) if isinstance(item, dict) else None
            # an element without its key gets its index, which no pointer segment (always text) equals
            found = _refs_below(prefix + (key if isinstance(key, str) else i,), item, nxt, True, required)
            if found is None:
                return None
            out.update(found)
        return out
    if not isinstance(value, dict):
        return None
    if head not in value:
        return None if not nxt and required else {}
    return _refs_below(prefix + (head,), value[head], nxt, False, required)


def _refs_at(path: list[str], value: Any) -> dict | None:
    """The component references (record path to id) that `value`, put at record `path`, places in the site's record;
    None when a place that holds a component id cannot be read there."""
    out: dict = {}
    for place in _COMPONENT_PLACES:
        n = min(len(path), len(place))
        if any(p not in (_KEY, _ANY) and p != seg for p, seg in zip(place[:n], path[:n])):
            continue
        if len(path) > len(place):
            return None  # below a component id
        element = bool(path) and place[len(path) - 1] in (_KEY, _ANY)
        found = _refs_below(tuple(path), value, place[len(path):], element, place[-1] in _REQUIRED_ENDS)
        if found is None:
            return None
        out.update(found)
    return out


def _through_a_list(start: int, path: list[str]) -> bool:
    """True when the property part of `path` (from `start`) runs through a list of components, entities or bindings:
    the step runner sets a property through objects only."""
    for place in _COMPONENT_PLACES:
        for i in range(start, min(len(path), len(place))):
            if place[i] in (_KEY, _ANY) and all(p in (_KEY, _ANY) or p == seg for p, seg in zip(place[:i], path[:i])):
                return True
    return False


def _element_places(path: list[str]) -> list[tuple]:
    """The component places in which `path` ends at one list element (a component, an entity or a binding)."""
    n = len(path)
    return [place for place in _COMPONENT_PLACES if 0 < n < len(place) and place[n - 1] in (_KEY, _ANY) and all(
        p in (_KEY, _ANY) or p == seg for p, seg in zip(place[:n], path))]


def _keyed_as_pointed(path: list[str], value: Any) -> bool:
    """A definition put at a list element of a component place carries the key its pointer names (the field the
    record is keyed by there), so the element the step runner writes is the one the check reads."""
    for place in _element_places(path):
        field = place[len(path)] if place[len(path) - 1] == _KEY else "id"
        if not isinstance(value, dict) or value.get(field) != path[-1]:
            return False
    return True


def _touches_components(segs: list[str]) -> bool:
    return segs[:1] in (["components"], ["settings"]) or (segs[:1] == ["entities"] and segs[2:3] == ["components"])


def _module_components(kind: str, params: dict[str, Any]) -> list[Any] | None:
    node = params.get("definition" if kind == "module.enable" else "after")
    if not isinstance(node, dict):
        return None
    out = [node.get("component")]
    timesheets = node.get("timesheets")
    if timesheets is not None:
        if not isinstance(timesheets, dict):
            return None
        if "invoicingComponent" in timesheets:
            out.append(timesheets["invoicingComponent"])
    return out


def _named_components(step: Any) -> list[str] | None:
    """The component ids `step` puts in the site's record, read where the step runner writes (`_step_write`), plus the
    ids its pointer and subject name; None when a reference cannot be read, the shape is one the check does not take
    or the kind is unknown (the caller refuses: fail closed, never skipped)."""
    if not isinstance(step, dict):
        return None
    kind, params, subject, pointer = step.get("kind"), step.get("params"), step.get("subject"), step.get("pointer")
    if not isinstance(pointer, str) or not isinstance(params, dict):
        return None
    if kind in COMPONENT_REMOVAL_KINDS:
        return []
    if kind not in COMPONENT_NAMING_KINDS and kind not in COMPONENT_FREE_KINDS:
        return None
    segs = _segs(pointer)
    if kind in ("module.enable", "module.configure"):  # 0.5.0: the node put in place names its component
        if segs[:1] != ["modules"]:
            return None  # a module step writes below /modules only
        out = _module_components(kind, params)
    else:
        try:
            form, path, value = _step_write(step)
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            return None
        if form in ("settings", "property") and _through_a_list(len(_write_node(kind, segs)), path):
            return None
        if form == "definition" and not _keyed_as_pointed(path, value):
            return None
        refs = {} if value is _NOTHING else _refs_at(path, value)
        if refs is None:
            return None
        out = list(refs.values())
        if kind in COMPONENT_FREE_KINDS:
            # a kind that names no component, pointed or writing into the component list, the bindings or the settings
            touches = _touches_components(segs) or _touches_components(path) or _element_places(path)
            return None if out or touches else []
        sid = subject.get("id") if isinstance(subject, dict) else None
        if kind == "settings.set" and (len(segs) != 1 or _touches_components(segs)):
            return None  # a settings step names one settings document
        if kind.startswith("component."):
            if len(segs) != 2 or segs[0] != "components":
                return None
            if kind == "component.configure" and path[2:3] and path[2] not in _CONFIGURABLE:
                return None
            if kind == "component.enable" and (not isinstance(value, dict) or value.get("id") != segs[1]):
                return None
            out += [segs[1], sid]
        elif kind.startswith("binding."):
            if len(segs) != 4 or segs[0] != "entities" or segs[2] != "components":
                return None
            out += [segs[3], sid]
        elif kind.startswith("entity.") and (len(segs) < 2 or segs[0] != "entities" or (
                kind == "entity.add" and len(segs) != 2)):
            return None
    if out is None or not all(isinstance(c, str) and c for c in out):
        return None
    return out


def _held_components(site: Any) -> dict | None:
    """The component references the site's own record holds: its component list, the entities' bindings and the
    e-invoicing component (record path to id); None when that record cannot be read (the caller refuses)."""
    config = site.config
    refs = _refs_at([], config) if isinstance(config, dict) and isinstance(config.get("components"), list) else None
    if refs is not None:
        return refs
    if site.applied is None and not site.history and not site.applied_ids:
        return {}
    return None


def _components_after(held: dict, steps: list[Any]) -> dict:
    """The references the record holds after `steps` run on `held`, in step order, each step read as the step runner
    writes it (`_step_write`): it takes out what stood at or below the place it writes, then adds what it puts there."""
    out = dict(held)
    for step in steps:
        form, path, value = _step_write(step)
        if form == "order":
            continue
        out = {p: c for p, c in out.items() if p[:len(path)] != tuple(path)}
        if value is not _NOTHING:
            out.update(_refs_at(path, value) or {})
    return out


# The site states a stored site can hold: contracts/engine-adapter/common.schema.json `siteStatus.state` without "absent"
# (a state no row holds). A saved copy naming any other state is damaged (ERP-022).
SITE_STATES = frozenset({"provisioning", "ready", "applying", "recovery_required", "failed"})
_DIGEST_RE = re.compile(r"sha256:[a-f0-9]{64}")
VERSION_SETS = ["set-example", "set-example-2"]
PLAN_TOKEN_TTL = 900
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_STEPS = 500
MAX_MEMBERS = 1000

SERVICES = [
    "control_plane",
    "compiler",
    "simulator",
    "operate_gateway",
    "identity",
    "observability",
]

AUTHZ = {
    "capabilities": (SERVICES, "any"),
    "health": (["control_plane", "observability", "operate_gateway"], "any"),
    "site_status": (["control_plane", "compiler", "simulator"], "any"),
    "export_config": (["control_plane", "compiler", "simulator"], "any"),
    "plan": (["control_plane", "compiler", "simulator"], "any"),
    "preview": (["control_plane", "compiler", "simulator"], "any"),
    "provision_site": (["control_plane"], "system_or_user"),
    "apply": (["control_plane"], "change"),
    "rollback": (["control_plane"], "change"),
    "sync_members": (["control_plane", "identity"], "system_or_user"),
}

OPERATIONS = set(AUTHZ)
RETRYABLE = {"site_not_ready", "plan_token_invalid", "concurrent_change", "timeout", "engine_unavailable"}

STEP_KINDS = {
    "settings.set": "supported",
    "component.enable": "supported",
    "component.configure": "supported",
    "component.disable": "supported",
    "location.upsert": "supported",
    "location.disable": "supported",
    "entity.add": "supported",
    "entity.set_property": "supported",
    "entity.quarantine": "supported",
    "field.add": "supported",
    "field.set_property": "supported",
    "field.reorder": "supported",
    "field.quarantine": "supported",
    "option.add": "supported",
    "option.reorder": "supported",
    "option.quarantine": "supported",
    "relation.add": "supported",
    "relation.set_property": "supported",
    "relation.quarantine": "supported",
    "binding.add": "unsupported",
    "binding.set_property": "unsupported",
    "binding.disable": "unsupported",
    "role.upsert": "gated",
    "role.disable": "gated",
    "workflow.upsert": "supported",
    "workflow.disable": "supported",
    "approval.upsert": "supported",
    "approval.disable": "supported",
    "report.upsert": "supported",
    "report.disable": "supported",
}

SECTION_OF = {
    "component": "components",
    "location": "locations",
    "entity": "entities",
    "role": "roles",
    "workflow": "workflows",
    "approval": "approvals",
    "report": "reports",
}
SETTINGS = ("company", "compliance", "i18n")
# SEC-022 (ADR-0051 item 7): the only first pointer segments a step may target. Anything else, in particular a `_`
# prefixed key such as the adapter's own `_typeChangedPointers` record, is refused at plan time.
ALLOWED_POINTER_ROOTS = frozenset(SECTION_OF.values()) | frozenset(SETTINGS)

# SEC-022 (ADR-0051 item 7): the root a step's pointer must start at, by kind. A kind's section is the part before
# the dot (`location.upsert` -> `location` -> `/locations`); the sub-element kinds `field.*`, `relation.*` and
# `option.*` live inside an entity, so they sit under `/entities`; `settings.set` takes only the settings roots.
# Unsupported kinds (`binding.*`) get no entry and so no root.
_SECTION_OF_KIND_PREFIX = {**{p: p for p in SECTION_OF}, "field": "entity", "relation": "entity", "option": "entity"}
KIND_ROOTS: dict[str, frozenset[str]] = {
    kind: (
        frozenset(SETTINGS)
        if kind == "settings.set"
        else frozenset({SECTION_OF[_SECTION_OF_KIND_PREFIX[kind.split(".")[0]]]})
    )
    for kind, support in STEP_KINDS.items()
    if support != "unsupported"
}

EXPORTED = {
    "settings_company": ["legalName", "tradeName", "country", "crNumber", "vatNumber", "sizeBand", "industry", "languages", "locale"],
    "settings_compliance": ["country", "countryPack", "eInvoicing", "vat", "hijriDisplay", "documentLanguages", "payroll"],
    "settings_intl": ["defaultLocale", "labelOverrides"],
    "component": ["id", "versionRange"],
    "location": ["id", "kind", "labels", "city"],
    "entity": ["id", "labels", "kind", "numbering", "workflow", "fields", "relations"],
    "field": [
        "id",
        "type",
        "required",
        "unique",
        "indexed",
        "maxLength",
        "precision",
        "min",
        "max",
        "options",
        "target",
        "computed",
        "readOnly",
        "labels",
    ],
    "relation": ["id", "labels", "target", "kind"],
    "role": ["id", "labels", "function", "scope", "permissions", "isAdmin"],
    "workflow": ["id", "entity", "labels", "states", "transitions"],
    "state": ["id", "kind", "locksEditing", "labels"],
    "transition": ["id", "from", "to", "actionLabels", "allowedRoles", "guards"],
    "approval": ["id", "labels", "appliesTo", "conditions", "steps", "selfApproval"],
    "report": ["id", "kind", "labels", "entity", "metrics", "filters", "visibleToRoles"],
}
CHILDREN = {
    "entity": {"fields": "field", "relations": "relation"},
    "workflow": {"states": "state", "transitions": "transition"},
}
ORDERED = {"fields", "options", "states", "steps", "metrics"}

_ULID = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid(n: int) -> str:
    out = ""
    for _ in range(26):
        out = _ULID[n % 32] + out
        n //= 32
    return out


def _new_event_id() -> str:
    """Time-ordered, collision-free across workers: 48-bit milliseconds then 80 random bits, as a ULID."""
    return _ulid((int(time.time() * 1000) << 80) | secrets.randbits(80))


class AdapterError(Exception):
    def __init__(
        self,
        code: str,
        details: dict[str, Any] | None = None,
        stage: str = "validate",
        retry_after_ms: int | None = None,
    ):
        super().__init__(code)
        self.code = code
        self.details = details or {}
        self.stage = stage
        self.retry_after_ms = retry_after_ms

    def to_error(self) -> dict[str, Any]:
        err: dict[str, Any] = {
            "code": self.code,
            "messageKey": "errors.adapter." + self.code,
            "retryable": self.code in RETRYABLE,
            "stage": self.stage,
        }
        if self.retry_after_ms is not None:
            err["retryAfterMs"] = self.retry_after_ms
        if self.details:
            err["details"] = self.details
        return err


class HooksDisabled(Exception):
    """Raised when a test hook is called on a production adapter instance."""


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


_MISSING = _Missing()


_NO_EXPECT = object()  # `_site_snapshot(expect=...)` left out: an unconditional copy write


class _LeaseLost(Exception):
    """This worker no longer owns its operation (lease expired, or another worker recovered it): stop, write nothing."""


class _StatePersistFailed(Exception):
    """The tenant-database copy of the site state could not be written (BPL-033): the operation ends recovery_required."""


class _Early(Exception):
    def __init__(self, status: str, error: dict[str, Any] | None):
        super().__init__(status)
        self.status = status
        self.error = error


def _segs(pointer: str) -> list[str]:
    return [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]


def _unbound_posting_steps(steps: list[Any]) -> list[int]:
    """The indices of the `entity.add` steps that put a document type that posts (`_posting_type`) in place with no
    binding that names a component: no entry of its definition's `components` has a non-empty string `component`. A step
    whose entity cannot be read (pointer, subject or definition id) counts too: fail closed."""
    out = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict) or step.get("kind") != "entity.add":
            continue
        pointer, subject, params = step.get("pointer"), step.get("subject"), step.get("params")
        defn = params.get("definition") if isinstance(params, dict) else None
        segs = _segs(pointer) if isinstance(pointer, str) else []
        ids = [segs[1] if len(segs) == 2 and segs[0] == "entities" else None,
               subject.get("id") if isinstance(subject, dict) else None, defn.get("id") if isinstance(defn, dict) else None]
        if not all(isinstance(x, str) for x in ids):
            out.append(i)
        elif any(_posting_type(x) for x in ids):
            comps = defn.get("components") if isinstance(defn, dict) else None
            if not (isinstance(comps, list) and any(
                    isinstance(c, dict) and isinstance(c.get("component"), str) and c["component"] for c in comps)):
                out.append(i)
    return out


def min_pointer_segments(kind: str) -> int:
    """Fewest pointer segments a step of `kind` needs (ADR-0051 item 7); anything shorter names no element.

    `settings.set` addresses a settings document (`/company`); `field.reorder` a field list
    (`/entities/<id>/fields`, 3); `option.reorder` an option list (`/entities/<id>/fields/<id>/options`, 5);
    `option.add` and `option.quarantine` one option (6); `field.*` and `relation.*` elements 4; every other kind
    one element of a section (`/<section>/<id>`, 2).
    """
    if kind == "settings.set":
        return 1
    if kind == "field.reorder":
        return 3
    section = kind.split(".")[0]
    if section == "option":
        return 5 if kind == "option.reorder" else 6
    if section in ("field", "relation"):
        return 4
    return 2


# SEC-022 (ADR-0051 items 3, 7 and 8): `entity.*` steps address the entity itself, `/entities/<id>`, exactly. A
# set_property step names only a Blueprint property of its element (`contracts/blueprint.schema.json`, where each of
# these has `additionalProperties: false`), never the identity (`id`: renaming a field onto another's id defeats the
# checks keyed on it) nor an entity's element lists (`fields`, `relations`: only the `field.*` and `relation.*` kinds
# change those, each with its own checks). An allow list, so a case or encoding variant (`/Fields`, `/%66ields`) is
# refused too. `tests/test_sec_022_review_followups_7.py` pins these sets to the schema.
SETTABLE_PROPERTIES = {
    "entity.set_property": frozenset({"labels", "pluralLabels", "kind", "numbering", "workflow", "components", "provenance"}),
    "field.set_property": frozenset({
        "type", "required", "unique", "maxLength", "precision", "min", "max", "options", "target", "computed",
        "readOnly", "labels", "default", "visibleToRoles",
    }),
    # `options` on a relation is not a Blueprint property: it is the engine link target. This rule lets it through to the
    # `/options` target checks in `_judge` (SEC-022 follow-up 4); the engine backend writes no relation `/options` and
    # refuses it at plan (BPL-033 slice 2, `frappe_backend.WRITTEN_PROPERTIES`).
    "relation.set_property": frozenset({"labels", "target", "kind", "cardinality", "onDelete", "required", "options"}),
}
# The kinds that carry `params.property` (contract: a pointer below the subject, pattern `^(/[^/]+)+$`). `_segs` drops
# any text before the first `/`, so `_judge` needs a well-formed pointer itself: schema validation can be skipped.
PROPERTY_KINDS = frozenset({
    "settings.set", "component.configure", "entity.set_property", "field.set_property", "relation.set_property",
})
# Element properties with their own checks keyed on the exact spelling (`/type` gated and recorded, `/options` and
# `/target` target checks): any other spelling that reaches them (`/type/x`, `/options/0`) is refused.
EXACT_ELEMENT_PROPERTIES = {
    "field.set_property": frozenset({"type", "options", "target"}),
    "relation.set_property": frozenset({"options", "target"}),
}


def _property_head(prop: Any) -> str | None:
    """The first decoded segment of a step's `property` pointer, or None when it is not a well-formed pointer."""
    if not isinstance(prop, str) or not prop.startswith("/"):
        return None
    parts = _segs(prop)
    return parts[0] if parts and "" not in parts else None


def _cfg_segs(pointer: str) -> list[str]:
    segs = _segs(pointer)
    return ["settings"] + segs if segs and segs[0] in SETTINGS else segs


def _element_key(kind_or_list: str | None, element: Any) -> str | None:
    """The key of one list element (contract 9.3): an option is keyed by its `value`, never by an `id` or an `order`
    it does not have (ADR-0072 item 8, BPL-050); every other element by its `id`, else its `order`. `kind_or_list` is the
    step kind (`option.add`) or the name of the list holding the element (`options`). None when it has no usable key."""
    if not isinstance(element, dict):
        return None
    if kind_or_list == "options" or (kind_or_list or "").startswith("option."):
        value = element.get("value")
        return value if isinstance(value, str) else None
    key = element.get("id", element.get("order"))
    return None if key is None else str(key)


def _walk(node: Any, segs: list[str]) -> Any:
    holder: str | None = None  # the dict key that led to the current list: `options` lists are keyed by value
    for seg in segs:
        if isinstance(node, dict):
            if seg not in node:
                return _MISSING
            node = node[seg]
            holder = seg
        elif isinstance(node, list):
            hit = [x for x in node if _element_key(holder, x) == seg]
            if not hit:
                return _MISSING
            node = hit[0]
        else:
            return _MISSING
    return node


def _sorted_children(name: str, items: list[Any]) -> list[Any]:
    return items if name in ORDERED else sorted(items, key=lambda x: str(x.get("id", "")))


def _project(kind: str, node: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in EXPORTED[kind]:
        if key in node:
            value = copy.deepcopy(node[key])
            child = CHILDREN.get(kind, {}).get(key)
            if child:
                value = _sorted_children(key, [_project(child, c) for c in value])
            out[key] = value
    return out


def _set_path(doc: dict[str, Any], prop: str, params: dict[str, Any]) -> None:
    segs = _segs(prop)
    cur = doc
    for seg in segs[:-1]:
        cur = cur.setdefault(seg, {})
    if "after" in params:
        cur[segs[-1]] = copy.deepcopy(params["after"])
    else:
        cur.pop(segs[-1], None)


def _options_target_str(after: Any) -> str | None:
    """Mirror frappe_backend's `/options` value formatting so plan-time checks inspect what the backend writes."""
    if isinstance(after, str):
        return after
    if isinstance(after, list):
        return "\n".join(
            str(o.get("value") or o.get("id") or "") if isinstance(o, dict) else str(o)
            for o in after
        )
    return None


def _prune_empty(doc: dict[str, Any]) -> None:
    for key in [k for k, v in doc.items() if isinstance(v, dict)]:
        _prune_empty(doc[key])
        if not doc[key]:
            del doc[key]


class _RestoreConflict(Exception):
    """H1 of Eldon's review of #1171: a restore of an element the record holds aside takes the definition held (contract
    5.6 restore rule); any other definition is `definition_conflict`. Raised by `_exec` before any write, so a plan
    refuses it and an execute that reached it wrote nothing."""

    code, details, side_effect_free = "plan_rejected", {"reasonCode": "definition_conflict"}, True


_PART_LISTS = ("components", "locations", "entities", "roles", "workflows", "approvals", "reports")


class _Part:
    """One element of a site record (`ChangeEngineAdapter._part`): all that `_exec` without storage and `_wider` read of
    it, and the engine's active workflow of each type of a workflow group (`_flow_slots`)."""

    def __init__(self, config: dict[str, Any], retained: dict[str, Any], slots: dict[str, frozenset[Any]]):
        self.config, self.retained, self._flow_slots_held = config, retained, slots


def _copy_part(part: Any) -> Any:
    """Fix round 2 of #1171: a deep copy of one element of a record for `_inverse_widens`, the same as `copy.deepcopy`
    (types, order and shared parts kept) and several times faster for a large entity. The bytes are made here from
    the copy's own source and read back at once; nothing from outside is ever unpickled."""
    try:
        return pickle.loads(pickle.dumps(part, protocol=pickle.HIGHEST_PROTOCOL))
    except Exception:  # noqa: BLE001 - a value pickle does not take: the plain deep copy
        return copy.deepcopy(part)


def _content_key(value: Any) -> str:
    """Fix round 2 of #1171: the key `_inverse_widens` keeps each state once by. Its `repr`: two values of the plain types
    a record holds get one key only when they hold the same types (`True` and `1`, a list and a tuple, `0.0` and `-0.0`
    differ), in the same order, with their keys in the same order; any other object names its own address."""
    return repr(value)


def _flow_view(defn: dict[str, Any]) -> tuple[Any, dict[str, tuple[int, Any]]] | None:
    """M1 (b) of review 6552261300 on #1171: what `FrappeBackend._deploy_workflow` writes of a workflow that decides who
    may edit, submit, cancel or move a document: the first state (where a new document starts: the `initial` one, else
    the first listed) and, per state, its `doc_status` (a `final` state submits, 1, unless it is named as a rejection and
    a move from a state that is not final reaches it; every other state is a draft, 0) and its edit role (the first role
    of the first move out of it; None for `System Manager`, which no Blueprint role is). None when a part cannot be read
    the way the engine reads it: counted wider. A copy of that code (frappe_backend.py is another file of this lane);
    `test_bpl_033_held_points_fix1.py` compares the two on the simulated engine's rows."""
    from change_engine.guarded_apply.workflow_engine import TERMINAL_REJECT_STATE_NAMES

    states, moves = defn.get("states") or [], defn.get("transitions") or []
    if not (isinstance(states, list) and isinstance(moves, list)):
        return None
    if not all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in states) or \
            len({s["id"] for s in states}) != len(states):
        return None
    if not all(isinstance(t, dict) and all(isinstance(t.get(k), str) for k in ("id", "from", "to"))
               and isinstance(t.get("allowedRoles"), list) and t["allowedRoles"]
               and all(isinstance(r, str) for r in t["allowedRoles"]) for t in moves):
        return None
    ordered = sorted(states, key=lambda s: 0 if s.get("kind") == "initial" else 1)
    kinds = {s["id"]: s.get("kind", "normal") for s in ordered}
    out: dict[str, tuple[int, Any]] = {}
    for s in ordered:
        sid = s["id"]
        status = 0
        if s.get("kind", "normal") == "final":
            came = any(t["to"] == sid and kinds.get(t["from"]) != "final" for t in moves)
            status = 0 if sid.strip().lower() in TERMINAL_REJECT_STATE_NAMES and came else 1
        out[sid] = (status, next((t["allowedRoles"][0] for t in moves if t["from"] == sid), None))
    return (ordered[0]["id"] if ordered else None), out


class ChangeEngineAdapter:
    """Real engine adapter backed by change_engine guarded_apply, an AdapterStore, and optional FrappeRuntimeBackend.

    Fails closed: test hooks are off unless asked for, and are refused (like a volatile or file-based store) when the
    environment is production or unknown (ADR-0041). `lease_seconds` is how long a worker may hold an operation before
    another worker may recover it; keep it above the longest operation (the contract deadline is at most one hour).
    """

    def __init__(
        self,
        test_hooks: bool = False,
        db_path: str = ":memory:",
        frappe_backend: Any | None = None,
        store: AdapterStore | None = None,
        environment: str | None = None,
        lease_seconds: int = 3900,
        *,
        action_policy: ActionPolicyEnforcer | None = None,
        action_handlers: dict[str, Callable[[Any, AuthorizedAction], Any]] | None = None,
        resolve_session_tenant: Callable[[str], str | None] | None = None,
        require_binding: bool = True,
    ) -> None:
        production = is_production(test_hooks, environment)
        if production and test_hooks:
            raise StoreRefused("test hooks are refused in production (an environment set to production, empty or unknown counts as production)")
        # ADP-C-075 (contract 4.4, ERP-046): refuse a pre-binding artifact on a production site. On by default in every
        # build, test builds included, so a forgotten switch cannot leave it off. Only the literal False turns it off
        # (None, 0, "" or "false" leave it on), and only in a test build (ADP-C-069): a test that needs it off says so
        # by name (harness.make_old_sample_adapter, make_harness and make_frappe_harness for ADP-C-075 run (1)).
        self._require_binding = require_binding is not False
        if not self._require_binding and not test_hooks:
            raise ValueError("the pre-binding refusal can be switched off in a test build only (ADP-C-069, ADP-C-075)")
        if store is None and production:
            raise StoreRefused("no adapter store given: production needs MariaDB on the tenant database (ADR-0041)")
        self._production = production  # Eldon's lock on the no-write kinds reads it; set once, here
        self.test_hooks = test_hooks
        self.db_path = db_path
        self.lease_seconds = lease_seconds
        self.store = store if store is not None else SQLiteAdapterStore(db_path=db_path)
        assert_store_allowed(self.store, production)
        if not self._require_binding:  # ERP-046: said once, after every refusal above; no tenant, no store path
            _LOGGER.warning("the pre-binding refusal is switched off in this test build (test hooks on, ADP-C-075)")
        self.frappe_backend = frappe_backend
        self._action_policy = action_policy
        self._action_handlers = dict(action_handlers or {})
        # This lookup is backed by authenticated session state and receives no request data.
        self._resolve_session_tenant = resolve_session_tenant
        self.now = 0
        self._faults: list[dict[str, Any]] = []
        self._lock_hook: Callable[[], None] | None = None
        self.recover_interrupted()

    @property
    def require_binding(self) -> bool:
        """Read-only: fixed when the adapter is built (RULES 42 L2 on ERP-046)."""
        return self._require_binding

    @staticmethod
    def _site_snapshot(
        site: SiteRecord, *, pending: bool = False, token: str | None = None, expect: Any = _NO_EXPECT
    ) -> dict[str, Any]:
        """The state copy for the tenant database. `pending` writes it as recovery_required: the store has not yet
        committed the outcome this snapshot describes (BPL-033). `token` tags the write; `expect` makes it a compare-and-set
        on the token the copy must still carry (see `ChangeEngineAdapter._repair_state_copy`); left out, it is unconditional."""
        snap = {
            "state": "recovery_required" if pending else site.state,
            "site_class": site.site_class,
            "engine_target": site.engine_target,
            "blueprint_id": site.blueprint_id,
            "country_pack": site.country_pack,
            "applied": site.applied,
            "applied_ids": set(site.applied_ids),
            "history": site.history,
            "sync_version": site.sync_version,
            "config": site.config,
            "retained": site.retained,
            "write_token": token,
        }
        if expect is not _NO_EXPECT:
            snap["expect_token"] = expect
        return snap

    @staticmethod
    def _mirror_key(snap: dict[str, Any], *, with_state: bool) -> str:
        """What the copy mirrors, as canonical text: equal keys mean the copy says what the store says."""
        fields = ("site_class", "engine_target", "blueprint_id", "country_pack", "applied", "applied_ids", "history",
                  "sync_version", "config", "retained") + (("state",) if with_state else ())
        return json.dumps({k: snap[k] for k in fields}, sort_keys=True, default=sorted)

    def _repair_state_copy(self, tenant_id: str, *, rotate: bool = False) -> None:
        """Make the tenant-database copy say what the operation store says (BPL-033). Best effort: it never raises.

        The store is the source of truth. A copy can lag it (a crash or a failed write after the store committed). Skipped
        while an operation holds the site (it writes its own copy). The copy is read before the store and the rewrite is a
        compare-and-set on the token read, so a writer that got in between wins and nothing newer is overwritten.
        `rotate` rewrites even a matching copy with a fresh token: recovery uses it so no writer from before the recovered
        operation can still pass its compare-and-set and promote the copy (re-review 2 at aa8849d)."""
        backend = self.frappe_backend
        loader = getattr(backend, "load_site_state", None)
        if backend is None or not callable(loader) or tenant_id == "platform":
            return
        try:
            try:
                seen = loader(tenant_id)
                expect = seen.get("write_token") if seen else None
            except Exception as exc:
                if not hasattr(exc, "damaged_copy_token"):
                    raise  # a failed read writes nothing
                # ERP-022 (#1047 round 2): a damaged copy is rewritten from the store like a lagging one, as a
                # compare-and-set on the token in its row, so it is fenced too; only when the store holds the site.
                _LOGGER.warning("state copy of tenant %s refused (%s); rewritten from the operation store if it holds "
                                "the site", tenant_id, getattr(exc, "code", type(exc).__name__))
                seen, expect, rotate = None, exc.damaged_copy_token, True
            site = self.store.get_site(tenant_id)
            if site is None or site.lock is not None:
                return
            want = self._site_snapshot(site)
            # A site the store holds blocked is fenced on every repair, even when the copy already matches: a rotation
            # that failed once is retried by the next sweep, so no earlier writer can promote the copy (re-review 3).
            rotate = rotate or site.state == "recovery_required"
            if (not rotate and seen is not None
                    and self._mirror_key(seen, with_state=True) == self._mirror_key(want, with_state=True)):
                return
            backend.persist_site_state(tenant_id, self._site_snapshot(site, token=self._new_id("cp"), expect=expect))
        except Exception as exc:
            # retried by the next recovery sweep, replay or already_applied; no row content in the log
            _LOGGER.warning("state copy repair of tenant %s failed (%s); the next sweep retries",
                            tenant_id, getattr(exc, "code", type(exc).__name__))

    def _execute_as_caller(
        self,
        tenant_id: str,
        caller: dict[str, Any] | None,
        fn: Callable[[Any], Any],
    ) -> Any:
        """Run a trusted internal callback under the caller's Frappe User permissions (T36)."""
        if self.frappe_backend is None:
            raise AdapterError("engine_unavailable", stage="execute")
        try:
            return self.frappe_backend._execute_as_caller(tenant_id, caller, fn)
        except AdapterError:
            raise
        except Exception as exc:
            code = getattr(exc, "code", "engine_unavailable")
            details = getattr(exc, "details", {})
            stage = getattr(exc, "stage", "execute")
            raise AdapterError(code, details, stage=stage) from None

    def execute_action(self, session: str, request: ActionRequest) -> Any:
        """Dispatch a business write to its server-registered handler after policy admission.

        Handlers run with the resolved human's engine permissions. They must apply
        the admitted snapshot, verify target revisions in the effect transaction,
        and return only after a durable effect.
        """
        if self._action_policy is None:
            raise AdapterError("permission_denied", stage="authorize")
        tenant_id = None
        if self._resolve_session_tenant is not None and type(session) is str:
            try:
                tenant_id = self._resolve_session_tenant(session)
            except Exception:
                pass  # The enforcer records the missing binding as a refusal.
        action_id = request.action_id if type(request) is ActionRequest else None
        handler = self._action_handlers.get(action_id) if type(action_id) is str else None
        action = self._action_policy.authorize(
            session, request, session_tenant_id=tenant_id,
            handler_available=callable(handler) and self.frappe_backend is not None,
        )
        if action is None or handler is None or tenant_id is None:
            raise AdapterError("permission_denied", stage="authorize")
        caller = {"service": "operate_gateway", "onBehalfOf": {"kind": "user", "id": action.submitter_id}}
        try:
            return self._action_policy.execute_admitted(
                action, lambda run: self._execute_as_caller(tenant_id, caller, run), handler,
            )
        except Exception as exc:
            code = "permission_denied" if isinstance(exc, AdapterError) and exc.code == "permission_denied" else "engine_unavailable"
            raise AdapterError(code, stage="execute") from None

    # ------------------------------------------------------------------ test hooks
    def _need_hooks(self) -> None:
        if not self.test_hooks:
            raise HooksDisabled("test hooks are not available in this build")

    def fault(
        self,
        stage: str,
        step_seq: int | None = None,
        post_condition_id: str | None = None,
        during_compensation: bool = False,
    ) -> None:
        self._need_hooks()
        self._faults.append(
            {
                "stage": stage,
                "step_seq": step_seq,
                "pc": post_condition_id,
                "comp": during_compensation,
            }
        )

    def on_lock_held(self, callback: Callable[[], None]) -> None:
        self._need_hooks()
        self._lock_hook = callback

    def advance_time(self, seconds: int) -> None:
        self._need_hooks()
        self.now += seconds

    @staticmethod
    def _canonical_site(site: SiteRecord | None) -> SiteRecord | None:
        """ADR-0086: a site stored before the rename holds the legacy `frappe` id; report only `change_engine`."""
        if site is not None and site.engine_target.get("adapter") in LEGACY_ADAPTER_IDS:
            site.engine_target = {**site.engine_target, "adapter": ADAPTER_ID}
        return site

    @staticmethod
    def _canonical_outcome(outcome: Any) -> Any:
        """ADR-0086: an outcome stored before the rename may name the legacy id in `engineTarget` (a provision_site outcome)
        or in `site.engineTarget` (an apply or rollback outcome). A replay reports the canonical id on a copy; the stored
        bytes are never rewritten by a read. A sync_members outcome has no engine target and passes through."""
        if not isinstance(outcome, dict):
            return outcome
        for holder in (outcome, outcome.get("site")):
            target = holder.get("engineTarget") if isinstance(holder, dict) else None
            if isinstance(target, dict) and target.get("adapter") in LEGACY_ADAPTER_IDS:
                holder["engineTarget"] = {**target, "adapter": ADAPTER_ID}
        return outcome

    def _get_or_hydrate_site(self, tenant_id: str) -> SiteRecord | None:
        site = self._canonical_site(self.store.get_site(tenant_id))
        if site is not None or self.frappe_backend is None or tenant_id == "platform":
            return site
        loader = getattr(self.frappe_backend, "load_site_state", None)
        if not callable(loader):
            return None
        snap = loader(tenant_id)
        if not snap:
            return None
        params = {
            "siteClass": snap["site_class"],
            "engineTarget": snap["engine_target"],
            "blueprintId": snap["blueprint_id"],
            "countryPack": snap["country_pack"],
        }
        site = SiteRecord(tenant_id, params)
        site.state = snap["state"]
        site.applied = copy.deepcopy(snap["applied"])
        site.applied_ids = set(snap["applied_ids"])
        site.history = copy.deepcopy(snap["history"])
        site.sync_version = int(snap["sync_version"])
        site.config = copy.deepcopy(snap["config"])
        site.retained = copy.deepcopy(snap["retained"])
        try:
            # ERP-022 (#1047 review High 2): a nested value the adapter's own export cannot read (a field list that is
            # null, an element with no id) was never written by it: damaged, never hydrated, like a copy that fails the
            # reader's checks (contract 5.6.5). export_config, plan and preview all read the config this way.
            self._export(site)
        except Exception:
            _LOGGER.warning("state copy of tenant %s refused: its config cannot be exported", tenant_id)
            raise AdapterError("recovery_required", stage="acquire") from None
        # ADR-0086 item 3: a read only normalises in memory. Save the row as the copy holds it, then report the canonical
        # id; the copy and the row keep agreeing, so the next recovery sweep has nothing to rewrite.
        return self._canonical_site(self.store.hydrate_site(site))

    def set_site_state(self, tenant_id: str, state: str) -> None:
        self._need_hooks()
        site = self._get_or_hydrate_site(tenant_id)
        if site is None:
            raise KeyError(tenant_id)
        site.state = state
        self.store.save_site(site)
        if self.frappe_backend is not None:
            self.frappe_backend.persist_site_state(tenant_id, self._site_snapshot(site))

    def data_probe(self, tenant_id: str, pointer: str, value: Any = None) -> Any:
        self._need_hooks()
        site = self._get_or_hydrate_site(tenant_id)
        if site is None:
            raise KeyError(tenant_id)
        segs = _segs(pointer)
        entity_id = segs[1] if segs[:1] == ["entities"] and len(segs) >= 2 else "_global"
        if value is not None:
            if _walk(site.config, _cfg_segs(pointer)) is _MISSING:
                raise ValueError("no active element at pointer")
            if self.frappe_backend is not None and entity_id != "_global":
                return self.frappe_backend.data_probe(tenant_id, pointer, value)
            return self.store.write_field_data(tenant_id, entity_id, pointer, value)
        if self.frappe_backend is not None and entity_id != "_global":
            return self.frappe_backend.data_probe(tenant_id, pointer, None)
        return self.store.read_field_data(tenant_id, entity_id, pointer)

    def plan_evidence(self, tenant_id: str, evidence_ref: str) -> list[str]:
        self._need_hooks()
        if self._get_or_hydrate_site(tenant_id) is None:
            raise KeyError(tenant_id)
        return self.store.get_evidence(tenant_id, evidence_ref)

    def execution_journal(self) -> list[dict[str, Any]]:
        self._need_hooks()
        return self.store.execution_journal()

    def auth_probe(self, tenant_id: str, member_ref: str) -> dict[str, Any]:
        self._need_hooks()
        if self._get_or_hydrate_site(tenant_id) is None:
            raise KeyError(tenant_id)
        if self.frappe_backend is not None:
            return self.frappe_backend.auth_probe(tenant_id, member_ref)
        member = self.store.get_member(tenant_id, member_ref)
        if member is None:
            return {"exists": False, "canAuthenticate": False, "emailSent": False}
        return {
            "exists": True,
            "canAuthenticate": member["canAuthenticate"],
            "emailSent": member["emailSent"],
        }

    def action_probe(self, tenant_id: str, member_ref: str) -> dict[str, Any]:
        self._need_hooks()
        if self._get_or_hydrate_site(tenant_id) is None:
            raise KeyError(tenant_id)
        if self.frappe_backend is not None:
            return self.frappe_backend.action_probe(tenant_id, member_ref)
        member = self.store.get_member(tenant_id, member_ref)
        # ADP-C-066: an active member with no role cannot act, like a disabled one (sync-members.schema.json roleIds)
        return {"allowed": bool(member and member["status"] == "active" and member["roleIds"])}

    def dropped_data(self) -> list[str]:
        return list(self.store.dropped_data)

    def events(self, tenant_id: str | None = None) -> list[dict[str, Any]]:
        return self.store.events(tenant_id)

    def audit_log(self) -> list[dict[str, Any]]:
        return self.store.audit_log()

    def reset(self) -> None:
        self._need_hooks()
        self.store.reset()
        if self.frappe_backend is not None:
            self.frappe_backend.reset_site()
        self.now = 0
        self._faults.clear()
        self._lock_hook = None

    def _take_fault(self, stage: str, step_seq: int | None = None, pc: str | None = None) -> dict[str, Any] | None:
        for f in self._faults:
            if f["stage"] == stage and (f["step_seq"] in (None, step_seq)) and (f["pc"] in (None, pc)):
                self._faults.remove(f)
                return f
        return None

    # ------------------------------------------------------------------ envelope & authz
    @staticmethod
    def _new_id(prefix: str) -> str:
        """Collision-free across workers sharing one database (an in-process counter is not)."""
        return f"{prefix}_{uuid.uuid4().hex[:24]}"

    def call(self, operation: str, context: Any, input: Any) -> dict[str, Any]:  # noqa: A002
        audit = {
            "auditId": self._new_id("aud"),
            "operation": operation,
            "requestId": None,
            "correlationId": None,
            "tenant": None,
            "service": None,
            "onBehalfOf": None,
            "inputHash": None,
            "artifactId": None,
            "result": None,
        }
        self.store.insert_audit(audit)
        try:
            result, replayed = self._dispatch(operation, context, input, audit)
            response: dict[str, Any] = {
                "ok": True,
                "result": result,
                "auditId": audit["auditId"],
                "replayed": replayed,
            }
            audit["result"] = "ok" if "status" not in result else result["status"]
        except AdapterError as exc:
            response = {"ok": False, "error": exc.to_error(), "auditId": audit["auditId"]}
            audit["result"] = exc.code
        except TenantMismatch:  # a store bound to another tenant (misrouted connection): it looks like an unknown tenant here
            err = AdapterError("tenant_not_found")
            response = {"ok": False, "error": err.to_error(), "auditId": audit["auditId"]}
            audit["result"] = err.code
            audit["tenant"] = None  # never write the foreign tenant id into this tenant's audit log
        except Exception as exc:
            code = getattr(exc, "code", None)
            if isinstance(code, str):
                err = AdapterError(code, getattr(exc, "details", None), stage=getattr(exc, "stage", "execute"))
            else:
                err = AdapterError("engine_unavailable", stage="execute")
            response = {"ok": False, "error": err.to_error(), "auditId": audit["auditId"]}
            audit["result"] = err.code
        finally:
            self.store.update_audit(audit)
        return response

    def _emit(self, etype: str, data: dict[str, Any], tenant_id: str | None = None) -> str:
        eid = _new_event_id()
        self.store.append_event(eid, etype, data, tenant_id)
        return eid

    def _dispatch(self, op: str, context: Any, inp: Any, audit: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        if op not in OPERATIONS:
            raise AdapterError("invalid_request", {"fields": ["/operation"]})
        # measured for every input: an input that is no object is refused only after the state read (below), unless it
        # cannot even be measured (no JSON value; only an in-process caller can send one), which stays invalid_request
        try:
            size = len(canon({"context": context, "input": inp}))
        except (TypeError, ValueError):
            if isinstance(inp, dict):
                raise
            raise AdapterError("invalid_request", {"fields": ["/input"]}) from None
        if size > MAX_REQUEST_BYTES:
            raise AdapterError(
                "limit_exceeded",
                {"limit": "request_bytes", "allowed": MAX_REQUEST_BYTES, "actual": size},
            )
        ctx_fields = validate_context(context)
        if ctx_fields:
            raise AdapterError("invalid_request", {"fields": ctx_fields})

        audit.update(
            requestId=context["requestId"],
            correlationId=context["correlationId"],
            tenant=context["tenantId"],
            service=context["caller"]["service"],
            onBehalfOf=copy.deepcopy(context["caller"]["onBehalfOf"]),
            inputHash=sha(inp),
        )
        tenant = context["tenantId"]
        # ERP-022, contract 5.6.5 (one order for every operation): the calling service; then the site's state, read
        # from the saved copy when the store has no record (a damaged copy answers recovery_required here, whoever the
        # call is made for, and no permission.denied); then the onBehalfOf rule; then every other check, the input's
        # own shape included. `capabilities` needs no state and never reads the copy.
        self._authorize_service(op, context)
        site = None if op == "capabilities" else self._get_or_hydrate_site(tenant)
        self._authorize(op, context, site)
        if not isinstance(inp, dict):
            raise AdapterError("invalid_request", {"fields": ["/input"]})
        self._check_contract_version(context["contractVersion"])
        self._prechecks(op, inp, context["contractVersion"])
        req_fields = validate_operation_request(op, context, inp)
        if req_fields:
            raise AdapterError("invalid_request", {"fields": req_fields})

        # The artifact checked is the one the operation runs, picked by operation; the other key is refused and a value
        # that is not an object is never skipped, with or without a schema validator loaded (RULES 42 H1 on ERP-046).
        key = ARTIFACT_INPUT_KEY.get(op)
        extra = [k for k in ("artifact", "forwardArtifact") if k != key and k in inp]
        if extra:
            raise AdapterError("invalid_request", {"fields": [f"/input/{k}" for k in extra]})
        if key is not None:
            artifact = inp.get(key)
            if not isinstance(artifact, dict):
                raise AdapterError("invalid_request", {"fields": [f"/input/{key}"]})
            inverse = artifact.get("inverse")
            if isinstance(inverse, dict) and inverse and inverse.get("artifactSchema") != artifact.get("artifactSchema"):
                # BPL-050 (#348 re-review): an embedded inverse has its forward's schema (compiled-artifact allOf). The
                # same answer as the schema validator gives (invalid_request).
                raise AdapterError("invalid_request", {"fields": [f"/input/{key}/inverse/artifactSchema"]})
            claimed = artifact.get("artifactId")
            audit["artifactId"] = claimed if isinstance(claimed, str) else None
            try:
                self._check_integrity(artifact)
                self._check_target(artifact, site)
                self._check_eligibility(artifact, site, lambda: self._answered_before(tenant, op, inp), op)
            except (KeyError, TypeError, AttributeError, IndexError, ValueError) as exc:
                # a malformed artifact (only possible without the schema validator) is invalid, never retryable
                raise AdapterError("invalid_request", {"fields": [f"/input/{key}"]}) from exc

        if tenant == "platform" and op not in ("capabilities", "health"):
            raise AdapterError("tenant_not_found")

        handler = getattr(self, "_op_" + op)
        return handler(context, inp, site, audit)

    def _deny(self, op: str, context: dict[str, Any]) -> None:
        self._emit(
            "permission.denied",
            {"action": op, "resource": "engine_adapter", "reason_code": "service_or_caller_not_allowed"},
            context["tenantId"],
        )
        raise AdapterError("permission_denied", stage="authorize")

    def _authorize_service(self, op: str, context: dict[str, Any]) -> None:
        """Contract 4.2 and 5.6.5 step 2: only the calling service, before the site's saved copy is read."""
        if context["caller"]["service"] not in AUTHZ[op][0]:
            self._deny(op, context)

    def _authorize(self, op: str, context: dict[str, Any], site: SiteRecord | None) -> None:
        services, rule = AUTHZ[op]
        who = context["caller"]["onBehalfOf"]
        kind = who["kind"] if who else None
        ok = context["caller"]["service"] in services
        if ok and rule == "system_or_user":
            ok = kind in ("system", "user")
        if ok and rule == "change" and site is not None and site.site_class == "production":
            ok = kind == "user" or (kind == "support" and bool(who.get("supportGrantId")))
        if ok and rule == "change" and site is not None and site.site_class == "sandbox":
            ok = kind is not None
        if ok and rule == "change" and site is None:
            ok = kind is not None
        if ok and rule == "change" and site is not None and site.site_class not in ELIGIBLE_LEVELS:
            ok = False  # ERP-022: a site class no rule names is refused (fail closed)
        if not ok:
            self._deny(op, context)

    def _check_contract_version(self, version: str) -> None:
        mm = ".".join(version.split(".")[:2])
        if mm not in {".".join(v.split(".")[:2]) for v in CONTRACT_VERSIONS}:
            raise AdapterError("unsupported_contract_version", {"supported": list(CONTRACT_VERSIONS)})

    def _prechecks(self, op: str, inp: dict[str, Any], contract_version: str) -> None:
        art = inp.get(ARTIFACT_INPUT_KEY[op]) if op in ARTIFACT_INPUT_KEY else None
        if isinstance(art, dict):
            schema = art.get("artifactSchema")
            # 4.3 (ADR-0072, ADR-0106): a listed schema whose minor is the request's contract minor, never mixed
            if schema not in ARTIFACT_SCHEMA_VERSIONS or schema.split(".")[:2] != contract_version.split(".")[:2]:
                raise AdapterError("unsupported_contract_version", {"supported": list(ARTIFACT_SCHEMA_VERSIONS)})
            steps = art.get("steps")
            if isinstance(steps, list) and len(steps) > MAX_STEPS:
                raise AdapterError(
                    "limit_exceeded",
                    {"limit": "steps_per_artifact", "allowed": MAX_STEPS, "actual": len(steps)},
                )
            size = len(canon(art))
            if size > MAX_ARTIFACT_BYTES:
                raise AdapterError(
                    "limit_exceeded",
                    {"limit": "artifact_bytes", "allowed": MAX_ARTIFACT_BYTES, "actual": size},
                )
        if op == "sync_members" and isinstance(inp.get("members"), list) and len(inp["members"]) > MAX_MEMBERS:
            raise AdapterError(
                "limit_exceeded",
                {"limit": "members_per_sync", "allowed": MAX_MEMBERS, "actual": len(inp["members"])},
            )

    def _check_integrity(self, artifact: dict[str, Any]) -> None:
        for art in (artifact, artifact.get("inverse")):
            if art is None:
                continue
            digest, art_id = artifact_hashes(art)
            if art["integrity"]["contentHash"] != digest or art["artifactId"] != art_id:
                raise AdapterError("artifact_integrity_failed")

    def _check_target(self, artifact: dict[str, Any], site: SiteRecord | None) -> None:
        """The forward artifact and its inverse, as integrity: rollback runs the inverse (RULES 42 H1 on ERP-046)."""
        for art in (artifact, artifact.get("inverse")):
            if art is None:
                continue
            target = art["engineTarget"]
            if (
                target["adapter"] not in ACCEPTED_ADAPTER_IDS
                or target["versionSet"] not in VERSION_SETS
                or (site is not None and site.engine_target["versionSet"] != target["versionSet"])
            ):
                raise AdapterError("unsupported_engine_target")

    def _check_eligibility(self, artifact: dict[str, Any], site: SiteRecord | None,
                           answered: Callable[[], bool] = lambda: False, op: str | None = None) -> None:
        """Contract 4.4: the levels (`_check_levels`), then, on a production site or a production adapter, every
        `entity.add` of a document type that posts names its component in a binding (`_unbound_posting_steps`), in the
        artifact and its inverse, else `component_not_eligible` with the step's pointer. On a rollback with an inverse
        (as `_run` picks it) only the inverse, the part that runs, is judged for bindings; both keep the `/steps`
        check. A finished run sent again keeps its stored outcome (ADR-0041)."""
        if site is None:
            return
        self._check_levels(artifact, site, answered)
        if site.site_class != "production" and not self._production:
            return
        inverse = artifact.get("inverse")
        parts = [("", artifact)] + ([("/inverse", inverse)] if inverse is not None else [])
        runs_inverse = op == "rollback" and isinstance(inverse, dict) and bool(inverse)
        for prefix, part in parts:
            steps = part.get("steps") if isinstance(part, dict) else None
            if not isinstance(steps, list):
                raise AdapterError("invalid_request", {"fields": [prefix + "/steps"]})
            if runs_inverse and not prefix:
                continue  # fix round 1: a rollback runs only the inverse (`_run`)
            unbound = _unbound_posting_steps(steps)
            if unbound and not answered():
                raise AdapterError("component_not_eligible", {"pointer": f"{prefix}/steps/{unbound[0]}"})

    def _check_levels(self, artifact: dict[str, Any], site: SiteRecord,
                      answered: Callable[[], bool] = lambda: False) -> None:
        """Contract 4.4 (ADP-C-074 to ADP-C-076): after the integrity and target checks, before anything touches the
        site. The class decides first (one not listed allows nothing), then the component ids of the artifact and its
        inverse, then every level and digest. Details carry the pointer only, never a level or a digest. Without a
        site there is no class: the site lookup refuses later. The level is the sender's claim: while integrity is
        self-computed and unsigned (9.1), this stops a mistaken or stale artifact, not a forged one."""
        if site is None:
            return
        allowed = ELIGIBLE_LEVELS.get(site.site_class, ())
        if artifact.get("artifactSchema") in PRE_BINDING_SCHEMAS:
            # no levels to check: refused on any class but sandbox once binding is required (ADP-C-075)
            if not allowed or (self.require_binding and site.site_class != "sandbox"):
                raise AdapterError("component_not_eligible", {"pointer": "/components"})
            return
        if not allowed:
            raise AdapterError("component_not_eligible", {"pointer": "/components"})
        inverse = artifact.get("inverse")
        parts = [("", artifact)] + ([("/inverse", inverse)] if inverse is not None else [])
        for prefix, part in parts:  # ADP-C-076: unique, sorted ids in both parts before any level
            comps = part.get("components") if isinstance(part, dict) else None
            ids = [c.get("id") for c in comps if isinstance(c, dict)] if isinstance(comps, list) else None
            if ids is None or len(ids) != len(comps) or not all(isinstance(i, str) for i in ids) or ids != sorted(set(ids)):
                raise AdapterError("invalid_request", {"fields": [prefix + "/components"]})
        for prefix, part in parts:
            for i, comp in enumerate(part["components"]):
                digest = comp.get("manifestDigest")
                if comp.get("certificationLevel") not in allowed or not (isinstance(digest, str) and _DIGEST_RE.fullmatch(digest)):
                    raise AdapterError("component_not_eligible", {"pointer": f"{prefix}/components/{i}"})
        if site.site_class != "production":
            return
        for prefix, part in parts:  # every component a step puts to work is listed (and so checked above) in its part
            listed = {c["id"] for c in part["components"]}
            steps = part.get("steps")
            if not isinstance(steps, list):
                raise AdapterError("invalid_request", {"fields": [prefix + "/steps"]})
            for i, step in enumerate(steps):
                named = _named_components(step)
                if named is None or not listed.issuperset(named):
                    raise AdapterError("component_not_eligible", {"pointer": f"{prefix}/steps/{i}"})
        if answered():
            return  # ADR-0041: a retry with the same key gets its stored outcome
        held = _held_components(site)
        if held is None:
            raise AdapterError("component_not_eligible", {"pointer": "/components"})
        applied = site.applied
        runs_here = artifact["blueprint"]["base"] == (applied["revision"] if applied else None) or bool(
            applied and applied["artifactId"] == artifact["artifactId"])
        for prefix, part in parts if runs_here else ():
            held = _components_after(held, part["steps"])  # what the site runs after this part: forward, then the undo
            if not {c["id"] for c in part["components"]}.issuperset(held.values()):
                raise AdapterError("component_not_eligible", {"pointer": prefix + "/components"})

    def _answered_before(self, tenant: str, op: str, inp: dict[str, Any]) -> bool:
        """True when this apply or rollback key has a stored outcome for the same input (ADR-0041); a run still in
        progress has none."""
        key = inp.get("idempotencyKey")
        if op not in ("apply", "rollback") or not isinstance(key, str):
            return False
        status, found = self.store.idem_status(tenant, op, key), self.store.idem_get(tenant, op, key)
        return bool(status and status[0] == "done" and found and found[0] == sha(inp))

    def _need_site(self, site: SiteRecord | None, ready: bool = True) -> SiteRecord:
        if site is None:
            raise AdapterError("tenant_not_found")
        if ready and site.state in ("provisioning", "failed"):
            raise AdapterError("site_not_ready")
        return site

    # ------------------------------------------------------------------ idempotency (ADR-0041)
    def _acquire(
        self,
        tenant: str,
        op: str,
        inp: dict[str, Any],
        op_id: str,
        *,
        lock: bool = False,
        pending: dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> tuple[str, Any]:
        """Reserve (tenant, op, key) for this input before any effect, in the database, atomically.

        Returns ("acquired", None), ("replay", stored outcome) or ("in_progress", the pending outcome of the running
        operation); a different input raises idempotency_conflict, a held site lock raises concurrent_change. A lock or
        lease left behind by a dead worker is recovered once (recover_interrupted) before giving up."""
        for attempt in (0, 1):
            status, info = self.store.acquire_operation(
                tenant, op, inp["idempotencyKey"], sha(inp), op_id, pending or {}, meta or {},
                lock=lock, lease_seconds=self.lease_seconds,
            )
            stale = status == "locked" or (status == "in_progress" and info["expired"])
            if stale and attempt == 0 and self.recover_interrupted():
                continue
            break
        if status == "conflict":
            raise AdapterError("idempotency_conflict", stage="acquire")
        if status == "locked":
            raise AdapterError("concurrent_change", stage="acquire", retry_after_ms=1000)
        if status == "in_progress":
            if op not in ("apply", "rollback"):  # the contract defines the in_progress outcome for apply and rollback only
                raise AdapterError("concurrent_change", stage="acquire", retry_after_ms=1000)
            return "in_progress", self._canonical_outcome(copy.deepcopy(info["outcome"]))
        if status == "replay":
            return status, self._canonical_outcome(copy.deepcopy(info))
        return status, (copy.deepcopy(info) if info is not None else None)

    def recover_interrupted(self) -> int:
        """Close operations whose worker died (lease expired): apply and rollback end as recovery_required with the site
        blocked and unlocked for a human (ADR-0028, never a second blind run); other operations are released to retry.
        Safe to call from every worker at any time: each operation is closed once (compare and set)."""
        closed = 0
        recovered: set[str] = set()
        for rec in self.store.expired_operations():
            try:
                if rec["operation"] in ("apply", "rollback"):
                    err = AdapterError("recovery_required", stage="execute").to_error()
                    pend = rec["pending"]
                    eid = _new_event_id()
                    final = {
                        **pend,
                        "status": "recovery_required",
                        "stages": [{"stage": "acquire", "status": "done"}, {"stage": "execute", "status": "failed"}],
                        "steps": [{"seq": st["seq"], "status": "failed"} for st in pend.get("steps", [])],
                        "site": {**pend["site"], "state": "recovery_required", "lockedBy": None},
                        "error": err,
                        "eventIds": [eid],
                    }
                    with self.store.transaction():
                        if not self.store.recover_operation(rec, final):
                            continue
                        self.store.append_event(
                            eid,
                            "blueprint.apply_failed",
                            {"change_id": pend["artifactId"], "revision": rec["meta"].get("revision"), "error_code": "recovery_required"},
                            rec["tenant"],
                        )
                    recovered.add(rec["tenant"])
                else:
                    if not self.store.recover_operation(rec, None):
                        continue
                closed += 1
            except Exception:  # a recovery that cannot run now must not break the caller; it is retried next time
                continue
        # BPL-033: the copy mirrors the store. A recovery changed a site, or a worker died or failed after its store commit
        # and before its copy write: bring every copy that disagrees back in line with the store.
        if self.frappe_backend is not None:
            try:
                tenants = self.store.site_tenants()
            except Exception:
                tenants = []
            for tenant in tenants:
                self._repair_state_copy(tenant, rotate=tenant in recovered)
        return closed

    def _release_on_error(self, tenant: str, op: str, inp: dict[str, Any], op_id: str) -> None:
        self.store.idem_release(tenant, op, inp["idempotencyKey"], op_id)

    def _complete_or_refuse(self, tenant: str, op: str, inp: dict[str, Any], op_id: str, result: dict[str, Any]) -> None:
        """Store the outcome under our reservation, inside the caller's transaction. When the reservation is gone (our
        lease was recovered and the key released), raise so the transaction rolls back: nothing is committed and the
        caller is not told the operation is done. A retry with the same key is a correct first run."""
        if not self.store.idem_complete(tenant, op, inp["idempotencyKey"], op_id, result):
            raise AdapterError("concurrent_change", stage="finalize", retry_after_ms=1000)

    def _lost_lease_outcome(self, tenant: str, operation: str, inp: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """This worker lost its lease: it stops and writes nothing. Close the operation if no one has (recovery is compare
        and set) and return the stored outcome. An apply or rollback ends recovery_required with the site blocked for a
        human; the operation record exists, so this is ok: true (contract 5.6.1)."""
        self.recover_interrupted()
        found = self.store.idem_status(tenant, operation, inp["idempotencyKey"])
        if found is None:
            raise AdapterError("concurrent_change", stage="execute", retry_after_ms=1000)
        return self._canonical_outcome(copy.deepcopy(found[1])), True

    # ------------------------------------------------------------------ simple operations
    def _op_capabilities(self, context, inp, site, audit):
        kinds = [{"kind": k, "support": v} for k, v in sorted(STEP_KINDS.items())]
        return (
            {
                "adapterId": ADAPTER_ID,
                "adapterVersion": ADAPTER_VERSION,
                "contractVersions": list(CONTRACT_VERSIONS),
                "artifactSchemaVersions": list(ARTIFACT_SCHEMA_VERSIONS),
                "versionSets": list(VERSION_SETS),
                "stepKinds": kinds,
                "limits": {
                    "maxRequestBytes": MAX_REQUEST_BYTES,
                    "maxStepsPerArtifact": MAX_STEPS,
                    "maxMembersPerSync": MAX_MEMBERS,
                    "planTokenTtlSeconds": PLAN_TOKEN_TTL,
                },
                "exportedProperties": copy.deepcopy(EXPORTED),
                "idempotencyRetentionSeconds": 30 * 86400,
                "features": {"signatureVerification": False, "previewPredictsExport": True},
            },
            False,
        )

    def _op_provision_site(self, context, inp, site, audit):
        tenant = context["tenantId"]
        if tenant == "platform":
            raise AdapterError("invalid_request", {"fields": ["/context/tenantId"]})
        if inp["engineTarget"]["adapter"] not in ACCEPTED_ADAPTER_IDS or inp["engineTarget"]["versionSet"] not in VERSION_SETS:
            raise AdapterError("unsupported_engine_target")
        # ADR-0086: a site always holds the canonical id; the legacy `frappe` input id is never stored or echoed back.
        stored_inp = {**inp, "engineTarget": {**inp["engineTarget"], "adapter": ADAPTER_ID}}
        op_id = self._new_id("op")
        status, stored = self._acquire(tenant, "provision_site", inp, op_id)
        if status == "replay":
            return stored, True
        try:
            site = self._canonical_site(self.store.get_site(tenant))  # re-read now that the key is ours
            if site is not None:
                same = all(
                    getattr(site, attr) == val
                    for attr, val in (
                        ("engine_target", stored_inp["engineTarget"]),
                        ("blueprint_id", inp["blueprintId"]),
                        ("site_class", inp["siteClass"]),
                        ("country_pack", inp["countryPack"]),
                    )
                )
                if not same:
                    raise AdapterError("site_exists_different_target")
                result = site.status()
                self._complete_or_refuse(tenant, "provision_site", inp, op_id, result)
                return result, False

            candidate = SiteRecord(tenant, stored_inp)
            if self.frappe_backend is not None:
                self.frappe_backend.provision_tenant_site(tenant, stored_inp, self._site_snapshot(candidate))
            with self.store.transaction():
                site = self.store.create_site(tenant, stored_inp)
                result = site.status()
                self._complete_or_refuse(tenant, "provision_site", inp, op_id, result)
            return result, False
        except BaseException:
            self._release_on_error(tenant, "provision_site", inp, op_id)
            raise

    def _op_site_status(self, context, inp, site, audit):
        return self._need_site(site, ready=False).status(), False

    def _op_health(self, context, inp, site, audit):
        if context["tenantId"] == "platform":
            if self.frappe_backend is not None:
                checks = self.frappe_backend.check_health("platform")
            else:
                checks = [{"name": "database", "status": "ok"}, {"name": "workers", "status": "ok"}]
        else:
            site = self._need_site(site, ready=False)
            if self.frappe_backend is not None:
                checks = self.frappe_backend.check_health(site.tenant_id, site.state)
            else:
                checks = [
                    {"name": "database", "status": "ok"},
                    {"name": "site_lock", "status": "ok"},
                    {"name": "recovery", "status": "down" if site.state == "recovery_required" else "ok"},
                ]
        order = {"ok": 0, "degraded": 1, "down": 2}
        status = max((c["status"] for c in checks), key=lambda s: order[s])
        return {"status": status, "adapterVersion": ADAPTER_VERSION, "checks": checks}, False

    def _op_export_config(self, context, inp, site, audit):
        site = self._need_site(site)
        doc = self._export(site)
        return {"exportHash": sha(doc), "export": doc, "retained": self._retained(site)}, False

    def _retained(self, site: SiteRecord) -> list[dict[str, Any]]:
        return [{"pointer": p, "state": r["state"]} for p, r in sorted(site.retained.items())]

    def _export(self, site: SiteRecord, config: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = site.config if config is None else config
        sections: dict[str, Any] = {"settings": {}}
        for name in SETTINGS:
            if name in cfg["settings"]:
                key = "settings_intl" if name == "i18n" else "settings_" + name
                sections["settings"][name] = _project(key, cfg["settings"][name])
        for kind, section in SECTION_OF.items():
            sections[section] = sorted((_project(kind, e) for e in cfg[section]), key=lambda e: e["id"])
        rev = site.applied["revision"] if site.applied else None
        return {
            "exportSchema": "0.1.0",
            "engineTarget": copy.deepcopy(site.engine_target),
            "blueprintId": site.blueprint_id,
            "revision": copy.deepcopy(rev),
            "sections": sections,
        }

    # ------------------------------------------------------------------ plan and preview
    def _plan_checks(self, site: SiteRecord, artifact: dict[str, Any]) -> None:
        if artifact["blueprint"]["id"] != site.blueprint_id:
            raise AdapterError("blueprint_mismatch")
        base = artifact["blueprint"]["base"]
        if base != (site.applied["revision"] if site.applied else None):
            raise AdapterError("base_revision_mismatch")

    def _evaluate(self, site: SiteRecord, artifact: dict[str, Any], forward: bool = True) -> dict[str, Any]:
        steps, additive, semantic = [], 0, 0
        # SEC-022 (ADR-0051 item 3): role grants may target entities this Blueprint has or adds in this artifact
        blueprint_entities = {e.get("id") for e in site.config.get("entities", []) if isinstance(e, dict)}
        blueprint_entities |= {s["subject"].get("id") for s in artifact["steps"] if s["kind"] == "entity.add"}
        own_cache: dict[str, bool] = {}

        def own_allowed(entity: str) -> bool:
            if entity not in own_cache:
                if self.frappe_backend is None:
                    # In-memory adapter: no engine exists, so the only document types are this Blueprint's own;
                    # grant_plan_reason already limits `entity` to unmapped, unprotected Blueprint entities.
                    own_cache[entity] = True
                else:
                    checker = getattr(self.frappe_backend, "can_grant_own_doctype", None)
                    own_cache[entity] = bool(checker(site.tenant_id, entity)) if callable(checker) else False
            return own_cache[entity]

        recorded_type_changes = site.config.get("_typeChangedPointers")
        type_changed_pointers: set[str] = (
            {p for p in recorded_type_changes if isinstance(p, str)}
            if isinstance(recorded_type_changes, list)
            else set()
        )
        for s in artifact["steps"]:
            if s["kind"] == "field.set_property" and (s.get("params") or {}).get("property") == "/type":
                type_changed_pointers.add(s["pointer"])
        no_write: frozenset[str] = frozenset()
        if self.frappe_backend is not None and self._production:
            # Eldon's lock (#674 item 9). BPL-050: the option kinds left it after their bench proof (they write on the engine)
            from change_engine.adapter.frappe_backend import ENGINE_NO_WRITE_KINDS

            no_write = ENGINE_NO_WRITE_KINDS
        # Eldon H1 on #837 (option b): the engine cannot put a restored option back at its former index without a later
        # reorder of its list; the compiler derives one for the restore in the inverse of a single removal since ADR-0196
        # (Eldon's option a), and an older artifact without it would apply on the engine and then never roll back, so it
        # never plans. Fails closed: an inverse whose steps cannot be read blocks too.
        unrollable: set[str] = set()
        inverse = artifact.get("inverse")
        if self.frappe_backend is not None and isinstance(inverse, dict) and inverse:
            from change_engine.adapter.frappe_backend import option_lists_without_reorder

            found = option_lists_without_reorder(inverse.get("steps"))
            unrollable = found if found is not None else {""}
            from change_engine.adapter.frappe_backend import field_subject_conflict, named_subject_conflict

            # slice 4 (#953 fix check, item 1): the stored inverse is held to the forward's one-id rule, so a rollback or
            # a compensation never acts on another report, workflow, role, location or entity than its step names
            inv_steps = inverse.get("steps")
            if not isinstance(inv_steps, list) or any(
                    not isinstance(s, dict) or named_subject_conflict(s) or field_subject_conflict(s) for s in inv_steps):
                unrollable = {""}
        unrollable_marked = False
        trial: SiteRecord | None = copy.deepcopy(site)  # the site as each reorder finds it (9.4 item 6)
        # BPL-033 fix round 2 (Eldon 18, 25 on #938): a default the engine would refuse, judged on each field as the
        # earlier steps leave it, and through the stored inverse (its rollback), read on the engine before any write.
        refusals = getattr(self.frappe_backend, "default_refusals", None) if self.frappe_backend is not None else None
        inverse_steps = inverse.get("steps") if isinstance(inverse, dict) else None
        bad_defaults: set[int] = (
            refusals(site.tenant_id, artifact["steps"], inverse_steps if isinstance(inverse_steps, list) else None)
            if callable(refusals) else set()
        )
        # BPL-033 slice 5 B: a field order a person set on the engine, or one this adapter cannot write without moving a
        # field it did not place, read on the engine before any write. #985 item 27: the stored inverse's reorders too, on
        # the order the forward would leave, so a change whose undo could not place the fields never plans
        order_refusals = getattr(self.frappe_backend, "field_order_refusals", None) if self.frappe_backend is not None else None
        inv_list = inverse_steps if isinstance(inverse_steps, list) else []
        bad_orders: dict[int, str] = (
            dict(order_refusals(site.tenant_id, artifact["steps"], inv_list))
            if callable(order_refusals) and any(isinstance(s, dict) and s.get("kind") == "field.reorder"
                                                for s in [*artifact["steps"], *inv_list]) else {}
        )
        # BPL-050 L1, L3: every option step read on the engine as the earlier steps leave its list, and the stored inverse
        # on the lists the forward leaves, so a plan never approves an option step that apply or its undo refuses
        option_reads = getattr(self.frappe_backend, "option_refusals", None) if self.frappe_backend is not None else None
        bad_options: dict[int, str] = (
            dict(option_reads(site.tenant_id, artifact["steps"], inv_list))
            if callable(option_reads) and self._engine_runs("option.add") and any(
                isinstance(s, dict) and str(s.get("kind")).startswith("option.") for s in [*artifact["steps"], *inv_list])
            else {}
        )
        unpaired = self._unpaired_reorders(artifact) if forward else set()
        # BPL-050: on the engine, for a production adapter, a new field on a type the record holds comes with the reorder
        # of that type (the compiler derives it since schema 0.2.0), in every artifact schema this adapter takes
        unplaced = (self._unplaced_field_adds(site, artifact["steps"])
                    if self.frappe_backend is not None and self._production else set())
        # BPL-050 fix round 2 (contract 9.4 items 1, 2 and 6): in an artifact with an order step (a field reorder or an
        # option step, forward or inverse), steps out of the contract's phase order never plan, the forward's nor (on
        # apply) the stored inverse's: a reorder runs after the additions and before the removals
        ordered = any(
            isinstance(s, dict) and (s.get("kind") == "field.reorder" or str(s.get("kind")).startswith("option."))
            for s in [*artifact["steps"], *inv_list])
        out_of_order = self._out_of_phase(artifact["steps"]) if ordered else set()
        inverse_out_of_order = bool(forward and ordered and self._out_of_phase(inv_list))
        for index, step in enumerate(artifact["steps"]):
            disp, reason, ddl = self._judge(site, step, blueprint_entities, own_allowed, type_changed_pointers)
            if index in bad_defaults and disp in ("ok", "gated"):
                disp, reason = "blocked", "unsupported_value_type"
            if index in bad_options and disp in ("ok", "gated"):
                disp, reason = "blocked", bad_options[index]
            if (index in unpaired or index in out_of_order or index in unplaced) and disp in ("ok", "gated"):
                disp, reason = "blocked", "definition_conflict"
            if index in bad_orders and disp in ("ok", "gated"):
                # #985 item 15: the refusal's own plan reason (`subject_missing`, `protected_subject`), else a conflict;
                # BPL-050 fix round 1: an `order` that does not list the active keys is a conflict first (contract 9.4 item 6)
                disp, reason = "blocked", (bad_orders[index] if bad_orders[index] in ("subject_missing", "protected_subject")
                                           and self._order_is_active(trial, step) else "definition_conflict")
            if step["kind"].endswith(".reorder") and disp in ("ok", "gated") and not self._order_is_active(trial, step):
                disp, reason = "blocked", "definition_conflict"
            # Eldon F4 on ERP-046, BPL-050: `_exec` keys options by `value`, so the in-memory adapter runs an option step
            # (and its `order` check above); on the engine the option kinds and `field.reorder` have their writes. The
            # check below refuses whatever the backend does not run, so a real site never reports `applied`.
            # Eldon F4, fix round 2: on the engine a kind the backend does not run never plans, so it cannot report
            # `applied`.
            if self.frappe_backend is not None and disp in ("ok", "gated") and not self._engine_runs(step["kind"]):
                disp, reason = "unsupported", "unsupported_step_kind"
            # Eldon's lock (#674 item 9): outside dev and test a kind with no engine write never plans on the engine,
            # whatever the backend says. Keyed on this adapter's own environment, so a test double cannot widen it.
            if disp in ("ok", "gated") and step["kind"] in no_write:
                disp, reason = "unsupported", "unsupported_step_kind"
            if unrollable and disp in ("ok", "gated") and step["kind"].startswith("option.") and (
                (step["pointer"] if step["kind"] == "option.reorder" else step["pointer"].rsplit("/", 1)[0]) in unrollable
            ):
                disp, reason, unrollable_marked = "blocked", "definition_conflict", True
            if trial is not None:
                try:
                    self._exec(trial, step, persist_storage=False)
                except Exception:  # noqa: BLE001 - the trial no longer models the site: later reorders fail closed
                    trial = None
                    # Eldon F4: execute runs this same code after the engine step, so it would fail there and leave
                    # the site compensated or recovery_required; refuse it at plan instead.
                    if disp in ("ok", "gated"):
                        disp, reason = "blocked", "definition_conflict"
            if ddl == "additive":
                additive += 1
            elif ddl == "semantic":
                semantic += 1
            entry: dict[str, Any] = {"seq": step["seq"], "disposition": disp, "ddlImpact": ddl}
            if reason:
                entry["reasonCode"] = reason
            steps.append(entry)
        whole_refused = False
        if self.frappe_backend is not None and forward:
            self._refuse_aliases(site, artifact["steps"], steps, trial)
            self._refuse_column_aliases(site, artifact["steps"], steps, trial)
            self._refuse_flow_pairs(site, artifact["steps"], steps, trial)
            self._refuse_flow_gaps(site, artifact["steps"], steps, trial)
            self._refuse_unenforced(site, artifact["steps"], steps, trial)
            whole_refused = self._refuse_loose_inverse(site, artifact, steps)
        if inverse_out_of_order:
            whole_refused = True  # an empty forward is refused too
            if steps and steps[0]["disposition"] in ("ok", "gated"):
                steps[0] = {**steps[0], "disposition": "blocked", "reasonCode": "definition_conflict"}
        if unrollable and not unrollable_marked and steps and steps[0]["disposition"] in ("ok", "gated"):
            # no forward option step of that list to name: block the first step, so the forward never plans (fail closed)
            steps[0] = {**steps[0], "disposition": "blocked", "reasonCode": "definition_conflict"}
        if site.state == "recovery_required":
            steps = [
                {
                    "seq": s["seq"],
                    "disposition": "blocked",
                    "ddlImpact": s["ddlImpact"],
                    "reasonCode": "recovery_required",
                }
                for s in steps
            ]
        kinds = {s["disposition"] for s in steps}
        verdict = (
            "rejected"
            if kinds & {"blocked", "unsupported"} or whole_refused
            else "needs_gate_approval"
            if "gated" in kinds
            else "auto_approved"
        )
        return {
            "steps": steps,
            "verdict": verdict,
            "storage": {"additive": additive, "semantic": semantic, "statementCount": additive + semantic},
        }

    @staticmethod
    def _out_of_phase(steps: Any) -> set[int]:
        """BPL-050 fix round 2: the indices of the steps that leave the contract's order (9.4 items 1 and 2, schema
        x-validator-rules): `seq` other than its place (1..n), a `phase` other than its kind's (`STEP_PHASES_V1`, so a
        false number does not pass when no schema validator runs), or a phase below an earlier step's. A kind outside the
        table is left to the kind checks. Steps that cannot be read are judged elsewhere."""
        if not isinstance(steps, list):
            return set()
        bad, highest = set(), 0
        for i, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            phase = STEP_PHASES_V1.get(step.get("kind")) if isinstance(step.get("kind"), str) else None
            if step.get("seq") != i + 1:
                bad.add(i)
            if phase is None:
                continue
            if step.get("phase") != phase or phase < highest:
                bad.add(i)
            highest = max(highest, phase)
        return bad

    @staticmethod
    def _unplaced_field_adds(site: SiteRecord, steps: Any) -> set[int]:
        """BPL-050: the indices of the `field.add` steps that add a new field to a type the record already holds without a
        `field.reorder` of that type in the same steps (the compiler derives one for every add since schema 0.2.0). A
        restore (the record retains the field) and a field of a type this artifact adds are not judged here."""
        if not isinstance(steps, list):
            return set()
        held = {e.get("id") for e in site.config.get("entities", []) if isinstance(e, dict)}
        placed = {_segs(s["pointer"])[1] for s in steps if isinstance(s, dict) and s.get("kind") == "field.reorder"
                  and isinstance(s.get("pointer"), str) and _segs(s["pointer"])[0::2] == ["entities", "fields"]}
        bad = set()
        for i, step in enumerate(steps):
            if not isinstance(step, dict) or step.get("kind") != "field.add" or not isinstance(step.get("pointer"), str):
                continue
            segs = _segs(step["pointer"])
            if (len(segs) == 4 and segs[0] == "entities" and segs[1] in held and segs[1] not in placed
                    and step["pointer"] not in site.retained):
                bad.add(i)
        return bad

    def _unpaired_reorders(self, artifact: dict[str, Any]) -> set[int]:
        """BPL-050 (#348 re-review, fix round 1): the forward steps to block because a reorder has no partner. A
        compensation undoes each executed forward step with the inverse step at the same pointer (`_undo_for`); the
        compiler derives a reorder for a collection in both directions or in neither (compiled-artifact
        x-validator-rules), and turns a reorder op into a reorder step in both directions:
        - a forward derived reorder, and on the engine any forward reorder, with no inverse reorder of the same kind at
          its pointer is blocked itself (its undo has no step to pair with). The in-memory adapter (no engine, no real
          site) keeps the derived rule only;
        - on the engine, an inverse option reorder (derived or not) with no forward reorder at its pointer (a
          compensation pairs undo steps by pointer, so the engine's order would not come back): the first forward step on
          that list is blocked, else step 0.
        On the engine, a change from a base with no inverse at all (`null`; the schema validator, when present, refuses
        it first) leaves every forward reorder without a partner, so each is blocked; an initial build is not judged here.
        An inverse whose steps cannot be read is judged by the other inverse checks, not here."""
        inverse = artifact.get("inverse")
        fwd, inv = artifact.get("steps"), inverse.get("steps") if isinstance(inverse, dict) else None
        engine = self.frappe_backend is not None
        blueprint = artifact.get("blueprint")
        if (engine and inverse is None and isinstance(fwd, list) and isinstance(blueprint, dict)
                and blueprint.get("base") is not None):
            return {i for i, s in enumerate(fwd) if isinstance(s, dict) and s.get("kind") in ("field.reorder", "option.reorder")}
        if not isinstance(fwd, list) or not isinstance(inv, list) or not all(isinstance(s, dict) for s in [*fwd, *inv]):
            return set()

        def reorders(steps: list[dict[str, Any]]) -> set[tuple[Any, Any]]:
            return {(s.get("kind"), s.get("pointer")) for s in steps if s.get("kind") in ("field.reorder", "option.reorder")}

        held_back, held_fwd = reorders(inv), reorders(fwd)
        blocked = {i for i, s in enumerate(fwd) if s.get("kind") in ("field.reorder", "option.reorder")
                   and (s.get("derivedFrom") or engine) and (s.get("kind"), s.get("pointer")) not in held_back}
        if engine:
            for kind, pointer in sorted(held_back - held_fwd, key=str):
                if kind != "option.reorder":
                    continue  # the option case is the one shown to misplace a restore (BPL-050 test)
                under = str(pointer) + "/"
                blocked.add(next((i for i, s in enumerate(fwd) if str(s.get("pointer") or "").startswith(under)), 0))
        return blocked

    def _refuse_unenforced(self, site: SiteRecord, art_steps: list[dict[str, Any]], steps: list[dict[str, Any]],
                           trial: SiteRecord | None) -> None:
        """BPL-033 slice C (Q-961 option 1, both founders 2026-12-24): on
        a forward run (plan, preview, and the apply's own plan check before readiness and before any write; never a
        rollback or a compensation, which put back what the record held before) block, as `unsupported_value_type`, an
        access rule nothing enforces. A `field.add` or `entity.add` is judged on the site as the whole artifact leaves it
        (`trial`): blocked when a role outside the field's `visibleToRoles` would read the field. A `role.upsert` is
        judged on its own definition (fix round 2: not on the role the artifact ends with, so a step that drops a hide a
        later step puts back is judged as written), against the end state's entities and against the role as the site
        held it before the plan. It is blocked when it opens a gap the site did not have (one the site already had does
        not block it, so a site from before this slice is not stuck), or when it gives the role its first real read of
        such a field or a wider one: `read_widens` on the definition, and the backend's `role_gives_first_read` on the
        engine's rules for a field that is not of a child entity. That question reads the engine as it is before the
        plan; what an earlier step of the same plan adds is taken as already there (`_gives_first_read`: fix round 2,
        M1 and Low 4). With no trial the verdict is already rejected. Not asked again in the backend's `check_ready`: it
        is not given the Blueprint's roles; this check runs inside the apply before readiness and before any write."""
        from change_engine.adapter.frappe_backend import read_widens, visibility_gaps

        before = visibility_gaps(site.config)
        after = visibility_gaps(trial.config) if trial is not None else set()
        held_roles = {r.get("id"): r for r in site.config.get("roles") or [] if isinstance(r, dict)}
        end_ents = [e for e in (trial.config.get("entities") or [] if trial is not None else []) if isinstance(e, dict)]
        ents = [e for e in site.config.get("entities") or [] if isinstance(e, dict)] + end_ents
        children = {e.get("id") for e in ents if e.get("kind") == "child"} | {
            r.get("target") for e in ents for r in e.get("relations") or [] if isinstance(r, dict)
            and r.get("kind") == "child_table"}  # read through a holder: judged by `read_widens` only
        added: set[tuple[str, str]] = set()  # (engine type, engine field name) an earlier step of this artifact adds
        new_types: set[str] = set()  # engine types an earlier `entity.add` names
        for index, step in enumerate(art_steps):
            segs, kind = _segs(step["pointer"]), step["kind"]
            params = step.get("params") if isinstance(step.get("params"), dict) else {}
            defn = params.get("definition")
            if steps[index]["disposition"] in ("ok", "gated"):
                if kind == "field.add" and len(segs) > 3:
                    gap = any((e, f) == (segs[1], segs[3]) for _, e, f in after)
                elif kind == "entity.add" and len(segs) > 1:
                    gap = any(e == segs[1] for _, e, _ in after)
                elif kind == "role.upsert" and len(segs) > 1:
                    mine = {g for g in (visibility_gaps({"entities": end_ents, "roles": [defn]}) if isinstance(defn, dict)
                                        else after) if g[0] == segs[1]}
                    gap = bool(mine - before) or (bool(mine) and (
                        read_widens(held_roles.get(segs[1]), defn, {"entities": ents}, {e for _, e, _ in mine})
                        or self._gives_first_read(site, segs[1], defn, {(e, f) for _, e, f in mine if e not in children},
                                                  added, new_types)))
                elif kind == "report.upsert" and len(segs) > 1:
                    # Q-961 option 1: nothing applies a report's filters (`_deploy_report` writes none), so a report
                    # that opens without them would show more rows than asked. A site from before this rule is not
                    # stuck: a definition equal to the one it holds (live or put aside) but for its labels opens nothing
                    # new (M2 of the first read of #1222: other readers, columns or entity with the same filters do).
                    filters = defn.get("filters") if isinstance(defn, dict) else None
                    held = site.retained.get(step["pointer"], {}).get("definition") \
                        if step["pointer"] in site.retained else self._live(site).get(step["pointer"])
                    gap = bool(filters) and not (isinstance(held, dict) and isinstance(defn, dict) and all(
                        held.get(k) == defn.get(k) for k in set(held) | set(defn) if k != "labels"))
                else:
                    gap = False
                if gap:
                    steps[index] = {**steps[index], "disposition": "blocked", "reasonCode": "unsupported_value_type"}
            # keyed by the names the engine gives them (fix round 2): `later_` and `later` are one field there, and
            # `widget_` and `widget` one type, so an earlier step under another spelling still counts
            if kind in ("field.add", "relation.add") and len(segs) > 3:
                added.add((entity_to_doctype(segs[1]), _sanitize_custom_fieldname(segs[3])))
            elif kind == "entity.add" and len(segs) > 1:
                new_types.add(entity_to_doctype(segs[1]))
                for key in ("fields", "relations"):
                    items = defn.get(key) if isinstance(defn, dict) and isinstance(defn.get(key), list) else []
                    added |= {(entity_to_doctype(segs[1]), _sanitize_custom_fieldname(str(x.get("id"))))
                              for x in items if isinstance(x, dict)}

    @staticmethod
    def _quarantined_rules(site: SiteRecord, art_steps: list[dict[str, Any]] = (),
                           with_retained: bool = True) -> list[tuple[str, str, set[str]]]:
        """N4 of #1118: (entity id, field id, the role ids its `visibleToRoles` lists) for each field with a rule that is
        quarantined: put aside on the site (`retained`, the field alone or its whole entity; left out with
        `with_retained=False`), or quarantined by a step of this artifact (read from the site's record, else the step's
        definition). Its column stays on the engine."""
        found: list[tuple[str, str, set[str]]] = []

        def add(eid: str, fld: Any) -> None:
            vis = fld.get("visibleToRoles") if isinstance(fld, dict) else None
            if vis and isinstance(fld.get("id"), str):
                found.append((eid, fld["id"], {r for r in vis if isinstance(r, str)} if isinstance(vis, list) else set()))

        def add_all(segs: list[str], defn: Any) -> None:
            if len(segs) == 4 and segs[0] == "entities" and segs[2] == "fields":
                add(segs[1], defn)
            elif len(segs) == 2 and segs[0] == "entities" and isinstance(defn, dict):
                for fld in defn.get("fields") if isinstance(defn.get("fields"), list) else []:
                    add(segs[1], fld)

        for pointer, held in site.retained.items() if with_retained else ():
            if isinstance(held, dict) and held.get("state") == "quarantined":
                add_all(_segs(pointer), held.get("definition"))
        for step in art_steps:
            if step.get("kind") in ("field.quarantine", "entity.quarantine"):
                segs = _segs(step.get("pointer") or "")
                defn = _walk(site.config, segs)
                if defn is _MISSING:
                    defn = (step.get("params") or {}).get("definition") if isinstance(step.get("params"), dict) else None
                add_all(segs, defn)
        return found

    @staticmethod
    def _engine_role_step(site: SiteRecord, step: dict[str, Any], rules: list[tuple[str, str, set[str]]]) -> dict[str, Any]:
        """N4 of #1118: the `role.upsert` the engine is given: each grant also hides every quarantined field with a rule
        (`_quarantined_rules`) on the same engine type that the role is not listed for, so a ruled column the engine keeps
        is never read by a role kept from it, also once the Blueprint drops the hide with the field (BP-REF-001 asks it
        to). A grant with no `hiddenFields` (or an empty value) counts as hiding nothing; any other value that is not a
        list is left as it is (the engine backend withholds such a grant). The hides added are named in
        `_quarantinedHides`, so the backend drops one whose field the type no longer holds (nothing to read; an unplaced
        hide would withhold the grant). The record keeps the role as written. Any other step, or nothing to add: the
        step itself. Used for readiness, the forward write, a rollback (the same path) and a compensation."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        defn = params.get("definition")
        if step.get("kind") != "role.upsert" or not rules or not isinstance(defn, dict) \
                or not isinstance(defn.get("permissions"), list):
            return step
        perms, changed = [], False
        for perm in defn["permissions"]:
            hidden = perm.get("hiddenFields") or [] if isinstance(perm, dict) else None
            if isinstance(perm, dict) and isinstance(perm.get("entity"), str) and isinstance(hidden, list):
                own = entity_to_doctype(perm["entity"])
                extra = [f for e, f, allowed in rules if entity_to_doctype(e) == own and defn.get("id") not in allowed]
                extra = [f for f in dict.fromkeys(extra) if f not in hidden]
                if extra:
                    perm = {**perm, "hiddenFields": [*hidden, *extra], "_quarantinedHides": extra}
                    changed = True
            perms.append(perm)
        return {**step, "params": {**params, "definition": {**defn, "permissions": perms}}} if changed else step

    @staticmethod
    def _named_entities(step: dict[str, Any]) -> set[str]:
        """N1 of #1118: the entity ids a step names: its `/entities/<id>` pointer, and every `entity` or `target` string in
        its definition (a role's grants, a report's or a workflow's entity, a relation's target, inline ones included)."""
        segs = _segs(step.get("pointer") or "")
        out = {segs[1]} if len(segs) > 1 and segs[0] == "entities" else set()
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        todo, seen = [params.get("definition")], 0
        while todo and seen < 10_000:  # bounded: a definition is a tree of plain values
            node, seen = todo.pop(), seen + 1
            if isinstance(node, dict):
                out |= {v for k, v in node.items() if k in ("entity", "target") and isinstance(v, str) and v}
                todo.extend(node.values())
            elif isinstance(node, list):
                todo.extend(node)
        return out

    def _refuse_aliases(self, site: SiteRecord, art_steps: list[dict[str, Any]], steps: list[dict[str, Any]],
                        trial: SiteRecord | None) -> None:
        """N1 of #1118: on a forward run (with `_refuse_unenforced`), block as `definition_conflict` each step that names an
        entity id whose engine type (`entity_to_doctype`) another id also names (`widget` and `widget_`, `customer_` and
        `customer`): the engine holds one type for both, so a rule on one id would be judged without the grants on the
        other. The ids are the site's entities, held or put aside (`retained`), the entities the artifact leaves, and the
        ids its steps name. A pair the site already holds both of is not refused here (an older site is never stuck on
        it, and can quarantine one of the two; `visibility_gaps` matches its grants by the engine's type). The same id
        twice is no pair."""
        def entity_ids(rec: SiteRecord | None) -> set[str]:
            if rec is None:
                return set()
            out = {e["id"] for e in rec.config.get("entities") or [] if isinstance(e, dict) and isinstance(e.get("id"), str)}
            return out | {segs[1] for segs in map(_segs, rec.retained) if len(segs) == 2 and segs[0] == "entities"}

        held = entity_ids(site)
        named = [self._named_entities(step) for step in art_steps]
        by_type: dict[str, set[str]] = {}
        for eid in held | entity_ids(trial) | set().union(*named):
            by_type.setdefault(entity_to_doctype(eid), set()).add(eid)
        for index, step in enumerate(art_steps):
            if steps[index]["disposition"] not in ("ok", "gated"):
                continue
            if any(x not in held or y not in held for x in named[index] for y in by_type[entity_to_doctype(x)] - {x}):
                steps[index] = {**steps[index], "disposition": "blocked", "reasonCode": "definition_conflict"}

    def _refuse_loose_inverse(self, site: SiteRecord, artifact: dict[str, Any], steps: list[dict[str, Any]]) -> bool:
        """Held point 2 of BPL-033: the stored inverse travels in the artifact and may be made or changed by hand; a
        rollback and a compensation run it without the forward refusals. So, on a forward run, it is judged here on
        copies of the record, before any write, when every step plans: what it leaves (a rollback: every inverse step in
        order on what the forward leaves; a compensation of a run stopped after any step k: steps k..1 undone with the
        inverse step `_undo_for` picks, the record's put-aside definition first) and every state on the way may give no
        access the record before the forward did not (`_wider`), except what the forward itself gave at that point. A
        forward with such an inverse does not plan (`definition_conflict`, on the step whose undo widens, else the
        first). The artifact id is the hash of the whole artifact, inverse included, so a rollback runs only the inverse
        judged here (contract 9.1). Where it ends, see `_ends_wider`; how it is counted, see `_inverse_widens`.

        H2 of Eldon's review of #1171: an inverse with no steps is judged too (a rollback that runs nothing leaves what the
        forward widened), and so is a forward with no stored inverse on a site that holds anything (no rollback, contract
        5.7 `no_inverse`; its compensation undoes each step its own way, 5.6.2). True when the plan has no step to refuse
        (an empty forward whose inverse would widen): the caller rejects the whole plan."""
        inverse = artifact.get("inverse")
        if any(s["disposition"] not in ("ok", "gated") for s in steps):
            return False
        if isinstance(inverse, dict) and inverse:
            bad = self._inverse_widens(site, artifact["steps"], inverse) if isinstance(inverse.get("steps"), list) else 0
        elif self._held(site):
            bad = self._inverse_widens(site, artifact["steps"], None)
        else:
            return False
        if bad is None:
            return False
        if steps:
            steps[bad] = {**steps[bad], "disposition": "blocked", "reasonCode": "definition_conflict"}
            return False
        return True

    # Fix round 1 of #1171: the section a step's pointer must name, by the kind's first word (`_split`).
    _PART_SECTIONS = {"component": "components", "location": "locations", "entity": "entities", "field": "entities",
                      "relation": "entities", "option": "entities", "binding": "entities", "role": "roles",
                      "workflow": "workflows", "approval": "approvals", "report": "reports"}
    _ADDS = (".add", ".upsert", ".enable")
    _FLOW_SLOT = "/workflows/@"  # `_wider` names the one workflow the engine keeps active on a type as this + the type

    @staticmethod
    def _step_readable(step: Any) -> bool:
        """L1 of review 6552261300 on #1171: a step the check can read at all (kind and pointer names, params an object)."""
        return (isinstance(step, dict) and isinstance(step.get("kind"), str) and isinstance(step.get("pointer"), str)
                and isinstance(step.get("params"), dict))

    def _inverse_widens(self, site: SiteRecord, fwd_steps: list[dict[str, Any]], inverse: dict[str, Any] | None) -> int | None:
        """Index of the forward step to refuse, or None. An inverse step that cannot run on the copy gives nothing (the
        run would stop there). A step the check cannot read or place (L1 of review 6552261300 on #1171: a list where a
        name belongs, a pointer outside the section its kind names) is refused here, at plan, never left to a retry.

        M2 of the same review: the judgement is that of walking whole copies of the record (the rollback, then the
        compensation stopped after each step k, with every state on the way judged by `_wider`; the test file of fix round 1
        keeps that walk and compares the two on random plans), but counted element by element. A step reads and changes
        one element of the record only (`_split`: a location, role, report, approval or component by its id, a setting by
        its document, a field or relation, an entity whose own definition or field list a step names, the workflows that
        share an engine type), and `_wider` judges each element on its own. So each element runs on a copy of itself
        alone (`_part`), each state of it is judged once and saved, and every walk reads what is saved, with the
        conditions that span elements (`_ends_wider`, `_stops_wider`, a state that was wider before the walk touched it)
        kept as counts. The copies and judgements grow with the number of steps, times the steps that touch one element.

        With no stored inverse (None) there is no rollback (`no_inverse`) and each compensation undo is the step's own
        (`_undo_for` without a counterpart). A rollback step refused by `_RestoreConflict` stops the rollback like any step
        that cannot run: the rollback's own plan refuses it before any write."""
        inv = inverse["steps"] if inverse is not None else []
        if not all(self._step_readable(s) for s in [*fwd_steps, *inv]):
            return 0
        split = self._split(site, [*fwd_steps, *inv])
        if split is None:
            return 0
        fkeys = [self._part_key(s, split) for s in fwd_steps]
        ikeys = [self._part_key(s, split) for s in inv]
        held = self._held(site)
        at_site: dict[Any, _Part] = {}

        def site_part(key: Any) -> _Part:
            if key not in at_site:
                at_site[key] = self._part(site, key, split)
            return at_site[key]

        def flags(key: Any, at: _Part, now: _Part) -> tuple[bool, bool, bool, bool]:
            """(wider than the site and than `at` in one place, wider than the site where the site held it, wider than
            the site, wider than `at`), for one element."""
            ws, wa = mine(key, self._wider(site_part(key), now)), mine(key, self._wider(at, now))
            return bool(ws & wa), bool(ws & held), bool(ws), bool(wa)

        part_of: dict[str, Any] = {}

        def mine(key: Any, wider: set[str]) -> set[str]:
            """The pointers of one element among those `_wider` names (each placed once per check)."""
            for p in wider - part_of.keys():
                part_of[p] = self._judged_part(p, split)
            return {p for p in wider if part_of[p] == key}

        selfw: dict[Any, set[str]] = {}  # what the site gives beyond itself (a role with two grants on one entity)
        for p in self._wider(site, site):
            selfw.setdefault(self._judged_part(p, split), set()).add(p)

        def site_flags(key: Any) -> tuple[bool, bool, bool, bool]:
            ws = selfw.get(key, set())
            return bool(ws), bool(ws & held), bool(ws), bool(ws)

        chain: dict[Any, list[_Part]] = {}  # per element, the site's copy, then one copy after each of its forward steps
        local: list[tuple[Any, int]] = []  # per forward step: its element, and its number among that element's steps
        for step, key in zip(fwd_steps, fkeys):
            states = chain.setdefault(key, [site_part(key)])
            nxt = _copy_part(states[-1])
            try:
                self._sim(nxt, step)
            except Exception:  # noqa: BLE001 - not reached at plan (its trial ran these steps); refused if it is
                return 0
            states.append(nxt)
            local.append((key, len(states) - 1))
        ends = {key: states[-1] for key, states in chain.items()}
        universe = set(chain) | set(selfw)

        def at_end(key: Any) -> _Part:
            return ends[key] if key in ends else site_part(key)

        start = {key: flags(key, ends[key], ends[key]) for key in chain}

        def first(key: Any) -> tuple[bool, bool, bool, bool]:
            return start[key] if key in start else site_flags(key)

        # the rollback (its plan judges each step first, so one that cannot run stops it)
        count = [sum(first(key)[i] for key in universe) for i in range(4)]
        now: dict[Any, _Part] = {}
        cur: dict[Any, tuple[bool, bool, bool, bool]] = {}
        ran_all = inverse is not None
        for step, key in zip(inv, ikeys):
            if key not in now:
                now[key] = copy.deepcopy(at_end(key))
            try:
                self._sim(now[key], step)
            except Exception:  # noqa: BLE001 - a step the record cannot run (`_RestoreConflict` included): the
                # rollback's own plan refuses it, nothing runs
                ran_all = False
                break
            new, old = flags(key, at_end(key), now[key]), cur.get(key) or first(key)
            cur[key] = new
            count = [c + n - o for c, n, o in zip(count, new, old)]
            if count[0]:
                return 0
        if ran_all and (count[1] or count[2] and count[3]):
            return 0

        # the compensations. Fix round 2 of #1171 (M2, many steps on one element): each state of an element is kept once,
        # by its content (`_content_key`); each undo of a kept state runs once, and each judgement of a kept state once.
        # The walks of one element pass the same states again and again, so the copies grow with the distinct states.
        fwd_by: dict[Any, list[dict[str, Any]]] = {}
        inv_by: dict[Any, list[dict[str, Any]]] = {}
        for step, key in zip(fwd_steps, fkeys):
            fwd_by.setdefault(key, []).append(step)
        for step, key in zip(inv, ikeys):
            inv_by.setdefault(key, []).append(step)  # `_undo_for` matches a step's own pointer: its own element
        ids: dict[Any, int] = {}
        kept: list[_Part] = []

        def keep(key: Any, part: _Part) -> int:
            # a put-aside entry is read only by an add, upsert or enable undo on its own pointer: the others do not count
            read = readable(key)
            aside = {p: part.retained[p] for p in sorted(read) if p in part.retained}
            content = (key, _content_key(part.config), _content_key(aside), _content_key(part._flow_slots_held))
            if content not in ids:
                ids[content] = len(kept)
                kept.append(part)  # never changed again: an undo runs on a copy
            return ids[content]

        readables: dict[Any, set[str]] = {}

        def readable(key: Any) -> set[str]:
            """The pointers whose put-aside entry an undo the walks of the element can take reads (`_exec`, and the
            definition the walk restores): an add, upsert or enable among the stored inverse steps a walk can reach
            (per (pointer, property), as many as the element has forward steps of it). None without a stored inverse."""
            if key not in readables:
                lists = queue(key) if inverse is not None else {}
                if lists is None:
                    cands = inv_by.get(key, [])
                else:
                    reach: dict[tuple[str, str | None], int] = {}
                    for step in fwd_by[key]:
                        klass = (step["pointer"], step["params"].get("property"))
                        reach[klass] = reach.get(klass, 0) + 1
                    cands = [c for klass, n in reach.items() for c in lists.get(klass, [])[:n]]
                readables[key] = {c["pointer"] for c in cands if c["kind"].endswith(self._ADDS)}
            return readables[key]

        undos: dict[tuple[Any, int], tuple[int, dict[str, Any]] | None] = {}  # (element, forward number) -> undo, if any
        queues: dict[Any, dict[tuple[str, str | None], list[dict[str, Any]]] | None] = {}
        runs: dict[tuple[int, int], int | None] = {}  # (state, undo) -> the state after it, or None if it cannot run
        wsite: dict[int, set[str]] = {}
        wstop: dict[tuple[int, int], set[str]] = {}

        def queue(key: Any) -> dict[tuple[str, str | None], list[dict[str, Any]]] | None:
            """The stored inverse steps of the element by (pointer, property), in order, each object once: `_undo_for`
            takes the first one not used. None (read with `_undo_for` itself) when a property is not a name."""
            if key not in queues:
                out: dict[tuple[str, str | None], list[dict[str, Any]]] | None = {}
                seen: set[int] = set()
                for cand in inv_by.get(key, []):
                    prop = cand["params"].get("property")
                    if prop is not None and not isinstance(prop, str):
                        out = None
                        break
                    if id(cand) not in seen:
                        seen.add(id(cand))
                        out.setdefault((cand["pointer"], prop), []).append(cand)
                if out is not None and any(s["params"].get("property") is not None
                                           and not isinstance(s["params"]["property"], str) for s in fwd_by[key]):
                    out = None
                queues[key] = out
            return queues[key]

        chain_ids = {key: [keep(key, s) for s in states] for key, states in chain.items()}

        def undo_of(key: Any, t: int, taken: dict[Any, int], used: set[int]) -> tuple[int, dict[str, Any]] | None:
            """The undo of the element's forward step t in a walk (an id for `runs`, and the step), or None: none."""
            step = fwd_by[key][t - 1]
            if inverse is None:
                if (key, t) not in undos:
                    try:
                        undos[(key, t)] = (id(step), self._undo_for({"step": step, "before": _MISSING}, None, set()))
                    except RuntimeError:
                        undos[(key, t)] = None
                return undos[(key, t)]
            lists = queue(key)
            if lists is None:
                try:
                    cand = self._undo_for({"step": step, "before": _MISSING}, {"steps": inv_by.get(key, [])}, used)
                except RuntimeError:
                    return None
                return id(cand), cand
            klass = (step["pointer"], step["params"].get("property"))
            n = taken.get(klass, 0)
            if n >= len(lists.get(klass, ())):
                return None
            taken[klass] = n + 1
            return id(lists[klass][n]), lists[klass][n]

        def run(key: Any, sid: int, token: int, undo: dict[str, Any]) -> int | None:
            if (sid, token) not in runs:
                state = _copy_part(kept[sid])
                put_aside = state.retained.get(undo["pointer"]) if undo["kind"].endswith(self._ADDS) else None
                if put_aside is not None:
                    undo = {**undo, "params": {**undo["params"], "definition": copy.deepcopy(put_aside["definition"])}}
                try:
                    self._sim(state, undo)
                    runs[(sid, token)] = keep(key, state)
                except Exception:  # noqa: BLE001 - not judged first: the engine may hold the undo already
                    runs[(sid, token)] = None
            return runs[(sid, token)]

        def site_wider(key: Any, sid: int) -> set[str]:
            if sid not in wsite:
                wsite[sid] = mine(key, self._wider(site_part(key), kept[sid]))
            return wsite[sid]

        def stop_wider(key: Any, at: int, sid: int) -> set[str]:
            if (at, sid) not in wstop:
                wstop[(at, sid)] = mine(key, self._wider(kept[at], kept[sid]))
            return wstop[(at, sid)]

        numbers: dict[tuple[str, str | None], int] = {}
        nodes: dict[int, frozenset[int]] = {}
        pointers: dict[int, dict[int, str]] = {}
        wider_nodes: dict[int, frozenset[int]] = {}

        def same_as_stop(key: Any, at: int, sid: int) -> bool:
            """For an entity: each pointer of the state wider than the site is there at the stop as well, a field with the
            same `visibleToRoles` and `readOnly`. `_wider` then finds none of them wider than the stop (a field is judged
            on those two only, anything else of an entity on being there), so nothing is wider than both in one place."""
            if key[0] != "entities":
                return False
            if sid in wider_nodes and at in nodes:
                return wider_nodes[sid] <= nodes[at]
            for x in (at, sid):
                if x not in nodes:  # each (pointer, what `_wider` reads of it) as a number, so the comparison is cheap
                    seen = {numbers.setdefault((p, repr((n.get("visibleToRoles"), n.get("readOnly")))
                                                if "/fields/" in p else None), len(numbers)): p
                            for p, n in self._live(kept[x]).items()}
                    nodes[x], pointers[x] = frozenset(seen), seen
            if sid not in wider_nodes:
                wider_nodes[sid] = frozenset(x for x in nodes[sid] if pointers[sid][x] in site_wider(key, sid))
            return wider_nodes[sid] <= nodes[at]

        def judged(key: Any, pair: tuple[int, int]) -> tuple[bool, bool, bool, bool]:
            """`flags` of a state of the walk (the stop, the state)."""
            ws, wa = site_wider(key, pair[1]), stop_wider(key, *pair)
            return bool(ws & wa), bool(ws & held), bool(ws), bool(wa)

        walks: dict[tuple[Any, int], tuple[list[str], list[tuple[int, int]]]] = {}

        def walk(key: Any, j: int) -> tuple[list[str], list[tuple[int, int]]]:
            """The element's own compensation once its first j steps ran: per undo `ok`, `refuse` or `stop`, and each
            state from the stop on, as (the stop, the state) for `judged`."""
            if (key, j) in walks:
                return walks[(key, j)]
            at = sid = chain_ids[key][j]
            taken: dict[Any, int] = {}
            used: set[int] = set()
            outs, pos = [], [(at, at)]
            for t in range(j, 0, -1):
                undo = undo_of(key, t, taken, used)
                if undo is None:  # no inverse step: the compensation stops there, recovery_required, as before
                    outs.append("stop")
                    break
                nxt = runs[(sid, undo[0])] if (sid, undo[0]) in runs else run(key, sid, *undo)
                if nxt is None:
                    # one that can give is refused; a removal that cannot run stops it there (or a report outside the
                    # record, the legacy report's own undo)
                    outs.append("refuse" if undo[1]["kind"].endswith((*self._ADDS, ".set_property")) else "stop")
                    break
                sid = nxt
                pos.append((at, sid))
                ws = wsite[sid] if sid in wsite else site_wider(key, sid)
                wider = bool(ws) and not same_as_stop(key, at, sid) and bool(ws & stop_wider(key, at, sid))
                outs.append("refuse" if wider else "ok")
                if wider:
                    break
            walks[(key, j)] = (outs, pos)
            return outs, pos

        step_no: dict[Any, int] = {}

        def stop_flags(key: Any) -> tuple[bool, bool, bool, bool]:
            j = step_no.get(key, 0)
            return judged(key, walk(key, j)[1][0]) if j else site_flags(key)

        def end_flags(key: Any) -> tuple[bool, ...]:
            j = step_no.get(key, 0)
            if not j:
                return site_flags(key)
            outs, pos = walk(key, j)
            # an element whose own walk ends early ends every walk that reaches it earlier: never read then
            return judged(key, pos[-1]) if len(outs) == j and outs[-1] == "ok" else (False, False, False, False)

        at_stop = [sum(stop_flags(key)[i] for key in universe) for i in range(4)]
        at_end_all = [sum(end_flags(key)[i] for key in universe) for i in range(4)]
        for last, (key_l, number) in enumerate(local):
            old_s, old_e = stop_flags(key_l), end_flags(key_l)
            step_no[key_l] = number
            at_stop = [c + n - o for c, n, o in zip(at_stop, stop_flags(key_l), old_s)]
            at_end_all = [c + n - o for c, n, o in zip(at_end_all, end_flags(key_l), old_e)]
            undone: dict[Any, int] = {}
            still = at_stop[0]  # elements wider than the site and than the stop in one place, not yet touched
            for index in range(last, -1, -1):
                key, t = local[index]
                outs, pos = walk(key, step_no[key])
                out = outs[step_no[key] - t]
                if out == "ok":
                    if key not in undone:
                        still -= stop_flags(key)[0]
                    undone[key] = step_no[key] - t + 1
                    if still:
                        return index
                    continue
                if out == "refuse":
                    return index
                # a stop: it may leave the forward's state, nothing wider than it while anything is wider than before
                wider_site, wider_stop = at_stop[2], at_stop[3]
                for k, done in undone.items():
                    o, n = judged(k, walk(k, step_no[k])[1][0]), judged(k, walk(k, step_no[k])[1][done])
                    wider_site, wider_stop = wider_site + n[2] - o[2], wider_stop + n[3] - o[3]
                if wider_site and wider_stop:
                    return index
                break
            else:
                if at_end_all[1] or at_end_all[2] and at_end_all[3]:
                    return last
        return None

    def _split(self, site: SiteRecord, all_steps: list[dict[str, Any]]) -> tuple[set[str] | None, Callable[[Any], Any]] | None:
        """For `_part_key`: the entities kept whole (a step names the entity itself or a list of it, or the site holds
        two of an id in it), and the workflow groups (ids and engine types linked by every definition the site or a step
        holds; a group shares the engine's active workflow per type). None, refused, for a step the check cannot place:
        a kind it does not know, a pointer outside the section its kind names, a setting under a section's name."""
        cfg = site.config
        if not isinstance(cfg.get("settings"), dict) or any(not isinstance(cfg.get(s), list) for s in _PART_LISTS):
            return None
        coarse: set[str] = set()
        parent: dict[Any, Any] = {}

        def find(x: Any) -> Any:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def link(wid: str, defn: Any) -> None:
            find(("w", wid))
            if isinstance(defn, dict):
                parent[find(("w", wid))] = find(("t", self._flow_type(defn)))

        seen: set[str] = set()
        for e in cfg["entities"]:
            key = _element_key(None, e)
            if key is None:
                continue
            if key in seen:
                coarse.add(key)
            seen.add(key)
            for part in ("fields", "relations"):
                ids = [_element_key(part, x) for x in e.get(part)] if isinstance(e.get(part), list) else None
                if part in e and (ids is None or len(ids) != len(set(ids))):
                    coarse.add(key)
        for e in cfg["workflows"]:
            if _element_key(None, e) is not None:
                link(_element_key(None, e), e)
        # Fix round 2 of #1171: a put-aside entry under an entity does not make it one part by itself. `_wider` never
        # reads one, and `_exec` reads it only for an add, upsert or enable on its own pointer: a step that makes the
        # entity one part itself unless it is a field or relation (that entry is then in the field's own part).
        for ptr, kept in site.retained.items():
            sg = _segs(ptr) if isinstance(ptr, str) else []
            if len(sg) == 2 and sg[0] == "workflows" and isinstance(kept, dict):
                link(sg[1], kept.get("definition"))

        def may_hold(eid: str, part: str) -> set[str] | None:
            """Every key the entity's field or relation list may hold in any walk: the site's, and each a step names or
            brings (pointer or definition). A put-aside one comes back only by an add on its own pointer, a step named
            here (with another key in its definition, `_moves` makes the record one part). None if one has no key."""
            out: set[Any] = set()
            for e in cfg["entities"]:
                if _element_key(None, e) == eid and isinstance(e.get(part), list):
                    out |= {_element_key(part, x) for x in e[part]}
            for s in all_steps:
                sg, defn = _segs(s["pointer"]), s["params"].get("definition") if s["kind"].endswith(self._ADDS) else None
                if len(sg) == 4 and sg[:3] == ["entities", eid, part]:
                    out |= {sg[3]} | ({_element_key(part, defn)} if defn is not None else set())
            return None if None in out else out

        def covers(kind: str, sg: list[str], params: dict[str, Any]) -> bool:
            """Fix round 2 of #1171 (M2): a field or relation reorder that names every key its list may hold. It then
            cannot fail on the list's keys and changes only their order, which `_wider` does not read, so it keeps the
            entity split by field (the rest of the entity runs it on the site's list, which it names too)."""
            if not (kind == "field.reorder" and len(sg) == 3 and sg[2] in ("fields", "relations")
                    and isinstance(params.get("order"), list)):
                return False
            keys = may_hold(sg[1], sg[2])
            return keys is not None and keys <= {str(k) for k in params["order"]}

        for step in all_steps:
            kind, sg = step["kind"], _segs(step["pointer"])
            if kind not in STEP_KINDS:
                return None
            if kind == "settings.set":
                if not sg or sg[0] in _PART_LISTS:
                    return None
                continue
            if len(sg) < 2 or sg[0] != self._PART_SECTIONS.get(kind.split(".")[0]):
                return None
            if sg[0] == "entities" and (len(sg) < 4 or sg[2] not in ("fields", "relations")) \
                    and not self._own_property(kind, sg, step["params"]) and not covers(kind, sg, step["params"]):
                coarse.add(sg[1])
            if sg[0] == "workflows":
                if len(sg) != 2 or kind not in ("workflow.upsert", "workflow.disable"):
                    return None
                link(sg[1], step["params"].get("definition"))
        if self._moves(site, all_steps):
            return None, find
        return coarse, find

    def _moves(self, site: SiteRecord, all_steps: list[dict[str, Any]]) -> bool:
        """Fix round 2 of #1171: a step or put-aside entry that may place an element under another id than its pointer's
        (a definition of another id, or a set of an `id`, `order` or `value` property). The split by element cannot follow
        it, so the whole record is then one part (`_split` gives no entity set: `_pointer_part`)."""
        def other(sg: list[str], defn: Any) -> bool:
            holder = "options" if len(sg) >= 2 and sg[-2] == "options" else None
            return _element_key(holder, defn) != sg[-1]

        for ptr, kept in site.retained.items():
            sg = _segs(ptr) if isinstance(ptr, str) else []
            if sg and isinstance(kept, dict) and "definition" in kept and other(sg, kept["definition"]):
                return True
        for step in all_steps:
            sg, params = _segs(step["pointer"]), step["params"]
            if step["kind"].endswith(self._ADDS) and sg and "definition" in params and other(sg, params["definition"]):
                return True
            if step["kind"] in PROPERTY_KINDS and step["kind"] != "settings.set" \
                    and _property_head(params.get("property")) in ("id", "order", "value"):
                return True
        return False

    @staticmethod
    def _own_property(kind: str, sg: list[str], params: dict[str, Any]) -> bool:
        """Fix round 2 of #1171 (M2): an entity's own property (labels, kind, numbering and the rest of the allow list),
        never its field or relation lists. Such a step changes the entity alone, which `_wider` judges only by being
        there, so it keeps the entity split by field (`_pointer_part`: the rest of the entity)."""
        return (kind == "entity.set_property" and len(sg) == 2
                and _property_head(params.get("property")) in SETTABLE_PROPERTIES["entity.set_property"])

    def _part_key(self, step: dict[str, Any], split: tuple[set[str] | None, Callable[[Any], Any]]) -> Any:
        sg = _segs(step["pointer"])
        return ("settings", sg[0]) if step["kind"] == "settings.set" and split[0] is not None \
            else self._pointer_part(sg, split)

    @staticmethod
    def _pointer_part(sg: list[str], split: tuple[set[str] | None, Callable[[Any], Any]]) -> Any:
        coarse, find = split
        if coarse is None:
            return ("record",)  # `_moves`: the whole record is one part
        if sg[0] == "workflows":
            return "workflows", find(("w", sg[1]))
        if sg[0] != "entities" or sg[1] in coarse:
            return sg[0], sg[1]
        if len(sg) >= 4 and sg[2] in ("fields", "relations"):
            return "entities", sg[1], sg[2], sg[3]
        return "entities", sg[1], ""  # the rest of a split entity: no step names it

    def _judged_part(self, pointer: str, split: tuple[set[str] | None, Callable[[Any], Any]]) -> Any:
        """The element of a pointer `_wider` names (a workflow type's slot belongs to that type's group)."""
        if pointer.startswith(self._FLOW_SLOT):
            return ("record",) if split[0] is None else ("workflows", split[1](("t", pointer[len(self._FLOW_SLOT):])))
        return self._pointer_part(_segs(pointer), split)

    def _part(self, site: SiteRecord, key: Any, split: tuple[set[str] | None, Callable[[Any], Any]]) -> _Part:
        """A copy of one element of the site (`_split`): its entries, in order, the put-aside entries under it and, for a
        workflow group, the engine's active workflow of each of its types."""
        if key == ("record",):
            return _Part(copy.deepcopy(site.config), copy.deepcopy(site.retained), dict(self._flow_slots(site)))
        cfg: dict[str, Any] = {"settings": {}, **{s: [] for s in _PART_LISTS}}
        slots: dict[str, frozenset[Any]] = {}
        if key[0] == "settings":
            if key[1] in site.config["settings"]:
                cfg["settings"][key[1]] = copy.deepcopy(site.config["settings"][key[1]])
            return _Part(cfg, {}, slots)
        section = key[0]
        for e in site.config[section]:
            name = _element_key(None, e)
            if name is None or self._pointer_part([section, name], split)[:2] != key[:2]:
                continue
            if len(key) == 4:  # one field or relation of an entity split by field
                part = key[2]
                e = {k: (v if k not in ("fields", "relations") else
                         [x for x in v if _element_key(k, x) == key[3]] if k == part else [])
                     for k, v in e.items()}
            cfg[section].append(copy.deepcopy(e))
        if section == "workflows":
            slots = {d: ids for d, ids in self._flow_slots(site).items() if split[1](("t", d)) == key[1]}
        retained = {p: copy.deepcopy(h) for p, h in site.retained.items()
                    if isinstance(p, str) and len(_segs(p)) >= 2 and _segs(p)[0] == section
                    and self._pointer_part(_segs(p), split) == key}
        return _Part(cfg, retained, slots)

    def _ends_wider(self, site: SiteRecord, stopped: SiteRecord, end: SiteRecord) -> bool:
        """Where a whole undo ends (a rollback, or a compensation that undid every step): nothing that was there before
        the forward may be left wider, and what the forward only added may stay (a missing or wrong inverse step,
        contract 5.6) only if nothing is then wider than the state the undo started from. Such a rollback no longer
        answers `applied`: it is refused before any write (`_undo_leaves`, contract 5.7 since 0.4.3)."""
        left = self._wider(site, end)
        return bool(left & self._held(site) or (left and self._wider(stopped, end)))

    def _stops_wider(self, site: SiteRecord, stopped: SiteRecord, end: SiteRecord) -> bool:
        """Where a compensation stops early (`recovery_required`): it may leave the forward's own state, but, while
        anything is wider than before the forward, nothing wider than the state it started from."""
        return bool(self._wider(site, end) and self._wider(stopped, end))

    @staticmethod
    def _live(rec: Any) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for section in ("locations", "entities", "roles", "workflows", "approvals", "reports"):
            items = rec.config.get(section)
            for e in items if isinstance(items, list) else []:
                if isinstance(e, dict) and isinstance(e.get("id"), str):
                    out[f"/{section}/{e['id']}"] = e
                    for part in ("fields", "relations") if section == "entities" else ():
                        xs = e.get(part)
                        out |= {f"/entities/{e['id']}/{part}/{x['id']}": x for x in xs if isinstance(x, dict)
                                and isinstance(x.get("id"), str)} if isinstance(xs, list) else {}
        return out

    def _held(self, site: Any) -> set[str]:
        """What the record before the forward holds: its live elements, and each type the engine keeps a workflow on."""
        return set(self._live(site)) | {self._FLOW_SLOT + d for d, ids in self._flow_slots(site).items() if None not in ids}

    @staticmethod
    def _flow_type(defn: dict[str, Any]) -> str:
        """The engine type a workflow definition deploys on, named as `_deploy_workflow` names it."""
        return entity_to_doctype(str(defn.get("entity") or "sales_order"))

    @classmethod
    def _flow_slots(cls, rec: Any) -> dict[str, frozenset[Any]]:
        """M1 (a) of review 6552261300 on #1171: per engine type, the ids of the workflows that may be the one active
        there (None: maybe none). The record alone: each live workflow on its type (two live on one type: either). After
        `_sim`, what it saved beside the copy."""
        kept = getattr(rec, "_flow_slots_held", None)
        if kept is not None:
            return kept
        out: dict[str, frozenset[Any]] = {}
        for ptr, node in cls._live(rec).items():
            if ptr.startswith("/workflows/"):
                kind = cls._flow_type(node)
                out[kind] = out.get(kind, frozenset()) | {ptr[len("/workflows/"):]}
        return out

    @classmethod
    def _held_flow_ids(cls, rec: Any, step: dict[str, Any]) -> frozenset[str]:
        """M1 of the first read of #1222: the ids of the workflows the record holds live on the engine type(s) a workflow
        step acts on (`_flow_step_types`). Not the step's own id unless the record holds it: a workflow of that name
        the engine has on and the record does not hold is not ours."""
        types = cls._flow_step_types(rec, step)
        return frozenset(n["id"] for p, n in cls._live(rec).items() if p.startswith("/workflows/") and isinstance(n, dict)
                         and cls._flow_type(n) in types)

    @classmethod
    def _flow_step_types(cls, rec: Any, step: dict[str, Any]) -> set[str]:
        """The engine type of the workflow a step writes and the one the record holds at its pointer (a move: both)."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        out = {cls._flow_type(d) for d in (params.get("definition") if step.get("kind") == "workflow.upsert" else None,
                                           cls._live(rec).get(step.get("pointer"))) if isinstance(d, dict)}
        return out

    @classmethod
    def _own_flows(cls, rec: Any) -> dict[str, str]:
        """M1 of the second read of #1222: each workflow id the record holds, live or put aside, with the engine type it
        holds it on. The engine's workflow of a workflow step's name, on any type, on or off, must be one of these and on
        that type (`_unheld_flow_name`)."""
        out: dict[str, str] = {}
        for ptr, kept in rec.retained.items() if isinstance(rec.retained, dict) else ():
            defn = kept.get("definition") if isinstance(kept, dict) else None
            if isinstance(ptr, str) and ptr.startswith("/workflows/") and isinstance(defn, dict):
                out[ptr[len("/workflows/"):]] = cls._flow_type(defn)
        for ptr, node in cls._live(rec).items():
            if ptr.startswith("/workflows/"):
                out[node["id"]] = cls._flow_type(node)
        return out

    def _unheld_flow_name(self, site: SiteRecord, step: dict[str, Any]) -> bool:
        """M1 of the second read of #1222: the engine holds a workflow under the name of a `workflow.upsert` or
        `workflow.disable`, on any type, on or off, that the record does not hold there (`_own_flows`): the step is
        refused at plan (`protected_subject`). The engine finds the row as its database compares names; the stored name is then
        compared exactly. Read through the adapter's own engine session; a failed read raises (the plan fails closed).
        False with no engine backend."""
        from change_engine.adapter.frappe_backend import flow_row_ours
        read = getattr(self.frappe_backend, "workflow_named", None) if self.frappe_backend is not None else None
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        defn = params.get("definition")
        if not callable(read):
            return False
        if step.get("kind") == "workflow.upsert" and isinstance(defn, dict):
            name = str(defn.get("id") or "workflow")
        elif step.get("kind") == "workflow.disable" and isinstance(step.get("pointer"), str):
            name = step["pointer"].rsplit("/", 1)[-1]
        else:
            return False
        row = read(site.tenant_id, name)
        return row is not None and not flow_row_ours(row, name, self._own_flows(site))

    def _unheld_flow_on(self, site: SiteRecord, step: dict[str, Any]) -> bool:
        """M1 of the first read of #1222 (option a): the engine has a workflow on, on a type this workflow step acts on,
        that the record does not hold live (made by hand or by another module). A switch would take it off and nothing
        could put it back, so the step is refused at plan (`protected_subject`); the backend reads it again before any
        write and in the transaction of the switch. Read through the adapter's own engine session (names only), not with
        the caller's rights; a failed read raises, so the plan fails closed. False with no engine backend."""
        read = getattr(self.frappe_backend, "active_workflows", None) if self.frappe_backend is not None else None
        if not callable(read):
            return False
        held = self._held_flow_ids(site, step)
        return any(set(read(site.tenant_id, t)) - held for t in sorted(self._flow_step_types(site, step)))

    @classmethod
    def _flow_fallback(cls, rec: Any, pointer: str) -> dict[str, Any] | None:
        """Card 52 (the partner, 2026-12-31): for a `workflow.disable` of `pointer`, the one other workflow the record holds
        live on the same engine type (None when there is none, or more than one). A disable of the workflow the engine has
        on writes that one back first, in the same commit (`FrappeRuntimeBackend.execute_step`): the type is never left
        with none while the record still names a live workflow on it (the stop between the two steps of a replacement)."""
        live = cls._live(rec)
        node = live.get(pointer)
        if not isinstance(node, dict):
            return None
        kind = cls._flow_type(node)
        others = [n for p, n in live.items() if p.startswith("/workflows/") and p != pointer and isinstance(n, dict)
                  and cls._flow_type(n) == kind]
        return copy.deepcopy(others[0]) if len(others) == 1 else None

    def _sim(self, rec: Any, step: dict[str, Any]) -> None:
        """`_exec` on a copy (no engine, no storage), with the engine's one active workflow per type kept beside it:
        `_deploy_workflow` switches off the workflow active on the type it deploys to (`execute_workflow_deployment`,
        step 7) and takes it off the type it left, and `workflow.disable` switches its own off and no other on, except
        (card 52) when it is the one active there and the record holds one other live workflow on the type
        (`_flow_fallback`): that one is then the active one."""
        slots = dict(self._flow_slots(rec))
        back = self._flow_fallback(rec, step["pointer"]) if step["kind"] == "workflow.disable" else None
        self._exec(rec, step, persist_storage=False)
        if step["kind"] in ("workflow.upsert", "workflow.disable"):
            wid = _segs(step["pointer"])[-1]
            kind = self._flow_type(back) if back is not None else None
            if back is not None and slots.get(kind) == frozenset({wid}):
                slots[kind] = frozenset({back["id"]})
            else:
                slots = {d: (ids - {wid}) | {None} if wid in ids else ids for d, ids in slots.items()}
            node = self._live(rec).get("/workflows/" + wid) if step["kind"] == "workflow.upsert" else None
            if node is not None:
                slots[self._flow_type(node)] = frozenset({wid})
        rec._flow_slots_held = slots

    def _wider(self, base: Any, left: Any) -> set[str]:
        """Held point 2: the pointers where `left` gives access `base` does not: an element live in `left` and not in
        `base` (a restore, or a new one); a role whose scope reaches further, with a grant or an action `base` did not
        give, a hidden or read-only field `base` held that it drops, or any other change but its labels; a field whose
        `visibleToRoles` names a role `base` did not, or is gone, or that is no longer read-only; a workflow with a move
        or a role on a move `base` did not allow, or a state that no longer locks editing, or that the engine would write
        otherwise (`_flow_view`: the first state, a state's `doc_status` or its edit role, a state gone); a report with
        more readers or columns, or any other change but its labels; an approval changed; a workflow or an approval
        `base` held and `left` does not (a guard gone; one that comes is none); an engine type whose active workflow is
        gone or replaced by another (`_flow_slots`, the pointer `_FLOW_SLOT` + type). A narrower one is no widening.
        Anything that cannot be read so (a list or another value where a name belongs) counts as wider (fail closed),
        by type checks, never by catching an error (L1 of review 6552261300)."""
        from change_engine.adapter.frappe_backend import _REACH

        def names(v: Any) -> set[str] | None:
            return set(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else None

        def reach(r: dict[str, Any]) -> int:
            kind = r["scope"].get("type") if isinstance(r.get("scope"), dict) else None
            return _REACH.get(kind, 0) if isinstance(kind, str) else 0

        def role_wider(b: dict[str, Any], a: dict[str, Any]) -> bool:
            if isinstance(a.get("scope"), dict) and not isinstance(a["scope"].get("type", ""), str):
                return True  # a scope that is not named: unreadable
            if any(a.get(k) != b.get(k) for k in set(a) | set(b) if k not in ("labels", "permissions", "scope")):
                return True
            if reach(a) > reach(b) or (reach(a) == reach(b) > 0 and a.get("scope") != b.get("scope")):
                return True
            if not (isinstance(a.get("permissions"), list) and isinstance(b.get("permissions"), list)):
                return a.get("permissions") != b.get("permissions")
            given = {p["entity"]: p for p in b["permissions"] if isinstance(p, dict) and isinstance(p.get("entity"), str)}
            for p in a["permissions"]:
                q = given.get(p["entity"]) if isinstance(p, dict) and isinstance(p.get("entity"), str) else None
                if q is None:
                    return True
                lists = {k: [names(x.get(k)) for x in (p, q)] for k in ("actions", "hiddenFields", "readOnlyFields")}
                if any(k not in lists and p.get(k) != q.get(k) for k in set(p) | set(q)) or None in lists["actions"] \
                        or not lists["actions"][0] <= lists["actions"][1]:
                    return True
                for k in ("hiddenFields", "readOnlyFields"):
                    mine, theirs = lists[k]
                    if (mine is None and p.get(k) is not None) or (theirs is None and q.get(k) is not None):
                        return True  # a hide that is not a list of names: the engine withholds or refuses it
                    if not (theirs or set()) <= (mine or set()):
                        return True
            return False

        def field_wider(b: dict[str, Any], a: dict[str, Any]) -> bool:
            rule, mine = b.get("visibleToRoles"), a.get("visibleToRoles")
            if isinstance(rule, list) and rule and not (isinstance(mine, list) and mine and set(map(str, mine)) <= set(map(str, rule))):
                return True
            return b.get("readOnly") is True and a.get("readOnly") is not True

        def subset(a: Any, b: Any) -> bool:
            """A list of roles that names nothing more than the other, where an empty one names everyone; else equal."""
            if isinstance(a, list) and isinstance(b, list):
                return not b or bool(a) and set(map(str, a)) <= set(map(str, b))
            return a == b

        def flow_wider(b: dict[str, Any], a: dict[str, Any]) -> bool:  # a move, or a role on one, `b` did not allow
            if a.get("entity") != b.get("entity"):
                return True
            vb, va = _flow_view(b), _flow_view(a)
            if va is None or vb is None or va[0] != vb[0]:
                return True
            for sid, (status, editor) in vb[1].items():  # M1 (b): `doc_status` and the edit role, as the engine writes them
                was = va[1].get(sid)
                if was is None or was[0] != status or (was[1] is not None and was[1] != editor):
                    return True
            moves = {t["id"]: t for t in b.get("transitions") or []}
            locks = {st["id"] for st in b.get("states") or [] if st.get("locksEditing") is True}
            if any(st["id"] in locks and st.get("locksEditing") is not True for st in a.get("states") or []):
                return True
            for t in a.get("transitions") or []:
                was = moves.get(t["id"])
                if was is None or any(t.get(k) != was.get(k) for k in set(t) | set(was)
                                      if k not in ("actionLabels", "allowedRoles")) \
                        or not subset(t["allowedRoles"], was.get("allowedRoles") or [None]):
                    return True
            return False

        def report_wider(b: dict[str, Any], a: dict[str, Any]) -> bool:  # more readers or more columns than `b`
            mine, theirs = a.get("metrics") or [], b.get("metrics") or []
            if not isinstance(mine, list):
                return True
            return any(a.get(k) != b.get(k) for k in set(a) | set(b) if k not in ("labels", "visibleToRoles", "metrics")) \
                or not subset(a.get("visibleToRoles"), b.get("visibleToRoles")) \
                or not {str(m) for m in mine} <= {str(m) for m in (theirs if isinstance(theirs, list) else [])}

        held, now, out = self._live(base), self._live(left), set()
        out |= {p for p in held if p not in now and p.split("/")[1] in ("workflows", "approvals")}  # a guard gone
        for ptr, node in now.items():
            was = held.get(ptr)
            section = ptr.split("/")[1]
            if was is None:
                if section not in ("workflows", "approvals"):  # a guard that comes is no widening
                    out.add(ptr)
            elif section == "roles" and role_wider(was, node):
                out.add(ptr)
            elif "/fields/" in ptr and field_wider(was, node):
                out.add(ptr)
            elif section == "workflows" and flow_wider(was, node) or section == "reports" and report_wider(was, node):
                out.add(ptr)
            elif section == "approvals" and any(node.get(k) != was.get(k) for k in set(node) | set(was) if k != "labels"):
                out.add(ptr)
        none = frozenset({None})
        b_slots, a_slots = self._flow_slots(base), self._flow_slots(left)
        for kind in b_slots.keys() | a_slots.keys():  # M1 (a): the one workflow the engine keeps active on a type
            was, got = b_slots.get(kind) or none, a_slots.get(kind) or none
            if (None in got and None not in was) or (was - none and any(w is not None and w not in was for w in got)):
                out.add(self._FLOW_SLOT + kind)
        return out

    def _refuse_flow_pairs(self, site: SiteRecord, art_steps: list[dict[str, Any]], steps: list[dict[str, Any]],
                           trial: SiteRecord | None) -> None:
        """M1 (a) of review 6552261300 on #1171: the engine keeps one active workflow per type (`_deploy_workflow` switches
        off the one active there before), while the record keeps every workflow it holds. A plan that ends with two live
        workflows on one engine type is refused at plan (`definition_conflict`, on each step that upserts one of them):
        the record would name a guard the engine has switched off. A pair the site already holds is not refused here (an
        older site is never stuck on it; `_flow_slots` then counts either one as maybe active)."""
        if trial is None:
            return

        def by_type(rec: SiteRecord) -> dict[str, set[str]]:
            out: dict[str, set[str]] = {}
            for ptr, node in self._live(rec).items():
                if ptr.startswith("/workflows/"):
                    out.setdefault(self._flow_type(node), set()).add(ptr[len("/workflows/"):])
            return out

        before = by_type(site)
        for kind, ids in by_type(trial).items():
            if len(ids) < 2 or ids <= before.get(kind, set()):
                continue
            for index, step in enumerate(art_steps):
                sg = _segs(step["pointer"]) if isinstance(step.get("pointer"), str) else []
                if step.get("kind") == "workflow.upsert" and len(sg) == 2 and sg[1] in ids \
                        and steps[index]["disposition"] in ("ok", "gated"):
                    steps[index] = {**steps[index], "disposition": "blocked", "reasonCode": "definition_conflict"}

    def _refuse_flow_gaps(self, site: SiteRecord, art_steps: list[dict[str, Any]], steps: list[dict[str, Any]],
                          trial: SiteRecord | None) -> None:
        """Card 52 (the partner, 2026-12-31): a workflow is replaced in one plan, the new one first; there is never a
        moment with no workflow on its type. A plan in which a step leaves an engine type with no active workflow
        (`_flow_slots`) and a later step brings one on that type is refused at plan, `definition_conflict` on the step
        that leaves it with none. A plan that only switches a workflow off is not refused here."""
        kinds = {s.get("kind") for s in art_steps}
        if trial is None or not {"workflow.upsert", "workflow.disable"} <= kinds:
            return
        rec, none = copy.deepcopy(site), frozenset({None})
        gaps: dict[str, int] = {}  # engine type -> the step that left it with none
        for index, step in enumerate(art_steps):
            before = self._flow_slots(rec)
            self._sim(rec, step)  # the trial ran every step (`trial` is not None)
            after = self._flow_slots(rec)
            if step["kind"] == "workflow.disable":
                gaps |= {k: index for k, ids in after.items() if None in ids and None not in before.get(k, none)}
            elif step["kind"] == "workflow.upsert":
                node = self._live(rec).get(step["pointer"])
                at = gaps.pop(self._flow_type(node), None) if isinstance(node, dict) else None
                if at is not None and steps[at]["disposition"] in ("ok", "gated"):
                    steps[at] = {**steps[at], "disposition": "blocked", "reasonCode": "definition_conflict"}

    @staticmethod
    def _column_members(rec: SiteRecord | None) -> set[tuple[str, str, str]]:
        """(entity id, `fields` or `relations`, id) of every field and relation the record holds, put aside ones too."""
        if rec is None:
            return set()
        out = {(e["id"], part, x["id"]) for e in rec.config.get("entities") or [] if isinstance(e, dict)
               and isinstance(e.get("id"), str) for part in ("fields", "relations") for x in e.get(part) or []
               if isinstance(x, dict) and isinstance(x.get("id"), str)}
        return out | {(sg[1], sg[2], sg[3]) for sg in map(_segs, rec.retained)
                      if len(sg) == 4 and sg[0] == "entities" and sg[2] in ("fields", "relations")}

    def _refuse_column_aliases(self, site: SiteRecord, art_steps: list[dict[str, Any]], steps: list[dict[str, Any]],
                               trial: SiteRecord | None) -> None:
        """Held point 1 of BPL-033 (Low 3 of review 6524065084 on #1128): as `_refuse_aliases` for types, block as
        `definition_conflict` each step that names a field or relation another field or relation of the same engine type
        shares an engine field with (`secret` and `secret_` are one `custom_secret`; a field and a relation of one id are
        one; a contract's native field is named as the backend names it): the two would share their data, and a rule on
        one would be judged without the other. The members are the site's, put aside ones too, the artifact's end state
        and what the steps name (pointer, or an `entity.add`'s inline lists). A pair the site already holds both of is
        not refused here (an older site is never stuck on it)."""
        from change_engine.adapter.mapping import CONTRACT_NATIVE_FIELDS

        def names(member: tuple[str, str, str]) -> set[tuple[str, str]]:
            eid, _part, fid = member
            native = CONTRACT_NATIVE_FIELDS.get((eid, fid))
            return {(entity_to_doctype(eid), n) for n in {fid, _sanitize_custom_fieldname(fid), native} if n}

        def named(step: dict[str, Any]) -> set[tuple[str, str, str]]:
            sg = _segs(step.get("pointer") or "")
            if len(sg) == 4 and sg[0] == "entities" and sg[2] in ("fields", "relations"):
                return {(sg[1], sg[2], sg[3])}
            defn = (step.get("params") or {}).get("definition") if isinstance(step.get("params"), dict) else None
            if step.get("kind") == "entity.add" and isinstance(defn, dict) and isinstance(defn.get("id"), str):
                return {(defn["id"], part, x["id"]) for part in ("fields", "relations") for x in defn.get(part) or []
                        if isinstance(x, dict) and isinstance(x.get("id"), str)}
            return set()

        held = self._column_members(site)
        per_step = [named(step) for step in art_steps]
        by_name: dict[tuple[str, str], set[tuple[str, str, str]]] = {}
        for member in held | self._column_members(trial) | set().union(*per_step):
            for key in names(member):
                by_name.setdefault(key, set()).add(member)
        for index, members in enumerate(per_step):
            if steps[index]["disposition"] not in ("ok", "gated"):
                continue
            if any(m not in held or o not in held for m in members for key in names(m) for o in by_name[key] - {m}):
                steps[index] = {**steps[index], "disposition": "blocked", "reasonCode": "definition_conflict"}

    def _gives_first_read(self, site: SiteRecord, role_id: str, defn: Any, fields: set[tuple[str, str]],
                          added: set[tuple[str, str]] = frozenset(), new_types: set[str] = frozenset()) -> bool:
        """The engine backend's `role_gives_first_read` (read only), asked on the engine as it is before the plan, with
        what earlier steps of the same artifact add taken as already there (fix round 2, M1 and Low 4 of the RULES 42
        review on #1118), compared by the engine's names (type, `custom_` field name). A hidden field an earlier step
        adds is left out of the definition asked: a hidden field with no place on its type only withholds the grant, so
        leaving it out can only show more read (fail closed). A grant on a type no entity of the site names and an
        earlier `entity.add` adds is left out too: the type does not exist yet, and a gap on such an entity is already a
        new gap. A backend that cannot say gives it (fail closed). An error the
        backend cannot answer is the retryable `engine_unavailable` (fix round 2, Low 5), never "no read"."""
        if not fields:
            return False
        ask = getattr(self.frappe_backend, "role_gives_first_read", None)
        if not callable(ask):
            return True
        if isinstance(defn, dict) and isinstance(defn.get("permissions"), list):
            held = {entity_to_doctype(e["id"]) for e in site.config.get("entities") or []
                    if isinstance(e, dict) and isinstance(e.get("id"), str)}
            perms = []
            for p in defn["permissions"]:
                doctype = entity_to_doctype(p["entity"]) if isinstance(p, dict) and isinstance(p.get("entity"), str) else None
                if doctype in new_types and doctype not in held:
                    continue
                if doctype and isinstance(p.get("hiddenFields"), list):
                    p = {**p, "hiddenFields": [h for h in p["hiddenFields"]
                                               if (doctype, _sanitize_custom_fieldname(str(h))) not in added]}
                perms.append(p)
            defn = {**defn, "permissions": perms}
        try:
            return bool(ask(site.tenant_id, role_id, defn, fields))
        except AdapterError:
            raise
        except Exception:  # noqa: BLE001 - a read that failed proves nothing: retry, never "allowed"
            raise AdapterError("engine_unavailable", stage="inspect") from None

    def unwritten_settings(self, artifact: dict[str, Any]) -> list[dict[str, Any]]:
        """BPL-033 slice C (Q-961 option 1): each setting the artifact's steps carry that the engine backend answers
        "applied" without writing it (`NOT_WRITTEN_SETTINGS`, the one list): step, element, setting, code and the plain
        English sentence. The plan contract has no place for it yet (plan.schema.json is closed), so this is where the
        list is read until a contract version adds one. Empty without an engine backend (nothing is written there)."""
        if self.frappe_backend is None:
            return []
        from change_engine.adapter.frappe_backend import NOT_WRITTEN_SETTINGS, not_written_settings

        return [{"seq": s.get("seq"), "pointer": where, "setting": setting, "code": code, "en": NOT_WRITTEN_SETTINGS[code]}
                for s in artifact.get("steps") or [] for where, setting, code in not_written_settings(s)]

    def _engine_runs(self, kind: str) -> bool:
        accepts = getattr(self.frappe_backend, "accepts_step_kind", None)
        if not callable(accepts):  # a backend that does not say is judged by the engine backend's production list
            from change_engine.adapter.frappe_backend import engine_accepts_step_kind

            accepts = engine_accepts_step_kind
        return bool(accepts(kind))

    def _judge(
        self,
        site: SiteRecord,
        step: dict[str, Any],
        blueprint_entities: set[str],
        own_allowed: Callable[[str], bool] | None = None,
        type_changed_pointers: set[str] | None = None,
    ) -> tuple[str, str | None, str]:
        kind, pointer, params = step["kind"], step["pointer"], step["params"]
        ddl = step["ddlImpact"]
        support = STEP_KINDS.get(kind, "unsupported")
        if support == "unsupported":
            return "unsupported", "unsupported_step_kind", ddl
        if kind in ("field.add", "relation.add", "entity.add") and ddl == "none":
            ddl = "additive"
        if kind.endswith("set_property") and isinstance(params.get("property"), str) and params["property"] in SEMANTIC_PROPS:
            ddl = "semantic"
        if has_prohibited_expression(params):
            return "blocked", "prohibited_expression", ddl
        segs = _segs(pointer)
        if (
            not pointer.startswith("/")
            or not segs
            or "" in segs
            or segs[0] not in ALLOWED_POINTER_ROOTS
            # The root must be the one this kind belongs to (KIND_ROOTS); an unmapped kind gets none.
            or segs[0] not in KIND_ROOTS.get(kind, frozenset())
            # field.* and relation.* keep their exact-length check below (definition_conflict).
            or (len(segs) < min_pointer_segments(kind) and not kind.startswith(("field.", "relation.")))
            # entity.* addresses exactly /entities/<id>: a deeper pointer reaches a field, relation or option.
            or (kind.startswith("entity.") and len(segs) != 2)
        ):
            return "blocked", "unsupported_value_type", ddl
        if kind in PROPERTY_KINDS:
            prop = params.get("property")
            head = _property_head(prop)
            if (
                head is None
                or (kind in SETTABLE_PROPERTIES and head not in SETTABLE_PROPERTIES[kind])
                # A field's type changes only as exactly `/type` (gated, and recorded in the `/type` history).
                or (head in EXACT_ELEMENT_PROPERTIES.get(kind, ()) and prop != "/" + head)
            ):
                return "blocked", "unsupported_value_type", ddl
        if segs[:1] == ["entities"] and len(segs) > 1:
            ids: list[Any] = [segs[1]]
            subject = step["subject"]
            if kind == "entity.add":
                ids.append(subject.get("id"))
            elif kind == "field.reorder":
                parents = subject.get("parents")
                if not isinstance(parents, list) or len(parents) > 1:
                    return "blocked", "unsupported_value_type", ddl
                if len(parents) == 1:
                    if not isinstance(parents[0], dict):
                        return "blocked", "unsupported_value_type", ddl
                    ids.append(parents[0].get("id"))
                    if subject.get("kind") == "entity":
                        ids.append(subject.get("id"))
                else:
                    ids.append(subject.get("id"))
            elif kind.startswith(("field.", "relation.")):
                parents = subject.get("parents")
                parent_id = (
                    parents[0].get("id")
                    if isinstance(parents, list) and len(parents) == 1 and isinstance(parents[0], dict)
                    else None
                )
                ids.append(parent_id)
            if not all(is_valid_entity_id(i) for i in ids):
                return "blocked", "unsupported_value_type", ddl
            if any(is_protected_entity(i) for i in ids):
                return "blocked", "protected_subject", ddl
            if len(ids) > 1 and any(i != ids[0] for i in ids[1:]):
                return "blocked", "definition_conflict", ddl
            defn_ent = params.get("definition")
            if kind.startswith("entity.") and (subject.get("id") != segs[1] or (  # fix round 1 (H1 of #953)
                    kind == "entity.add" and isinstance(defn_ent, dict) and defn_ent.get("id") != segs[1])):
                return "blocked", "definition_conflict", ddl
            if kind == "field.reorder":
                if (
                    len(segs) != 3
                    or segs[2] != "fields"
                    or subject.get("kind") != "entity"
                    or subject.get("parents") != []
                    or subject.get("id") != segs[1]
                ):
                    return "blocked", "definition_conflict", ddl
            elif kind.startswith(("field.", "relation.")):
                expected_coll = "fields" if kind.startswith("field.") else "relations"
                if len(segs) != 4 or segs[2] != expected_coll or subject.get("id") != segs[3]:
                    return "blocked", "definition_conflict", ddl
                if kind in ("field.add", "relation.add"):
                    defn_add = params.get("definition")
                    if not isinstance(defn_add, dict) or defn_add.get("id") != segs[3]:
                        return "blocked", "definition_conflict", ddl
            elif kind.startswith("option."):
                # 9.3: an option's key is the last pointer segment, `subject.id` and `definition.value`, one and the same.
                # A reorder addresses the list (`.../options`): its subject is the field, the segment before `options`.
                sid = subject.get("id") if isinstance(subject, dict) else None
                if kind == "option.reorder":
                    if len(segs) < 2 or segs[-1] != "options" or (sid is not None and sid != segs[-2]):
                        return "blocked", "definition_conflict", ddl
                else:
                    if sid is not None and sid != segs[-1]:
                        return "blocked", "definition_conflict", ddl
                    if kind == "option.add":
                        defn_opt = params.get("definition")
                        if not isinstance(defn_opt, dict) or defn_opt.get("value") != segs[-1]:
                            return "blocked", "definition_conflict", ddl
        elif kind == "entity.add" or kind.startswith(("field.", "relation.")):
            return "blocked", "unsupported_value_type", ddl
        from change_engine.adapter.frappe_backend import named_subject_conflict

        if named_subject_conflict(step):  # fix round 1 (H1 of #953): the pointer, subject and definition name one report
            return "blocked", "definition_conflict", ddl

        elem = _walk(site.config, _cfg_segs(pointer))
        defn = params.get("definition")
        if kind == "entity.add":
            if not isinstance(defn, dict):
                return "blocked", "unsupported_value_type", ddl
            inline_fields = defn.get("fields")
            if inline_fields is not None:
                if not isinstance(inline_fields, list):
                    return "blocked", "unsupported_value_type", ddl
                for fld in inline_fields:
                    if not isinstance(fld, dict):
                        return "blocked", "unsupported_value_type", ddl
                    if fld.get("type") == "link" or "target" in fld:
                        target_entity = fld.get("target")
                        if not is_valid_entity_id(target_entity):
                            return "blocked", "unsupported_value_type", ddl
                        if is_protected_entity(target_entity):
                            return "blocked", "protected_subject", ddl
            inline_relations = defn.get("relations")
            if inline_relations is not None:
                if not isinstance(inline_relations, list):
                    return "blocked", "unsupported_value_type", ddl
                for rel in inline_relations:
                    if not isinstance(rel, dict):
                        return "blocked", "unsupported_value_type", ddl
                    target_entity = rel.get("target")
                    if not is_valid_entity_id(target_entity):
                        return "blocked", "unsupported_value_type", ddl
                    if is_protected_entity(target_entity):
                        return "blocked", "protected_subject", ddl
        elif (kind == "field.add" and isinstance(defn, dict) and defn.get("type") == "link") or kind == "relation.add":
            target_entity = defn.get("target") if isinstance(defn, dict) else None
            if not is_valid_entity_id(target_entity):
                return "blocked", "unsupported_value_type", ddl
            if is_protected_entity(target_entity):
                return "blocked", "protected_subject", ddl
        elif kind.startswith("relation.") and isinstance(defn, dict) and "target" in defn:
            target_entity = defn["target"]
            if not is_valid_entity_id(target_entity):
                return "blocked", "unsupported_value_type", ddl
            if is_protected_entity(target_entity):
                return "blocked", "protected_subject", ddl
        elif kind in ("field.set_property", "relation.set_property") and params.get("property") == "/options":
            proven_non_link = (
                kind == "field.set_property"
                and isinstance(elem, dict)
                and elem.get("type") in SUPPORTED_BLUEPRINT_TYPES
                and elem.get("type") != "link"
                and (type_changed_pointers is None or pointer not in type_changed_pointers)
            )
            if not proven_non_link:
                raw_target = _options_target_str(params.get("after"))
                if raw_target is not None and (is_protected_entity(raw_target) or is_locked_doctype(raw_target)):
                    return "blocked", "protected_subject", ddl
                return "blocked", "unsupported_value_type", ddl
        elif kind in ("field.set_property", "relation.set_property") and params.get("property") == "/target":
            # Config-only guard: frappe_backend does not map `/target` (it maps `/options`, guarded above).
            target_entity = params.get("after")
            if not is_valid_entity_id(target_entity):
                return "blocked", "unsupported_value_type", ddl
            if is_protected_entity(target_entity):
                return "blocked", "protected_subject", ddl
        if kind == "workflow.upsert":
            target_entity = defn.get("entity") if isinstance(defn, dict) else None
            if not is_valid_entity_id(target_entity):
                return "blocked", "unsupported_value_type", ddl
            if is_protected_entity(target_entity):
                return "blocked", "protected_subject", ddl
        elif kind == "report.upsert":
            if not isinstance(defn, dict):
                return "blocked", "unsupported_value_type", ddl
            if "entity" in defn:
                target_entity = defn["entity"]
                if not is_valid_entity_id(target_entity):
                    return "blocked", "unsupported_value_type", ddl
                if is_protected_entity(target_entity):
                    return "blocked", "protected_subject", ddl
        if kind == "role.upsert":
            grant_reason = grant_plan_reason(defn, blueprint_entities, own_allowed)
            if grant_reason:
                return "blocked", grant_reason, ddl
        coll = self._collection(site, segs)
        if kind.endswith((".add", ".upsert", ".enable")):
            if coll is None:
                return "blocked", "subject_missing", ddl
            held = site.retained.get(pointer)
            if held is not None:
                if held["definition"] != defn:
                    return "blocked", "definition_conflict", ddl
            elif elem is not _MISSING and kind.endswith(".add"):
                return "blocked", "subject_exists", ddl
            if held is not None and elem is not _MISSING and kind == "option.add":
                # a restore never inserts a value that is already active (it would key two options alike)
                return "blocked", "subject_exists", ddl

            # BPL-033: a step the engine backend would build only in part (an inline relation, a relation that is not one
            # reference, a report with no entity) is blocked here, so the plan does not promise what apply refuses. A
            # restore of what the record retained (equal definition, checked above) is judged on the engine at readiness
            # instead, where the backend lets through only what the engine still holds (Eldon's change 1 on #917).
            unbuilt_code = self._unbuilt_code(step) if held is None else None
            if (
                unbuilt_code is None
                and held is None
                and kind == "report.upsert"
                and isinstance(elem, dict)
                and elem != defn
                and self._unbuilt_code({**step, "params": {**params, "definition": elem}})
            ):
                # BPL-033 (#917 round 2): replacing a report the record holds with no entity (a legacy site) could not be
                # undone (its restore would deploy a report with no entity), so a later failure would lock the site.
                # Slice 3: unless the engine holds it exactly as the old code left it (fix round 1, M1): then the replace
                # gives it its entity in place, and compensation puts that report back (`_legacy_report`). A report a
                # person changed is `protected_subject`, never moved.
                unbuilt_code = self._legacy_report_refusal(site, step, elem)
            reason = ("blocked", unbuilt_code) if unbuilt_code else self._engine_field_reason(site, step)
            reason = reason or (
                self._storage_reason(segs, defn)
                if ddl != "none" or kind in ("field.add", "entity.add")
                else None
            )
            if reason is None and self.frappe_backend is not None and kind == "field.add":
                reason = self.frappe_backend.inspect_step_plan(site.tenant_id, step, held is not None)
            if reason is None and kind == "report.upsert" and self._legacy_report(site, step) is None:
                reason = self._report_plan_reason(site, step)  # BPL-033 slice B (Q-960): a person's change, before apply
            if reason and reason[0] == "blocked":
                return "blocked", reason[1], ddl
            if reason:
                return "gated", reason[1], ddl
        elif kind.endswith((".quarantine", ".disable")):
            if elem is _MISSING:
                return "blocked", "subject_missing", ddl
            unbuilt_code = self._unbuilt_code(step, elem)  # BPL-033: judged on the element the record holds
            if unbuilt_code:
                return "blocked", unbuilt_code, ddl
            report_reason = self._report_plan_reason(site, step) if kind == "report.disable" else None
            if report_reason:  # BPL-033 slice B (Q-960): a report a person changed, switched off or deleted
                return report_reason[0], report_reason[1], ddl
            if kind == "role.disable":
                members = self.store.get_members(site.tenant_id)
                if any(segs[1] in m["roleIds"] and m["status"] == "active" for m in members.values()):
                    return "blocked", "subject_in_use", ddl
        elif kind != "settings.set" and elem is _MISSING:
            return "blocked", "subject_missing", ddl
        if kind.endswith("set_property"):
            unbuilt_code = self._unbuilt_code(step, elem)  # BPL-033: a property the engine backend does not write
            if unbuilt_code and not self._engine_holds_value(site, step):  # fix round 1 (M4): unless already held
                return "blocked", unbuilt_code, ddl

        engine_reason = self._engine_field_reason(site, step) if kind.endswith(("set_property", "quarantine")) else None
        if engine_reason:
            return engine_reason[0], engine_reason[1], ddl
        if kind in ("workflow.upsert", "workflow.disable") and (self._unheld_flow_on(site, step)
                                                               or self._unheld_flow_name(site, step)):
            return "blocked", "protected_subject", ddl  # M1 of the first and the second read of #1222
        if ddl == "semantic":
            return "gated", "storage_not_additive", ddl
        if support == "gated":
            return "gated", "protected_subject", ddl
        return "ok", None, ddl

    def _engine_field_reason(self, site: SiteRecord, step: dict[str, Any]) -> tuple[str, str] | None:
        """BPL-033 slice 2: the engine backend's plan answer for a field or relation add, set_property or quarantine, read on
        the engine with execute's own checks (a field the adapter did not place, a /unique it does not hold), or None."""
        inspect = getattr(self.frappe_backend, "inspect_property_plan", None) if self.frappe_backend is not None else None
        kind = step["kind"]
        if not callable(inspect) or not kind.startswith(("field.", "relation.")):
            return None
        return inspect(site.tenant_id, step) if kind.endswith((".add", "set_property", "quarantine")) else None

    def _report_plan_reason(self, site: SiteRecord, step: dict[str, Any]) -> tuple[str, str] | None:
        """BPL-033 slice B (Q-960 option 1): the engine backend's plan answer for a report step, read on the engine with
        execute's own check (`inspect_report_plan`): a report a person changed since our last write, one we did not make,
        or one deleted by hand is blocked before the apply. None with no such backend."""
        inspect = getattr(self.frappe_backend, "inspect_report_plan", None) if self.frappe_backend is not None else None
        return inspect(site.tenant_id, step) if callable(inspect) else None

    def _engine_holds_value(self, site: SiteRecord, step: dict[str, Any]) -> bool:
        """BPL-033 fix round 1 (M4): the engine backend's read of whether the engine field already holds the value a
        refused `set_property` sets (`engine_holds_value`); execute then writes nothing. False with no such backend."""
        holds = getattr(self.frappe_backend, "engine_holds_value", None) if self.frappe_backend is not None else None
        return bool(callable(holds) and holds(site.tenant_id, step))

    def _legacy_report_refusal(self, site: SiteRecord, step: dict[str, Any], elem: dict[str, Any]) -> str | None:
        """BPL-033 slice 3: None when the engine holds the report this step's pointer names exactly as the old code left
        the record's no-entity definition `elem` (`legacy_report_refusal`, read on the engine, never taken from the step);
        else the reason. The record keys reports by id, so `elem` is the pointer's report."""
        refusal = getattr(self.frappe_backend, "legacy_report_refusal", None) if self.frappe_backend is not None else None
        if not callable(refusal):
            return "unsupported_value_type"
        return refusal(site.tenant_id, step, elem)

    def _legacy_report(self, site: SiteRecord, step: dict[str, Any]) -> dict[str, Any] | None:
        """BPL-033 slice 3: the definition with no entity the record holds that this `report.upsert` (with an entity)
        replaces in place, or None. The engine row is compared with it at the write, under the report engine's locks in
        the session that writes it (fix round 1, M1: `_deploy_report`); a row that differs is refused before any write."""
        if step["kind"] != "report.upsert" or self.frappe_backend is None or self._unbuilt_code(step):
            return None
        elem = _walk(site.config, _cfg_segs(step["pointer"]))
        if not isinstance(elem, dict) or not self._unbuilt_code({**step, "params": {**step["params"], "definition": elem}}):
            return None
        return copy.deepcopy(elem)

    def _writes_nothing(self, step: dict[str, Any]) -> bool:
        """A step the engine backend ran without writing (`writes_nothing`): its undo puts back the record alone."""
        nothing = getattr(self.frappe_backend, "writes_nothing", None) if self.frappe_backend is not None else None
        return bool(callable(nothing) and nothing(step))

    def _report_gone(self, site: SiteRecord, step: dict[str, Any]) -> bool:
        """#1115 M2 (b): the report a `report.disable` names is not on the engine, read just before the step (the engine
        backend's `report_gone`). The step then writes nothing (a disable never makes or deletes a report), so its undo
        puts back the record alone. A report deleted after the step ran is not covered: its undo fails closed."""
        gone = getattr(self.frappe_backend, "report_gone", None) if self.frappe_backend is not None else None
        return bool(step["kind"] == "report.disable" and callable(gone) and gone(site.tenant_id, step))

    def _unbuilt_code(self, step: dict[str, Any], element: Any = None) -> str | None:
        """BPL-033: the engine backend's reason for a step it would build only in part (`unbuilt_reason`), or None."""
        unbuilt = getattr(self.frappe_backend, "unbuilt_reason", None) if self.frappe_backend is not None else None
        return unbuilt(step, element if isinstance(element, dict) else None) if callable(unbuilt) else None

    @staticmethod
    def _order_is_active(trial: SiteRecord | None, step: dict[str, Any]) -> bool:
        """Contract 9.4 item 6 (owed with contract 0.3, 4.3): `order` lists exactly the keys active when the reorder
        runs, each once, in an artifact of any schema; fields keyed by id, options by value (9.3). No trial: unproven."""
        node = _walk(trial.config, _segs(step["pointer"])) if trial is not None else None
        order = step["params"].get("order")
        if not isinstance(node, list) or not isinstance(order, list):
            return False
        keys = [_element_key(step["kind"], e) for e in node]
        wanted = [str(k) for k in order]
        return (
            None not in keys
            and len(set(keys)) == len(keys)
            and len(set(wanted)) == len(wanted)
            and sorted(wanted) == sorted(keys)
        )

    @staticmethod
    def _storage_reason(segs: list[str], defn: Any) -> tuple[str, str] | None:
        if not isinstance(defn, dict):
            return None
        entity_id = segs[1] if segs[:1] == ["entities"] and len(segs) > 1 else "entity"
        fields = defn.get("fields", [defn])
        for f in fields:
            if not isinstance(f, dict):
                continue
            if "type" in f and f["type"] not in SUPPORTED_BLUEPRINT_TYPES:
                return "blocked", "unsupported_value_type"
            if f.get("unique") or f.get("indexed"):
                return "gated", "unique_or_index"
            if "type" in f:
                ok, _, reason = inspect_field_ddl(entity_id, f)
                if not ok and reason:
                    if reason == "unsupported_value_type":
                        return "blocked", reason
                    return "gated", reason
        return None

    def _collection(self, site: SiteRecord, segs: list[str]):
        if segs[0] in SETTINGS:
            return site.config["settings"]
        parent = _walk(site.config, segs[:-1])
        return None if parent is _MISSING else parent

    def _token(self, tenant: str, content_hash: str, config_hash: str) -> str:
        raw = f"{tenant}|{content_hash}|{config_hash}|{ADAPTER_VERSION}".encode("utf-8")
        return "pln_" + hashlib.sha256(raw).hexdigest()[:40]

    def _op_plan(self, context, inp, site, audit):
        site = self._need_site(site)
        artifact = inp["artifact"]
        self._plan_checks(site, artifact)
        result = self._evaluate(site, artifact)
        config_hash = sha(self._export(site))
        token = self._token(context["tenantId"], artifact["integrity"]["contentHash"], config_hash)
        self.store.save_token(site.tenant_id, token, self.now)
        evidence = "evd_" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:24]
        statements = [stmt for step in artifact["steps"] for stmt in plan_statements_for_step(step)]
        self.store.save_evidence(site.tenant_id, evidence, statements)
        return (
            {
                "planToken": token,
                "artifactId": artifact["artifactId"],
                "siteConfigHash": config_hash,
                "verdict": result["verdict"],
                "steps": result["steps"],
                "storage": result["storage"],
                "evidenceRef": evidence,
                "expiresInSeconds": PLAN_TOKEN_TTL,
            },
            False,
        )

    def _op_preview(self, context, inp, site, audit):
        site = self._need_site(site)
        artifact = inp["artifact"]
        self._plan_checks(site, artifact)
        result = self._evaluate(site, artifact)
        out: dict[str, Any] = {
            "artifactId": artifact["artifactId"],
            "siteConfigHash": sha(self._export(site)),
            "verdict": result["verdict"],
            "predictedExportHash": None,
            "delta": [],
        }
        if result["verdict"] != "rejected":
            trial = copy.deepcopy(site)
            for step in artifact["steps"]:
                self._exec(trial, step, persist_storage=False)
            trial.applied = {
                "artifactId": artifact["artifactId"],
                "revision": copy.deepcopy(artifact["blueprint"]["target"]),
            }
            doc = self._export(trial)
            out["predictedExportHash"] = sha(doc)
            if inp.get("includeExport"):
                out["predictedExport"] = doc
            out["delta"] = self._delta(site, artifact)
        return out, False

    def _delta(self, site: SiteRecord, artifact: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for step in artifact["steps"]:
            kind, pointer = step["kind"], step["pointer"]
            held = site.retained.get(pointer)
            exists = _walk(site.config, _cfg_segs(pointer)) is not _MISSING
            if kind.endswith(".quarantine"):
                change = "quarantine"
            elif kind.endswith(".disable"):
                change = "disable"
            elif kind.endswith(".reorder"):
                change = "reorder"
            elif kind.endswith(".enable"):
                change = "restore" if held else "enable"
            elif kind.endswith((".add", ".upsert")):
                change = "restore" if held else "replace" if exists else "add"
            else:
                change = "replace"
            row: dict[str, Any] = {"change": change, "pointer": pointer}
            if kind.endswith(("set_property", "settings.set", ".configure")):
                row["property"] = step["params"]["property"]
            rows.append(row)
        return sorted(rows, key=lambda r: (r["pointer"], r.get("property", "")))

    # ------------------------------------------------------------------ step execution
    def _exec(
        self, site: SiteRecord, step: dict[str, Any], persist_storage: bool = True, guard: Callable[[], None] | None = None,
        backend_step: dict[str, Any] | None = None, legacy_report: dict[str, Any] | None = None,
    ) -> None:
        kind, pointer, params = step["kind"], step["pointer"], step["params"]
        segs = _segs(pointer)
        kept = site.retained.get(pointer) if kind.endswith((".add", ".upsert", ".enable")) else None
        if kept is not None and kept["definition"] != params.get("definition"):
            # H1 of Eldon's review of #1171: a restore takes the definition held aside (contract 5.6 restore rule),
            # checked before any write; the plan's trial runs this code.
            raise _RestoreConflict()
        if persist_storage and self.frappe_backend is not None:
            # Execute the engine backend BEFORE mutating site.config/site.retained so a failed
            # step never mutates or aliases in-memory state. Partial engine effects are handled
            # fail-closed in _execute_all (any exception not proven side_effect_free transitions
            # the site to recovery_required rather than hiding engine-side writes).
            if guard is not None:
                guard()
            back = self._flow_fallback(site, pointer) if kind == "workflow.disable" else None
            # M1 of the first read of #1222: a workflow step carries the ids the record holds live on its type
            # and (second read) the ids it holds live or put aside, each with its engine type
            flows = {"held_flows": self._held_flow_ids(site, step), "own_flows": self._own_flows(site)} \
                if kind in ("workflow.upsert", "workflow.disable") else {}
            if legacy_report is not None:  # slice 3, fix round 1 (M1): compared with the engine row at the write
                self.frappe_backend.execute_step(site.tenant_id, backend_step or step, legacy_report=legacy_report)
            elif back is not None:  # card 52: the other live workflow on the type goes on as this one goes off
                self.frappe_backend.execute_step(site.tenant_id, backend_step or step, workflow_fallback=back, **flows)
            else:
                self.frappe_backend.execute_step(site.tenant_id, backend_step or step, **flows)
        cfg = site.config
        form, node_path = _write_form(kind), _write_node(kind, segs)  # shared with the component check
        if form == "settings":
            doc = cfg["settings"].setdefault(node_path[1], {})
            _set_path(doc, params["property"], params)
            if "after" not in params:
                _prune_empty(doc)
                if not doc:
                    del cfg["settings"][node_path[1]]
        elif form == "property":
            elem = _walk(cfg, node_path)
            _set_path(elem, params["property"], params)
            if "after" not in params:
                prop_segs = _segs(params["property"])
                if prop_segs and isinstance(elem, dict) and isinstance(elem.get(prop_segs[0]), dict):
                    _prune_empty(elem[prop_segs[0]])
                    if not elem[prop_segs[0]]:
                        del elem[prop_segs[0]]
        elif form == "order":
            node = _walk(cfg, node_path)
            node = node if isinstance(node, list) else node.get("fields", node.get("options"))
            wanted = [str(k) for k in params["order"]]
            node.sort(key=lambda e: wanted.index(_element_key(kind, e)))  # options by `value` (9.3); a stray key raises
        elif form == "remove":
            coll = _walk(cfg, node_path[:-1])
            idx = next(i for i, e in enumerate(coll) if _element_key(kind, e) == node_path[-1])
            site.retained[pointer] = {
                "state": "quarantined" if kind.endswith(".quarantine") else "disabled",
                "definition": coll.pop(idx),
                "index": idx,
            }
        else:
            coll = _walk(cfg, node_path[:-1])
            held = site.retained.pop(pointer, None)
            defn = copy.deepcopy(params["definition"])
            idx = next((i for i, e in enumerate(coll) if _element_key(kind, e) == node_path[-1]), None)
            if held is not None:
                coll.insert(min(held["index"], len(coll)), held["definition"])
            elif idx is not None:
                coll[idx] = defn
            else:
                coll.append(defn)

        if persist_storage:
            if guard is not None and kind in ("entity.add", "field.add"):
                guard()  # the engine step above may have run long: re-check ownership before the DDL
            if kind == "entity.add":
                self.store.ensure_entity_table(site.tenant_id, str(segs[1] if len(segs) > 1 else "entity"))
            elif kind == "field.add" and len(segs) >= 4 and segs[0] == "entities":
                self.store.ensure_field_column(site.tenant_id, segs[1], pointer)

    def _evaluate_pc(self, doc: dict[str, Any], retained: dict[str, Any], pc: dict[str, Any]) -> bool:
        pointer, check = pc["pointer"], pc["check"]
        segs = _segs(pointer)
        sections = doc["sections"]
        node = _walk({**sections, **sections["settings"]}, segs)
        if check == "exists":
            return node is not _MISSING
        if check in ("quarantined", "disabled"):
            held = retained.get(pointer)
            return bool(held and held["state"] == check) and node is _MISSING
        if check == "property_equals":
            return node is not _MISSING and _walk(node, _segs(pc["property"])) == pc["expected"]
        if check == "count_equals":
            return isinstance(node, list) and len(node) == pc["expected"]
        if check == "order_equals":
            holder = segs[-1] if segs else None  # an option list (`.../options`) is keyed by `value` (9.3)
            return isinstance(node, list) and [_element_key(holder, e) for e in node] == pc["expected"]
        return False

    # ------------------------------------------------------------------ apply and rollback
    def _op_apply(self, context, inp, site, audit):
        return self._run(context, inp, self._need_site(site), "apply", audit)

    def _op_rollback(self, context, inp, site, audit):
        return self._run(context, inp, self._need_site(site), "rollback", audit)

    def _event_data(self, operation: str, status: str, artifact: dict[str, Any], target_rev: Any, error: dict[str, Any] | None):
        if status == "applied":
            if operation == "apply":
                return "blueprint.applied", {"change_id": artifact["artifactId"], "revision": target_rev}
            return "blueprint.rolled_back", {"change_id": artifact["artifactId"], "revision": target_rev}
        return (
            "blueprint.apply_failed",
            {"change_id": artifact["artifactId"], "revision": target_rev, "error_code": error["code"]},
        )

    def _run(self, context, inp, site: SiteRecord, operation: str, audit: dict[str, Any]):
        forward = inp["artifact"] if operation == "apply" else inp["forwardArtifact"]
        inverse = forward.get("inverse")
        # Rollback runs the inverse, never the forward: with no usable inverse the forward only labels the run, and
        # `_inspect` rejects it as no_inverse before any step (Eldon's note on #674, ADP-C-053).
        artifact = forward if operation == "apply" or not (isinstance(inverse, dict) and inverse) else inverse
        op_id = self._new_id("op")
        _lock_key = bounded_site_lock_key(site.tenant_id, site.blueprint_id)
        stages: list[dict[str, str]] = []
        steps = [{"seq": s["seq"], "status": "not_run"} for s in artifact["steps"]]
        pcs: list[dict[str, Any]] = []
        state: dict[str, Any] = {"status": None, "error": None, "export_hash": None}
        timed_out = {"v": False}
        target_rev = artifact["blueprint"]["target"]["revision"]

        # acquire (5.6): the key is bound to its input and the site lock taken in the database, in one committed
        # transaction, before any effect. A second worker gets in_progress or the stored outcome, never a second run.
        running = {
            "operationId": op_id,
            "operation": operation,
            "artifactId": artifact["artifactId"],
            "status": "in_progress",
            "stages": [{"stage": "acquire", "status": "done"}, {"stage": "inspect", "status": "running"}],
            "steps": [dict(st) for st in steps],
            "postConditions": [],
            "site": {**site.status(), "state": "applying" if site.state == "ready" else site.state, "lockedBy": op_id},
        }
        verdict, stored = self._acquire(
            site.tenant_id, operation, inp, op_id, lock=True, pending=running, meta={"revision": target_rev}
        )
        if verdict in ("replay", "in_progress"):
            if verdict == "replay":
                self._repair_state_copy(site.tenant_id)  # a replay is the retry of a run that may have died before its copy write
            return stored, True
        # whether to put the site back to ready is decided by the acquire itself, in the transaction that took the lock;
        # reading the state earlier races with a worker that finishes in between and leaves the site stuck in applying
        ready_before = bool(stored and stored.get("ready_before"))
        tenant = site.tenant_id
        # the row may have changed under us (another worker, or a recovery just run): continue from what the database holds
        site = self._need_site(self._canonical_site(self.store.get_site(tenant)), ready=False)
        stages.append({"stage": "acquire", "status": "done"})
        # what the store holds before this run changes anything: the copy is rewritten only when the run changes it
        state_before = "ready" if ready_before else site.state
        mirror_before = self._mirror_key(self._site_snapshot(site), with_state=False)

        def owned() -> None:
            """Called before every engine or DDL step: a worker whose lease expired or was recovered stops at once."""
            if not self.store.operation_owned(tenant, operation, inp["idempotencyKey"], op_id):
                raise _LeaseLost()

        def finish(status: str, error: dict[str, Any] | None = None, hash_after: str | None = None) -> None:
            state.update(status=status, error=error, export_hash=hash_after)

        try:
            pre_hash = sha(self._export(site))
            try:
                self._inspect(context, inp, site, operation, forward, artifact)
            except _Early as early:
                stages.append({"stage": "inspect", "status": "done" if early.status == "already_applied" else "failed"})
                finish(early.status, early.error, pre_hash if early.status == "already_applied" else None)
                if early.status == "already_applied":
                    steps = [{"seq": s["seq"], "status": "already_present"} for s in artifact["steps"]]
            else:
                stages.append({"stage": "inspect", "status": "done"})
                self._execute_all(
                    site,
                    artifact,
                    steps,
                    pcs,
                    stages,
                    finish,
                    pre_hash,
                    timed_out,
                    op_id,
                    _lock_key,
                    operation,
                    forward if operation == "rollback" else artifact.get("inverse"),
                    guard=owned,
                )
        except _LeaseLost:
            return self._lost_lease_outcome(tenant, operation, inp)
        except Exception as exc:
            # An unexpected error must not strand the lock until the lease ends: close the operation here. With no step
            # run yet nothing changed (failed_clean, contract 5.6); otherwise the partial state needs a human.
            err = exc if isinstance(exc, AdapterError) else AdapterError("engine_unavailable", stage="prepare")
            if any(st["status"] != "not_run" for st in steps):
                site.state = "recovery_required"
                stages.append({"stage": "execute", "status": "failed"})
                finish("recovery_required", AdapterError("recovery_required", stage="execute").to_error())
            else:
                stages.append({"stage": "prepare", "status": "failed"})
                finish("failed_clean", err.to_error())

        if site.lock == op_id:
            site.lock = None
            if ready_before and site.state == "applying":
                site.state = "ready"

        marker = self._new_id("cp")  # the write token of this run's pending marker

        def settle(persist_state: bool, *, mark_ready: bool = False) -> dict[str, Any]:
            status, error = state["status"], state["error"]
            outcome: dict[str, Any] = {
                "operationId": op_id,
                "operation": operation,
                "artifactId": artifact["artifactId"],
                "status": status,
                "stages": stages,
                "steps": steps,
                "postConditions": pcs,
                "site": site.status(),
            }
            if state["export_hash"]:
                outcome["exportHash"] = state["export_hash"]
            if error:
                outcome["error"] = error
            event: tuple[str, str, dict[str, Any]] | None = None
            if status != "already_applied":
                event_art = forward if operation == "rollback" and status == "applied" else artifact
                etype, data = self._event_data(operation, status, event_art, target_rev, error)
                if operation == "rollback" and status == "applied":
                    data["revision"] = forward["blueprint"]["base"]["revision"] if forward["blueprint"]["base"] else target_rev
                event = (_new_event_id(), etype, data)
                outcome["eventIds"] = [event[0]]

            # finalize (5.6): the stored outcome, the site state and the event commit together or not at all. The outcome
            # write goes first and is compare-and-set on our reservation: a worker whose lease was recovered by another
            # one writes nothing (its site and event writes roll back with the transaction).
            with self.store.transaction():
                if not self.store.idem_complete(site.tenant_id, operation, inp["idempotencyKey"], op_id, outcome):
                    raise _LeaseLost()  # rolls the site and event writes back with the transaction
                self.store.save_site(site)
                if event is not None:
                    self.store.append_event(*event, tenant_id=site.tenant_id)
                if persist_state and self.frappe_backend is not None:
                    # BPL-033: the tenant-database copy of the state is written inside the transaction, after the lease
                    # check, so a failure rolls the outcome back instead of being swallowed after it was committed. The
                    # backend commits its own connection, so this write goes in as a pending marker (never `ready`): a
                    # process death before the store commit leaves a copy that matches what lease recovery will record.
                    try:
                        self.frappe_backend.persist_site_state(
                            site.tenant_id, self._site_snapshot(site, pending=True, token=marker)
                        )
                    except Exception as exc:
                        raise _StatePersistFailed() from exc
            if mark_ready and self.frappe_backend is not None and site.state != "recovery_required":
                # The store has committed and the lock is free: the copy may now say what the store says, but only while it
                # still carries this run's marker. If another run wrote the copy since, this write is stale and changes
                # nothing. A failure leaves the marker, which blocks the site (fail closed); the next recovery sweep,
                # replay or already_applied rewrites the copy from the store. The committed outcome is true and stands.
                try:
                    self.frappe_backend.persist_site_state(
                        site.tenant_id, self._site_snapshot(site, token=self._new_id("cp"), expect=marker)
                    )
                except Exception:
                    pass
            return outcome

        try:
            try:
                # BPL-033: a run in which no step took effect (readiness refusal, rejection, already applied) leaves the
                # engine and the tenant-state copy unchanged, so it neither needs the tenant database nor escalates.
                took_effect = any(st["status"] not in ("not_run", "already_present") for st in steps)
                # the store changed when a step ran, the state moved, or the site content differs from before (a zero-step
                # apply moves applied and history without running a step)
                store_changed = (
                    took_effect
                    or site.state != state_before
                    or self._mirror_key(self._site_snapshot(site), with_state=False) != mirror_before
                )
                outcome = settle(store_changed, mark_ready=store_changed)
            except _StatePersistFailed:
                # Fail closed: the engine may hold effects the tenant-database state does not describe. Record that in
                # the outcome, the audit result and the event, block the site for a human (ADR-0028) and say so.
                site.state = "recovery_required"
                stages[:] = [st for st in stages if st["stage"] != "finalize"] + [{"stage": "finalize", "status": "failed"}]
                state.update(status="recovery_required", error=AdapterError("recovery_required", stage="finalize").to_error(),
                             export_hash=None)
                outcome = settle(False)
                self._repair_state_copy(site.tenant_id)  # keep the copy from claiming a ready site; the failure is reported above
        except _LeaseLost:
            return self._lost_lease_outcome(site.tenant_id, operation, inp)
        if state["status"] == "already_applied":
            self._repair_state_copy(site.tenant_id)  # nothing ran; the copy may still lag a store that did commit earlier
        if timed_out["v"]:
            raise AdapterError("timeout", stage="execute")
        return outcome, False

    def _inspect(self, context, inp, site: SiteRecord, operation: str, forward: dict[str, Any], artifact: dict[str, Any]) -> None:
        def reject(code: str, details: dict[str, Any] | None = None) -> None:
            raise _Early("rejected", AdapterError(code, details, stage="inspect").to_error())

        if site.state == "recovery_required":
            reject("recovery_required")
        if operation == "apply" and site.applied and site.applied["artifactId"] == artifact["artifactId"]:
            raise _Early("already_applied", None)
        if operation == "apply":
            self._verify_token(context, inp, site, artifact, reject)
        if operation == "rollback":
            if forward["artifactId"] not in site.applied_ids:
                reject("artifact_not_found")
            if not site.applied or site.applied["artifactId"] != forward["artifactId"]:
                reject("rollback_not_possible", {"reasonCode": "not_latest"})
            if not (isinstance(forward.get("inverse"), dict) and forward["inverse"]):
                reject("rollback_not_possible", {"reasonCode": "no_inverse"})
            if forward["risk"]["irreversibleSteps"] > 0:
                reject("rollback_not_possible", {"reasonCode": "irreversible_step"})
        try:
            self._plan_checks(site, artifact)
        except AdapterError as exc:
            reject(exc.code)
        result = self._evaluate(site, artifact, forward=operation == "apply")
        if result["verdict"] == "rejected":
            bad = next((s for s in result["steps"] if s["disposition"] in ("blocked", "unsupported")), None)
            if bad is None:  # H2 of Eldon's review of #1171: an empty forward whose inverse would widen
                reject("plan_rejected", {"reasonCode": "definition_conflict"})
            if bad.get("reasonCode") == "unsupported_step_kind" and operation == "apply":
                reject("unsupported_step_kind", {"stepSeq": bad["seq"], "reasonCode": bad["reasonCode"]})
            reject("plan_rejected", {"stepSeq": bad["seq"], "reasonCode": bad["reasonCode"]})
        if operation == "rollback":
            # Both founders (comments 8202827930 and 8202925967): a rollback may not answer `applied` while part of the
            # change stays; it is refused here, before any write, and says what the stored inverse would leave (5.7).
            left = self._undo_leaves(site, forward, artifact)
            if left:
                shown = [p for p in left if len(p) <= 256][:32]  # the error schema's bounds; `actual` counts them all
                reject("rollback_not_possible", {"reasonCode": "undo_incomplete", "fields": shown, "actual": len(left)})

        approvals = inp["approvals"]
        need = ["changeApproved"] if operation == "apply" else ["rollbackApproved"]
        if result["verdict"] == "needs_gate_approval":
            need.append("gateApproved")
        if operation == "apply" and artifact["risk"]["requiresTeamReview"]:
            need.append("teamReviewed")
        missing = [n for n in need if n not in approvals]
        if missing:
            reject("approval_missing", {"fields": ["/approvals/" + m for m in missing]})

    def _verify_token(self, context, inp, site: SiteRecord, artifact: dict[str, Any], reject: Callable[..., None]) -> None:
        token = inp["planToken"]
        issued = self.store.get_token_issued_at(site.tenant_id, token)
        expected = self._token(context["tenantId"], artifact["integrity"]["contentHash"], sha(self._export(site)))
        if issued is None or token != expected or self.now - issued > PLAN_TOKEN_TTL:
            reject("plan_token_invalid")

    def _execute_all(
        self,
        site: SiteRecord,
        artifact: dict[str, Any],
        steps: list[dict[str, Any]],
        pcs: list[dict[str, Any]],
        stages: list[dict[str, str]],
        finish: Callable[..., None],
        pre_hash: str,
        timed_out: dict[str, bool],
        op_id: str,
        lock_key: str,
        operation: str = "apply",
        counterpart: dict[str, Any] | None = None,
        guard: Callable[[], None] | None = None,
    ) -> None:
        if self._take_fault("prepare"):
            stages.append({"stage": "prepare", "status": "failed"})
            finish("failed_clean", AdapterError("engine_unavailable", stage="prepare").to_error())
            return

        # BPL-033: a read-only readiness check of the engine site before the first step, so a site that cannot take the
        # artifact fails clean here (nothing ran, contract 5.6) instead of compensating after earlier steps committed.
        check_ready = getattr(self.frappe_backend, "check_ready", None) if self.frappe_backend is not None else None
        rules = self._quarantined_rules(site, artifact["steps"])  # N4 of #1118: what each role write also hides
        start_rules = self._quarantined_rules(site)  # fix round 1 (M1): put aside before this run, for a compensation
        if callable(check_ready):
            try:
                check_ready(site.tenant_id, [self._engine_role_step(site, s, rules) for s in artifact["steps"]])
            except Exception as exc:
                code = getattr(exc, "code", None)
                details = getattr(exc, "details", None) if isinstance(code, str) else None  # the reason code, as on execute
                stages.append({"stage": "prepare", "status": "failed"})
                finish("failed_clean", AdapterError(code if isinstance(code, str) else "engine_unavailable",
                                                    details if isinstance(details, dict) else None, stage="prepare").to_error())
                return
        # Medium 1 of the review of #1128: what each role reads on the engine before the first write (closed fields, and
        # the types it holds rules on), so a compensation never leaves a role a closed field it could not read before.
        # A read that fails raises: no step ran, so the run ends failed_clean, engine_unavailable (`_run`).
        ruled = self._ruled_fields(site, artifact["steps"])
        held_ids = {r["id"] for r in site.config.get("roles") or [] if isinstance(r, dict) and isinstance(r.get("id"), str)}
        named_ids = {segs[1] for s in artifact["steps"]
                     if s["kind"].startswith("role.") and len(segs := _segs(s["pointer"])) == 2}
        read_roles = sorted(held_ids | named_ids)
        before_reads = self._closed_reads(site, read_roles, ruled)
        # Round 2: an apply keeps that read with its intent; a rollback may also give back what the plan it undoes found.
        intent = {"lockKey": lock_key, "operation": operation, "stepCount": len(artifact["steps"])}
        if operation == "apply":
            intent["closedReads"] = sorted(list(t) for t in before_reads[1]) if before_reads else []
            if isinstance(artifact.get("inverse"), dict) and artifact["inverse"]:
                intent["configBefore"] = self._undo_baseline(site)  # what the rollback of this apply must give back
        undone, saved, kept, rb_reads = [], None, [], before_reads
        if operation == "rollback" and counterpart is not None:
            # the apply this rollback undoes is marked undone with or without an engine read, so a later apply of the same
            # artifact keeps its own baseline (`_saved_baseline`); the saved read is used only where there is a read
            undone, saved = self._saved_reads(site.tenant_id, counterpart["artifactId"])
            if before_reads is not None:
                rb_reads = (before_reads[0], before_reads[1] | (saved or set()))

        self.store.save_prepare_intent(op_id, site.tenant_id, artifact["artifactId"], intent)
        journal: list[dict[str, Any]] = []
        stages.append({"stage": "prepare", "status": "done"})
        failure: AdapterError | None = None
        comp_fault = False

        if self._lock_hook:
            hook, self._lock_hook = self._lock_hook, None
            hook()

        for step, entry in zip(artifact["steps"], steps):
            seq = step["seq"]
            entry_j = {
                "artifactId": artifact["artifactId"],
                "seq": seq,
                "step": step,
                "executed": False,
                "before": self._read_prop(site, step),
            }
            journal.append(entry_j)
            if self._take_fault("deadline", seq):
                timed_out["v"] = True
            fault = self._take_fault("execute", seq)
            if fault:
                entry["status"] = "failed"
                failure = AdapterError("engine_unavailable", {"stepSeq": seq}, stage="execute")
                comp_fault = bool(fault["comp"])
                break
            if guard is not None:
                guard()  # before the step: a worker that lost its lease must not start one
            try:
                entry_j["legacyReport"] = self._legacy_report(site, step)  # slice 3: what compensation puts back
                gone = self._report_gone(site, step)  # #1115 M2 (b): read before the step
                self._exec(site, step, persist_storage=True, guard=guard, legacy_report=entry_j["legacyReport"],
                           backend_step=self._rollback_role_step(site, step, rules, operation, rb_reads, ruled, kept))
            except _LeaseLost:
                raise
            except Exception as exc:
                entry["status"] = "failed"
                err_code = getattr(exc, "code", None)
                err_details = getattr(exc, "details", None)
                if not isinstance(err_code, str):
                    err_code = "engine_unavailable"
                    err_details = {}
                failure = AdapterError(err_code, {"stepSeq": seq, **(err_details or {})}, stage="execute")
                if self.frappe_backend is not None:
                    comp_fault = err_code == "recovery_required" or not bool(getattr(exc, "side_effect_free", False))
                else:
                    comp_fault = err_code == "recovery_required"
                break
            entry_j["executed"] = True
            entry_j["wroteNothing"] = gone or self._writes_nothing(step)  # BPL-033 fix round 1 (M4): its undo writes nothing
            entry["status"] = "applied"
            # BPL-033: the durable journal lists a step only once it took effect (contract 15.1: a step that failed
            # before taking effect is not listed). The in-memory journal above already counts the step as executed, so
            # a journal write that fails now cannot hide it: fail closed, a human decides (ADR-0028).
            try:
                self.store.append_journal(site.tenant_id, artifact["artifactId"], seq, "execute")
            except _LeaseLost:
                raise
            except Exception:
                failure = AdapterError("recovery_required", {"stepSeq": seq}, stage="execute")
                comp_fault = True
                break

        stages.append({"stage": "execute", "status": "failed" if failure else "done"})
        doc = self._export(site)

        if not failure:
            fail_pc = next((f for f in self._faults if f["stage"] == "reconcile"), None)
            if fail_pc:
                self._faults.remove(fail_pc)
            for pc in artifact["postConditions"]:
                passed = self._evaluate_pc(doc, site.retained, pc)
                if fail_pc and (fail_pc["pc"] in (None, pc["id"])):
                    passed = False
                pcs.append({"id": pc["id"], "passed": passed})
                if not passed and failure is None:
                    failure = AdapterError("postcondition_failed", {"postConditionId": pc["id"]}, stage="reconcile")
                    comp_fault = bool(fail_pc and fail_pc["comp"])
            stages.append({"stage": "reconcile", "status": "failed" if failure else "done"})

        if failure:
            self._compensate(site, steps, stages, finish, journal, pre_hash, failure, comp_fault, counterpart, guard,
                             start_rules, (before_reads, ruled, read_roles))
            return

        # Round 2 of the fix of Medium 1 (#1128): a rollback that finished is read again, like a compensation; a role
        # that now reads a closed field it read neither before the rollback nor before the plan stops it before finalize.
        if operation == "rollback" and rb_reads is not None:
            opened = self._closed_reads(site, read_roles, ruled)[1] - rb_reads[1]
            if opened:
                _LOGGER.error("rollback opened a closed field: tenant=%s reads=%s", site.tenant_id, sorted(opened))
                site.state = "recovery_required"
                stages.append({"stage": "finalize", "status": "failed"})
                finish("recovery_required", AdapterError("recovery_required", stage="finalize").to_error())
                return

        if self._take_fault("finalize"):
            site.state = "recovery_required"
            stages.append({"stage": "finalize", "status": "failed"})
            finish("recovery_required", AdapterError("recovery_required", stage="finalize").to_error())
            return

        if operation == "apply":  # round 2: the read of this finished apply, for the rollback that undoes it
            self.store.save_prepare_intent(op_id, site.tenant_id, artifact["artifactId"], {**intent, "finalized": True})
        for undone_op, payload in undone:  # that read is spent: an apply of it again keeps its own
            self.store.save_prepare_intent(undone_op, site.tenant_id, counterpart["artifactId"], {**payload, "undone": True})
        if kept and saved is None:
            _LOGGER.warning("rollback kept a closed field hidden, no saved read of the plan it undoes: tenant=%s fields=%s",
                            site.tenant_id, sorted(set(kept)))
        if operation == "rollback":
            site.history.pop()
            site.applied = copy.deepcopy(site.history[-1]) if site.history else None
        else:
            site.applied = {
                "artifactId": artifact["artifactId"],
                "revision": copy.deepcopy(artifact["blueprint"]["target"]),
            }
            site.history.append(copy.deepcopy(site.applied))
        type_ptrs = [
            step["pointer"]
            for step in artifact["steps"]
            if step["kind"] == "field.set_property" and (step.get("params") or {}).get("property") == "/type"
        ]
        if type_ptrs:
            changed = site.config.setdefault("_typeChangedPointers", [])
            for ptr in type_ptrs:
                if ptr not in changed:
                    changed.append(ptr)
        site.applied_ids.add(artifact["artifactId"])
        stages.append({"stage": "finalize", "status": "done"})
        finish("applied", None, sha(self._export(site)))

    @staticmethod
    def _read_prop(site: SiteRecord, step: dict[str, Any]) -> Any:
        if step["kind"] != "settings.set":
            return None
        cur: Any = site.config["settings"].get(_segs(step["pointer"])[0], {})
        for seg in _segs(step["params"]["property"]):
            cur = cur.get(seg, _MISSING) if isinstance(cur, dict) else _MISSING
        return _MISSING if cur is _MISSING else copy.deepcopy(cur)

    @staticmethod
    def _undo_for(entry: dict[str, Any], counterpart: dict[str, Any] | None, used: set[int]) -> dict[str, Any]:
        step = entry["step"]
        if counterpart is not None:
            key = (step["pointer"], step["params"].get("property"))
            for cand in counterpart["steps"]:
                if id(cand) not in used and (cand["pointer"], cand["params"].get("property")) == key:
                    used.add(id(cand))
                    return cand
            raise RuntimeError("missing stored inverse step for " + step["pointer"])
        kind = step["kind"]
        if kind == "settings.set":
            params = {"property": step["params"]["property"]}
            if entry["before"] is not _MISSING:
                params["after"] = entry["before"]
            return {**step, "params": params}
        if kind.endswith(".add"):
            return {**step, "kind": kind[:-4] + ".quarantine"}
        if kind.endswith((".upsert", ".enable")):
            return {**step, "kind": kind.rsplit(".", 1)[0] + ".disable"}
        raise RuntimeError("no stored inverse for " + kind)

    def _compensate(
        self,
        site: SiteRecord,
        steps: list[dict[str, Any]],
        stages: list[dict[str, str]],
        finish: Callable[..., None],
        journal: list[dict[str, Any]],
        pre_hash: str,
        failure: AdapterError,
        comp_fault: bool,
        counterpart: dict[str, Any] | None,
        guard: Callable[[], None] | None = None,
        start_rules: list[tuple[str, str, set[str]]] = (),
        reads: tuple[Any, list[tuple[str, str, set[str], frozenset[str] | None]], list[str]] = (None, [], []),
    ) -> None:
        used: set[int] = set()
        before_reads, ruled, read_roles = reads
        # Fix round 1 (M1): the hides of every role the compensation writes on the engine. Its undo puts aside again what
        # this run added (a restore of a ruled field, or a first-time add), so the list as the site is at each undo
        # misses those fields: add the rules put aside before the run and the rules of the fields this run added (each
        # executed `field.add` / `entity.add`, read as its quarantine while the field is still in the record).
        added = [{**e["step"], "kind": e["step"]["kind"][:-4] + ".quarantine"} for e in journal
                 if e["executed"] and e["step"]["kind"] in ("field.add", "entity.add")]
        added_rules = self._quarantined_rules(site, added, with_retained=False)
        comp_rules = [*start_rules, *added_rules]
        rewritten: set[str] = set()
        try:
            for entry in reversed(journal):
                if comp_fault:
                    raise RuntimeError("compensation fault")
                status = next(s for s in steps if s["seq"] == entry["seq"])
                if entry["executed"]:
                    if guard is not None:
                        guard()
                    self.store.append_journal(site.tenant_id, entry["artifactId"], entry["seq"], "compensate")
                    legacy = entry.get("legacyReport")
                    # BPL-033 slice 3: an in-place fix of a legacy report is undone from what the journal kept, whatever
                    # the stored inverse holds at that pointer (another kind, another definition, or nothing).
                    undo = ({**entry["step"], "params": {"definition": copy.deepcopy(legacy)}} if legacy is not None
                            else self._undo_for(entry, counterpart, used))
                    retained = site.retained.get(undo["pointer"]) if undo["kind"].endswith((".add", ".upsert", ".enable")) else None
                    if retained is not None:
                        # BPL-033 (Eldon's D3 on #917): the record puts back the definition the site put aside, so the
                        # engine runs the undo with that one too, never the stored inverse's (a change of `provenance`
                        # alone never reaches the site, so the two can differ). Every execute check runs on it.
                        undo = {**undo, "params": {**(undo.get("params") or {}),
                                                   "definition": copy.deepcopy(retained["definition"])}}
                    # BPL-033 fix round 1 (M4): a step that wrote nothing on the engine (it already held the value) is
                    # undone on the record alone; the export-hash compare below still checks the record came back.
                    record_only = bool(entry.get("wroteNothing")) and (
                        undo["kind"] == entry["step"]["kind"]  # #1115 M2 (b): a removal of a report still gone
                        or (entry["step"]["kind"] == "report.disable" and self._report_gone(site, entry["step"])))
                    on_engine = None
                    if legacy is not None:
                        # The record gets back the definition it held (never the stored inverse's); the engine gets that
                        # report back on Sales Order, named, where the engine read before this run's write found it
                        # (`_legacy_report`). Columns and roles are rebuilt from that definition, as the old code built them.
                        on_engine = {**undo, "params": {"definition": {
                            **legacy, "entity": self.frappe_backend.NO_ENTITY_REPORT_TYPE}}}
                    # Fix round 2 (Eldon's change 2): the engine row must still be what the fix wrote (readers too),
                    # compared before the write and under the report engine's locks; a person's change since holds the run.
                    if on_engine is None:  # N4 of #1118: the role the engine gets back hides the quarantined ruled fields
                        on_engine = self._clamp_reads(
                            self._engine_role_step(site, undo, [*comp_rules, *self._quarantined_rules(site)]),
                            before_reads, ruled)
                        if undo["kind"] == "role.upsert" and not record_only:
                            rewritten.add(undo["pointer"])  # written on the engine just now, with those hides
                    self._exec(site, undo, persist_storage=not record_only, guard=guard, backend_step=on_engine,
                               legacy_report=entry["step"]["params"]["definition"] if legacy is not None else None)
                    status["status"] = "compensated"
                else:
                    status["status"] = "failed"
            self._rehide_added(site, added_rules, rewritten, guard, before_reads, ruled)
            if sha(self._export(site)) != pre_hash:
                raise RuntimeError("compensated state differs from pre-apply export")
            # Medium 1 of the review of #1128: read again; a closed field a role reads now and did not read before the
            # run fails the compensation closed (recovery_required), whatever path opened it. With no step that took
            # effect nothing on the engine changed, so a read that would fail there cannot strand the site.
            if before_reads is not None and any(e["executed"] for e in journal):
                after_reads = self._closed_reads(site, read_roles, ruled)
                opened = after_reads[1] - before_reads[1]
                if opened:
                    _LOGGER.error("compensation opened a closed field: tenant=%s reads=%s", site.tenant_id, sorted(opened))
                    raise RuntimeError("compensation opened a closed field")
                # L3 of the read of #1128: a read a role had before the run and lost in the compensation (a closed field
                # now hidden from it, or a type where it no longer holds a rule) is named in the log, ids only, as the
                # rollback names its own; the owner is not told (README).
                lost_reads, lost_types = before_reads[1] - after_reads[1], before_reads[0] - after_reads[0]
                if lost_reads or lost_types:
                    _LOGGER.warning("compensation left a role without a read it had before the run: tenant=%s reads=%s "
                                    "types=%s", site.tenant_id, sorted(lost_reads), sorted(lost_types))
        except _LeaseLost:
            raise
        except Exception:
            site.state = "recovery_required"
            stages.append({"stage": "compensate", "status": "failed"})
            finish("recovery_required", AdapterError("recovery_required", stage="compensate").to_error())
            return

        stages.append({"stage": "compensate", "status": "done"})
        finish("compensated", failure.to_error(), pre_hash)

    def _rehide_added(self, site: SiteRecord, added_rules: list[tuple[str, str, set[str]]], rewritten: set[str],
                      guard: Callable[[], None] | None, before_reads: Any = None,
                      ruled: list[tuple[str, str, set[str], frozenset[str] | None]] = ()) -> None:
        """Fix round 1 (M1, the run that fails before its role steps): a ruled field this run added is put aside again by
        the compensation and its column stays on the engine, but a role the record holds that the compensation did not
        write back was written before the field existed, so nothing on the engine hides it. Each such role with a grant
        on the field's engine type that the rule does not list is written again on the engine alone (the record is not
        changed), with the hides of `_engine_role_step`. A failed write fails the compensation closed."""
        if self.frappe_backend is None or not added_rules:
            return
        for held in [r for r in site.config.get("roles") or [] if isinstance(r, dict) and isinstance(r.get("id"), str)]:
            pointer = "/roles/" + held["id"].replace("~", "~0").replace("/", "~1")
            grants = {entity_to_doctype(p["entity"]) for p in held.get("permissions") or []
                      if isinstance(p, dict) and isinstance(p.get("entity"), str)}
            if pointer in rewritten or not any(
                    held["id"] not in allowed for e, _, allowed in added_rules if entity_to_doctype(e) in grants):
                continue
            step = {"seq": 0, "kind": "role.upsert", "pointer": pointer, "subject": {"kind": "role", "id": held["id"]},
                    "params": {"definition": copy.deepcopy(held)}}
            on_engine = self._engine_role_step(site, step, [*added_rules, *self._quarantined_rules(site)])
            if on_engine is not step:
                if guard is not None:
                    guard()
                self.frappe_backend.execute_step(site.tenant_id, self._clamp_reads(on_engine, before_reads, ruled))

    @staticmethod
    def _ruled_fields(site: SiteRecord, art_steps: list[dict[str, Any]] = ()
                      ) -> list[tuple[str, str, set[str], frozenset[str] | None]]:
        """Medium 1 of the review of #1128: every field with a `visibleToRoles` rule the site or this run can hold, live,
        put aside (`retained`) or added by a step of the artifact, as (entity id, field id, the role ids the rule lists
        (none for a rule that is not a list of ids), None, or for a field of an entity held as a child the entity ids that
        hold it, up the child-table relations: a reader of a holder reads it)."""
        ents: list[tuple[str, Any]] = []  # (entity id, entity definition)
        flds: list[tuple[str, Any]] = []  # (entity id, field definition)
        for e in site.config.get("entities") or []:
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                ents.append((e["id"], e))
        for pointer, held in site.retained.items():
            segs = _segs(pointer)
            if isinstance(held, dict) and segs[:1] == ["entities"] and len(segs) == 2:
                ents.append((segs[1], held.get("definition")))
            elif isinstance(held, dict) and segs[:1] == ["entities"] and len(segs) == 4 and segs[2] == "fields":
                flds.append((segs[1], held.get("definition")))
        for step in art_steps:
            segs, defn = _segs(step.get("pointer") or ""), (step.get("params") or {}).get("definition")
            if step.get("kind") == "entity.add" and len(segs) == 2:
                ents.append((segs[1], defn))
            elif step.get("kind") == "field.add" and len(segs) == 4:
                flds.append((segs[1], defn))
        holders: dict[str, set[str]] = {}
        children: set[str] = set()
        for eid, e in ents:
            if not isinstance(e, dict):
                continue
            if e.get("kind") == "child":
                children.add(eid)
            for fld in e.get("fields") if isinstance(e.get("fields"), list) else []:
                flds.append((eid, fld))
            for rel in e.get("relations") if isinstance(e.get("relations"), list) else []:
                if isinstance(rel, dict) and rel.get("kind") == "child_table" and isinstance(rel.get("target"), str):
                    holders.setdefault(rel["target"], set()).add(eid)
                    children.add(rel["target"])

        def held_by(eid: str) -> frozenset[str]:
            seen, todo = set(), [eid]
            while todo:
                for up in holders.get(todo.pop(), set()) - seen:
                    seen.add(up)
                    todo.append(up)
            return frozenset(seen)

        found: dict[tuple[str, str], tuple[str, str, set[str], frozenset[str] | None]] = {}
        for eid, fld in flds:
            vis = fld.get("visibleToRoles") if isinstance(fld, dict) else None
            if vis and isinstance(fld.get("id"), str):
                allowed = {r for r in vis if isinstance(r, str)} if isinstance(vis, list) else set()
                found.setdefault((eid, fld["id"]), (eid, fld["id"], allowed, held_by(eid) if eid in children else None))
        return list(found.values())

    def _closed_reads(self, site: SiteRecord, role_ids: list[str],
                      ruled: list[tuple[str, str, set[str], frozenset[str] | None]]
                      ) -> tuple[set[tuple[str, str]], set[tuple[str, str, str]]] | None:
        """Medium 1 of the review of #1128, read only: on the engine as it is now, the (role id, engine type) pairs where
        the role holds a rule, and the (role id, entity, field) triples of each ruled field (`_ruled_fields`) a role
        outside its rule reads: a rule of the role reads the level an engine field of it sits on (its own name, the
        contract's native field, its `custom_` column; a child entity's own type included), or, for a field held as a
        child, a holder's level 0. A type or
        column the engine does not hold is read by nobody, through a holder too (held point 3). None with no ruled field or no engine to read; an error is
        raised, never "not read"."""
        backend = self.frappe_backend
        session = getattr(backend, "_site_session", None)
        rule_rows = getattr(backend, "_rule_rows", None)
        if not ruled or not callable(session) or not callable(rule_rows):
            return None
        from change_engine.adapter.mapping import CONTRACT_NATIVE_FIELDS, EngineNameError, engine_role_name

        names: dict[str, str] = {}
        for rid in role_ids:
            try:
                names[rid] = engine_role_name(rid)
            except EngineNameError:
                continue  # not a role the engine can hold
        by_name = {v: k for k, v in names.items()}
        typed: set[tuple[str, str]] = set()
        closed: set[tuple[str, str, str]] = set()
        with session(site.tenant_id) as (f, _):
            cache: dict[str, Any] = {}

            def reads_on(doctype: str) -> tuple[Any, dict[str, set[int]]] | None:
                """(meta, {role id: the levels it reads}) on a type the engine holds, else None; each role with a rule
                there is noted in `typed`."""
                if doctype not in cache:
                    db = f.db
                    exists = db.table_exists(doctype) if hasattr(db, "table_exists") else db.exists("DocType", doctype)
                    if not exists:
                        cache[doctype] = None
                    else:
                        levels: dict[str, set[int]] = {}
                        for row in rule_rows(f, doctype):
                            rid = by_name.get(row["role"])
                            if rid is not None:
                                typed.add((rid, doctype))
                                if row["read"]:
                                    levels.setdefault(rid, set()).add(int(row["permlevel"]))
                        cache[doctype] = (f.get_meta(doctype), levels)
                return cache[doctype]

            for rid in names:  # the types each role writes a grant on, so a type it holds no rule on is known
                held = next((r for r in site.config.get("roles") or [] if isinstance(r, dict) and r.get("id") == rid), {})
                for perm in held.get("permissions") if isinstance(held.get("permissions"), list) else []:
                    if isinstance(perm, dict) and isinstance(perm.get("entity"), str):
                        reads_on(entity_to_doctype(perm["entity"]))
            for eid, fid, allowed, via in ruled:
                outside = [rid for rid in names if rid not in allowed]
                if not outside:
                    continue
                held_type = reads_on(entity_to_doctype(eid))  # a child entity's own type too, where a grant reads it
                if held_type is None:
                    continue
                meta, levels = held_type
                present = {d.fieldname for d in meta.fields if getattr(d, "fieldname", None)}
                here = present & {fid, CONTRACT_NATIVE_FIELDS.get((eid, fid)), _sanitize_custom_fieldname(fid)}
                if not here:  # held point 3 (second Low of review 6532130523): no column, read by nobody, holders too
                    continue
                holding = [reads_on(entity_to_doctype(h)) for h in sorted(via or ())]
                for rid in outside:
                    if any(h is not None and 0 in h[1].get(rid, set()) for h in holding):
                        closed.add((rid, eid, fid))
                at = {int(getattr(meta.get_field(fn), "permlevel", 0) or 0) for fn in here}
                for rid in outside:
                    if at & levels.get(rid, set()):
                        closed.add((rid, eid, fid))
        return typed, closed

    def _rollback_role_step(self, site: SiteRecord, step: dict[str, Any], rules: list[tuple[str, str, set[str]]],
                            operation: str, before: Any, ruled: list[tuple[str, str, set[str], frozenset[str] | None]],
                            kept: list[tuple[str, str, str]]) -> dict[str, Any]:
        """The step the engine is given on a forward run (`_engine_role_step`); on a rollback, also held to what each role
        read right before the rollback or right before the plan it undoes (round 2 of the fix of Medium 1 of #1128): a
        closed field it read at neither moment is hidden as well (noted in `kept`). A grant the plan took away comes back,
        except on a type that holds a closed field as a child the role read at neither moment."""
        out = self._engine_role_step(site, step, rules)
        return self._clamp_reads(out, before, ruled, drop=False, kept=kept) if operation == "rollback" else out

    def _saved_reads(self, tenant_id: str, artifact_id: str
                     ) -> tuple[list[tuple[str, dict[str, Any]]], set[tuple[str, str, str]] | None]:
        """Round 2 of the fix of Medium 1 of #1128: the closed fields each role read right before the apply of this
        artifact that finished and is not yet undone, from its prepare intent (this tenant's only), with those intents.
        Several (none expected): only what all of them found. None when there is none (an apply from before this
        change) or a row does not read as written: the rollback then holds to the read right before it alone."""
        chosen: list[tuple[str, dict[str, Any]]] = []
        saved: set[tuple[str, str, str]] | None = None
        for op, raw in self.store.prepare_intents(tenant_id, artifact_id):
            try:
                payload = json.loads(raw)
            except (TypeError, ValueError):
                return [], None
            if not isinstance(payload, dict):
                return [], None
            if payload.get("finalized") is not True or payload.get("undone"):  # only an apply that finished is marked
                continue
            reads = payload.get("closedReads")
            if not isinstance(reads, list) or not all(
                    isinstance(r, list) and len(r) == 3 and all(isinstance(x, str) for x in r) for r in reads):
                return [], None
            got = {(r[0], r[1], r[2]) for r in reads}
            saved = got if saved is None else saved & got
            chosen.append((op, payload))
        return chosen, saved

    @classmethod
    def _undo_baseline(cls, site: SiteRecord) -> dict[str, Any]:
        """BPL-033, both founders (comments 8202827930 and 8202925967): what the record holds before an apply, kept with
        its prepare intent for the rollback that undoes it. Each setting document, and each section's elements by id (a
        list: a site may hold two of one id), without an element's `provenance`, which the compiler skips (contract 9.3)
        so the record keeps an older one. The `i18n` glossary and keys that start with `_` stay: no compiled step carries
        them and the adapter puts none on an element, so they differ only where a hand-made step changed them (fix round
        1 of #1188, Low 1)."""
        cfg = site.config
        settings = cfg.get("settings") if isinstance(cfg.get("settings"), dict) else {}
        out: dict[str, Any] = {"settings": {n: copy.deepcopy(settings[n]) for n in SETTINGS if n in settings}}
        for section in SECTION_OF.values():
            by_id: dict[str, list[Any]] = {}
            for e in cfg.get(section) or []:
                if isinstance(e, dict):  # an element without a string id (none expected) is counted under "", not skipped
                    kept = {k: v for k, v in e.items() if k != "provenance"}
                    eid = e["id"] if isinstance(e.get("id"), str) else ""
                    by_id.setdefault(eid, []).append(cls._unordered_lists(section, copy.deepcopy(kept)))
            out[section] = by_id
        return out

    # The keyed lists inside an element whose order bpdiff does not count (contract 9.3: a reorder there gives no step,
    # so the record keeps the old order while a later inverse carries the new one), by section, with their keys.
    _UNORDERED = {"entities": {"components": ("component",), "relations": ("id",)},
                  "workflows": {"transitions": ("id",)}, "roles": {"permissions": ("entity",)},
                  "approvals": {"conditions": ("field", "op")}, "reports": {"filters": ("field",)}}

    @classmethod
    def _unordered_lists(cls, section: str, node: dict[str, Any]) -> dict[str, Any]:
        """`node` with the lists of `_UNORDERED` (and each transition's guards) in one sorted order, for comparing."""
        def by_key(items: Any, keys: tuple[str, ...]) -> Any:
            if not isinstance(items, list):
                return items
            return sorted(items, key=lambda x: (tuple(str(x.get(k)) for k in keys) if isinstance(x, dict) else (),
                                                json.dumps(x, sort_keys=True, default=str)))

        for name, keys in cls._UNORDERED.get(section, {}).items():
            if name in node:
                node[name] = by_key(node[name], keys)
        if section == "workflows" and isinstance(node.get("transitions"), list):
            for t in node["transitions"]:
                if isinstance(t, dict) and "guards" in t:
                    t["guards"] = by_key(t["guards"], ("field", "op"))
        return node

    @staticmethod
    def _keyed(items: Any, key: str) -> dict[str, Any] | None:
        """A list of elements by their key (fields and relations by `id`, options by `value`, 9.3); None when an item has
        no such key or two share one (then the list is compared whole)."""
        if not isinstance(items, list):
            return {} if items is None else None
        out = {str(x[key]): x for x in items if isinstance(x, dict) and isinstance(x.get(key), (str, int))}
        return out if len(out) == len(items) else None

    @classmethod
    def _left_behind(cls, before: dict[str, Any], after: dict[str, Any], now: dict[str, Any] | None = None,
                     moved: frozenset[str] = frozenset()) -> list[str]:
        """The pointers where `after` differs from `before` (two `_undo_baseline` values): a setting document, an element
        added and still active, gone, or changed; inside an entity both sides hold once, each field or relation that
        differs, and the entity itself when anything else of it differs. Order counts only for a field or option list the
        forward moved itself (`moved`: its reorders without `derivedFrom`) and the undo left as the forward left it (`now`,
        the record before the undo): a restored element at its former index, a derived reorder, or a relation list (5.8
        sorts it) is no leftover. `retained` is part of neither side, so what an undo puts aside is never counted."""
        def keys(items: Any, key: str) -> list[str]:
            return [str(x.get(key)) for x in items if isinstance(x, dict)] if isinstance(items, list) else []

        def moved_back(lst: str, kb: list[str], ka: list[str], kn: list[str]) -> bool:
            """False only for a list the forward moved whose shared keys the undo left in the forward's order."""
            both = set(kb) & set(ka)
            pick = lambda ks: [k for k in ks if k in both]  # noqa: E731
            return lst not in moved or pick(ka) == pick(kb) or pick(ka) != pick(kn)

        def unordered(x: Any) -> Any:  # a field with its options by `value`; their order is judged by `moved_back`
            opts = cls._keyed(x.get("options"), "value") if isinstance(x, dict) else None
            return x if opts is None else {**x, "options": opts}

        left = [f"/{n}" for n in sorted(set(before["settings"]) | set(after["settings"]))
                if before["settings"].get(n) != after["settings"].get(n)]
        for section in SECTION_OF.values():
            b, a, n = before.get(section) or {}, after.get(section) or {}, (now or {}).get(section) or {}
            for eid in sorted(set(b) | set(a)):
                ptr = f"/{section}/{eid}"
                if section != "entities" or len(b.get(eid) or []) != 1 or len(a.get(eid) or []) != 1:
                    left += [ptr] if b.get(eid) != a.get(eid) else []
                    continue
                eb, ea = b[eid][0], a[eid][0]
                en = n[eid][0] if len(n.get(eid) or []) == 1 else {}
                own = [k for k in set(eb) | set(ea) if k not in ("fields", "relations") and eb.get(k) != ea.get(k)]
                subs = [ptr] if own else []
                for part in ("fields", "relations"):
                    mb, ma = cls._keyed(eb.get(part), "id"), cls._keyed(ea.get(part), "id")
                    if mb is None or ma is None:  # an item without an id, or two of one id: the list as a whole
                        subs += [ptr] if eb.get(part) != ea.get(part) and ptr not in subs else []
                        continue
                    mn = cls._keyed(en.get(part), "id") or {}
                    for x in sorted(set(mb) | set(ma)):
                        xb, xa, xn = mb.get(x), ma.get(x), mn.get(x) or {}
                        lst = f"{ptr}/fields/{x}/options"
                        if unordered(xb) != unordered(xa) or part == "fields" and isinstance(xb, dict) and isinstance(
                                xa, dict) and not moved_back(lst, keys(xb.get("options"), "value"),
                                                              keys(xa.get("options"), "value"), keys(xn.get("options"), "value")):
                            subs.append(f"{ptr}/{part}/{x}")
                    if part == "fields" and not moved_back(f"{ptr}/fields", list(mb), list(ma), keys(en.get("fields"), "id")):
                        subs.append(f"{ptr}/fields")
                left += subs
        return left

    # `_saved_baseline` when a row of the apply is there but does not read as written (fix round 1 of #1188, Medium 1)
    _UNREADABLE: Any = object()

    def _saved_baseline(self, tenant_id: str, artifact_id: str) -> Any:
        """The `_undo_baseline` the apply of this artifact kept, from its prepare intent (this tenant's only). The finished
        apply not yet undone decides; with none, a finished apply marked undone (the mark is written just before the
        rollback's last write of the site, so a stop in between leaves the site on the change). None only when no row
        carries a record: an apply from before this rule (contract 5.7, 0.4.3 note). `_UNREADABLE` (fix round 1 of #1188,
        Medium 1) when a row does not parse or is no document, when a row carries a record but none is of a finished
        apply, when two such records differ, or when the record is not of the shape `_undo_baseline` writes."""
        live: list[Any] = []
        spent: list[Any] = []
        carried = False
        for _op, raw in self.store.prepare_intents(tenant_id, artifact_id):
            try:
                payload = json.loads(raw)
            except (TypeError, ValueError):
                return self._UNREADABLE
            if not isinstance(payload, dict):
                return self._UNREADABLE
            if "configBefore" not in payload:
                continue
            carried = True
            if payload.get("finalized") is True:
                (spent if payload.get("undone") else live).append(payload["configBefore"])
        found = live or spent
        if not found:
            return self._UNREADABLE if carried else None
        if any(b != found[0] for b in found):
            return self._UNREADABLE
        base = found[0]
        ok = isinstance(base, dict) and isinstance(base.get("settings"), dict) and all(
            isinstance(base.get(s), dict) and all(isinstance(v, list) and all(isinstance(x, dict) for x in v)
                                                  for v in base[s].values()) for s in SECTION_OF.values())
        return base if ok else self._UNREADABLE

    def _undo_leaves(self, site: SiteRecord, forward: dict[str, Any], inverse: dict[str, Any]) -> list[str]:
        """What the stored inverse of `forward` would leave of it, before any write (contract 5.7, since 0.4.3): the
        inverse run on a copy of the record and the end compared with the record the forward's apply kept
        (`_saved_baseline`). An inverse step that cannot run on the copy gives its own pointer (the undo would stop
        there; the rollback's own plan refuses that first, so this is a fail-closed backstop). A kept record that does
        not read as written: every pointer the forward touched (never empty), since none can be shown back. An apply from
        before this rule kept nothing; then a forward step counts as left when no inverse step names its pointer (a
        setting by pointer and property), and an inverse step that may give access (`_may_give`) counts as left too,
        since without the record nothing shows it gives no more than before the forward (fail closed, BPL-033), and so
        does an undo step that brings back an element an earlier change put aside (`_brought_back_from_earlier`). A wrong
        undo step of a kind known to give none, at the right pointer or as an extra step, is not caught then. This compares
        the adapter's record, not a read of the engine."""
        steps = inverse.get("steps") if isinstance(inverse.get("steps"), list) else []
        base = self._saved_baseline(site.tenant_id, forward["artifactId"])

        def key(step: dict[str, Any]) -> tuple[str, Any]:
            prop = (step.get("params") or {}).get("property") if step.get("kind") == "settings.set" else None
            return step.get("pointer"), prop if isinstance(prop, str) else None

        if base is self._UNREADABLE:
            return list(dict.fromkeys(f"{ptr}{prop or ''}" for ptr, prop in map(key, forward["steps"]))) or ["/"]
        if base is None:
            named = {key(s) for s in steps if isinstance(s, dict)}
            return list(dict.fromkeys([*(f"{ptr}{prop or ''}" for ptr, prop in map(key, forward["steps"])
                                         if (ptr, prop) not in named),
                                       *(f"{ptr}{prop or ''}" for ptr, prop in map(key, filter(self._may_give, steps))),
                                       *self._brought_back_from_earlier(site, forward, steps)]))
        trial = copy.deepcopy(site)
        for step in steps:
            try:
                self._exec(trial, step, persist_storage=False)
            except Exception:  # noqa: BLE001 - fail closed: the undo stops here and leaves the rest
                return [step["pointer"] if isinstance(step.get("pointer"), str) else "/"]
        moved = frozenset(s["pointer"] for s in forward["steps"]
                          if s.get("kind") in ("field.reorder", "option.reorder") and not s.get("derivedFrom"))
        return self._left_behind(base, self._undo_baseline(trial), self._undo_baseline(site), moved)

    @staticmethod
    def _brought_back_from_earlier(site: SiteRecord, forward: dict[str, Any], steps: list[Any]) -> list[str]:
        """L3 of the second read of #1222 (an apply with no saved record): the pointers of undo steps that bring back an
        element the record holds put aside (`retained`) that no step of this forward put aside, so an earlier change did.
        Each counts as left: without the record nothing shows that the forward's undo should bring it back."""
        aside = {s.get("pointer") for s in forward["steps"]
                 if isinstance(s, dict) and str(s.get("kind") or "").endswith((".quarantine", ".disable"))}
        return [s["pointer"] for s in steps if isinstance(s, dict) and isinstance(s.get("pointer"), str)
                and str(s.get("kind") or "").endswith((".add", ".upsert", ".enable"))
                and s["pointer"] in site.retained and s["pointer"] not in aside]

    # L2 of the first read of #1222: the undo step kinds known to give no access (`_may_give`); every other kind counts.
    _GIVES_NONE = frozenset({
        "role.disable", "report.disable", "location.upsert", "location.disable", "field.add", "field.quarantine",
        "field.reorder", "option.add", "option.quarantine", "option.reorder", "relation.add", "relation.set_property",
        "relation.quarantine", "entity.quarantine", "settings.set"})
    # the `field.set_property` properties known to give no access; any other one (a rule, `readOnly`, `hidden`, a link
    # `target`, `computed`) counts
    _PROPERTIES_GIVE_NONE = frozenset({
        "labels", "required", "default", "options", "type", "unique", "maxLength", "precision", "min", "max"})

    @classmethod
    def _may_give(cls, step: Any) -> bool:
        """An undo step that may give access: every kind but those known to give none (`_GIVES_NONE`), so a kind added
        later, or one this list does not know, counts (fail closed). Known to give access: a role (its grants and record
        scope), a workflow or an approval (a guard), a report (its readers), an entity (its fields' rules are judged on a
        forward run only), a component. Switching a role or a report off gives none. A field or relation brought back
        (`.add`) is not counted here: a restore must equal the definition it was put aside with, else its own plan refuses
        it (`definition_conflict`); one an earlier change put aside counts in `_brought_back_from_earlier`. A
        `field.set_property` counts unless its property is known to give none (`_PROPERTIES_GIVE_NONE`). A step that does
        not read as a step counts."""
        if not isinstance(step, dict) or not isinstance(step.get("kind"), str):
            return True
        kind, params = step["kind"], step.get("params") if isinstance(step.get("params"), dict) else {}
        if kind == "field.set_property":
            return _property_head(params.get("property")) not in cls._PROPERTIES_GIVE_NONE
        return kind not in cls._GIVES_NONE

    @staticmethod
    def _clamp_reads(step: dict[str, Any], before: tuple[set[tuple[str, str]], set[tuple[str, str, str]]] | None,
                     ruled: list[tuple[str, str, set[str], frozenset[str] | None]], drop: bool = True,
                     kept: list[tuple[str, str, str]] | None = None) -> dict[str, Any]:
        """Medium 1 of the review of #1128: the role a compensation gives the engine never reads a closed field it did not
        read before the run. Per grant: on a type where the role held no rule before the run (the engine withheld the
        grant, or it had none), the grant is left out, so the role again holds no rule there (this also covers a field
        held as a child read through its holder); on a type where it held one, each ruled field there that the
        role is outside of and did not read is hidden as well (named in `_quarantinedHides`, so a hide whose field the
        type does not hold is dropped, never withholding the grant). A grant on a type that holds a closed field as a
        child the role is outside of and did not read is left out too: a hide there cannot close it. `drop=False` (a
        rollback) keeps every other grant; `kept` collects what each role is kept from (an added hide, a grant left out
        for a child's field; a grant without read writes nothing on the engine anyway). Only the engine's step changes; the record
        keeps the role as written. Any other step, or no reading taken before the run: the step itself."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        defn = params.get("definition")
        if before is None or step.get("kind") != "role.upsert" or not isinstance(defn, dict) \
                or not isinstance(defn.get("permissions"), list):
            return step
        typed, closed = before
        rid, perms, changed = defn.get("id"), [], False
        for perm in defn["permissions"]:
            if not isinstance(perm, dict) or not isinstance(perm.get("entity"), str):
                perms.append(perm)  # the engine backend refuses it: the compensation fails closed
                continue
            doctype = entity_to_doctype(perm["entity"])
            through = [(rid, eid, fid) for eid, fid, allowed, via in ruled  # a hide here cannot close a child's field
                       if via is not None and doctype in {entity_to_doctype(h) for h in via} and rid not in allowed
                       and (rid, eid, fid) not in closed]
            if (drop and (rid, doctype) not in typed) or through:
                if kept is not None:
                    kept.extend(through)
                changed = True
                continue
            hidden = perm.get("hiddenFields") or []
            if isinstance(hidden, list):
                extra = [fid for eid, fid, allowed, _via in ruled if entity_to_doctype(eid) == doctype
                         and rid not in allowed and (rid, eid, fid) not in closed and fid not in hidden]
                extra = list(dict.fromkeys(extra))
                if extra:
                    if kept is not None:
                        kept.extend((rid, perm["entity"], fid) for fid in extra)
                    soft = perm.get("_quarantinedHides") if isinstance(perm.get("_quarantinedHides"), list) else []
                    perm = {**perm, "hiddenFields": [*hidden, *extra], "_quarantinedHides": [*soft, *extra]}
                    changed = True
            perms.append(perm)
        return {**step, "params": {**params, "definition": {**defn, "permissions": perms}}} if changed else step

    # ------------------------------------------------------------------ members
    def _op_sync_members(self, context, inp, site, audit):
        # Contract 5.9 "Each member once" (ADP-C-084): a memberRef listed twice refuses the whole call before the site
        # look-up, the key and the version, so neither the key nor the `syncVersion` is used up and no entry can undo
        # another (a removal followed by an active entry of the same member).
        refs = [m.get("memberRef") if isinstance(m, dict) else None for m in inp.get("members") or []]
        if len(refs) != len(set(map(repr, refs))):
            raise AdapterError("invalid_request", {"fields": ["/members/memberRef"]})
        site = self._need_site(site)
        tenant = site.tenant_id
        op_id = self._new_id("op")
        status, stored = self._acquire(tenant, "sync_members", inp, op_id)
        if status == "replay":
            return stored, True
        try:
            # One sync per tenant at a time: the row lock on the site is held until the commit, and the members are read
            # after it. Two calls with different keys therefore cannot both start from the same snapshot, and a later
            # one cannot overwrite (for example re-enable) what an earlier one committed.
            with self.store.transaction():
                self.store.lock_site_row(tenant)
                site = self._need_site(self._canonical_site(self.store.get_site(tenant)))  # re-read now that the key and the row lock are ours
                if inp["syncVersion"] <= site.sync_version:
                    raise AdapterError("stale_sync_version")

                # Every roleId, a paused member's as well, must be an active role (contract 5.9, ADP-C-064): a paused member
                # listed with a role that has left the configuration refuses the call; the sender lists it with no role.
                active_roles = {e["id"] for e in site.config["roles"]}
                unknown = sorted({r for m in inp["members"] for r in m["roleIds"] if r not in active_roles})
                if unknown:
                    raise AdapterError("unknown_role", {"fields": ["/members/roleIds"]})
                # ERP-008 S2 (RM-015, DENY-34; ADR-0039 items 4 and 14): every role set an active member is given is
                # planned before anything is written; different scopes on one shared type, empty place values or any
                # other planner refusal refuse the WHOLE call (all or nothing per call, contract 5.9), so no member is
                # half written and no right widens. A paused member, or one left with no role, is never judged, so a
                # call that only pauses or removes members is never refused for a conflict. A mixed call is refused
                # whole, pauses and removals included: the sender sends those first on their own, as a `delta` call
                # (review 6567858383 M2). Two ranges on one engine type answer `scope_conflict` (contract 5.9, ADP-C-082)
                # with `fields` `/members/roleIds` and EVERY such member of the call in `conflicts`, sorted by memberRef.
                # Any other planner refusal stays `invalid_request` with the planner's code in `reasonCode` and names
                # the first refused member by its index in `members`; it is answered before a `scope_conflict` (5.9
                # does not rank the two).
                # Planned from the STORED roles (`site.config`), never from the step the engine was given: that step can
                # carry the engine-only key `_quarantinedHides`, which the planner refuses (review 6567657782 on #1203).
                # Place values are held to the id grammar here, as the gateway holds them (the planner checks only that
                # each names an applied place).
                active = [(i, m) for i, m in enumerate(inp["members"]) if m["status"] == "active"]
                odd = {r["id"] for r in site.config["roles"] if isinstance(r.get("scope"), dict)
                       and isinstance(r["scope"].get("values"), list)
                       and not all(is_valid_entity_id(v) for v in r["scope"]["values"])}
                for i, m in active:
                    if odd & set(m["roleIds"]):
                        raise AdapterError("invalid_request", {"fields": [f"/members/{i}/roleIds"], "reasonCode": "config_unreadable"})
                judged: dict[tuple[str, ...], str | None] = {}
                conflicts: dict[str, list[str]] = {}
                ranged: dict[tuple[str, ...], list[str]] = {}
                for i, m in active:
                    role_set = tuple(sorted(m["roleIds"]))
                    if role_set and role_set not in judged:
                        try:
                            plan_member(site.config, list(role_set))
                            judged[role_set] = None
                        except ScopeRefusal as exc:
                            judged[role_set] = exc.code
                    if judged.get(role_set) == "scope_conflict":
                        if role_set not in ranged:
                            ranged[role_set] = _ranged_entities(site.config, role_set)
                        conflicts[m["memberRef"]] = ranged[role_set]
                    elif judged.get(role_set):
                        raise AdapterError("invalid_request", {"fields": [f"/members/{i}/roleIds"], "reasonCode": judged[role_set]})
                if conflicts:
                    raise AdapterError("scope_conflict", {"fields": ["/members/roleIds"], "conflicts": [
                        {"memberRef": ref, "entities": conflicts[ref][:100]} for ref in sorted(conflicts)]})
                # ERP-008 S2 (review 6567356399): "no place limit" is no right to a type. Every entity a held role grants
                # passes the engine allowlist (`_grant_doctype`) before anything is written; a refusal changes nobody.
                held = sorted({r for m in inp["members"] if m["status"] == "active" for r in m["roleIds"]})
                if held and self.frappe_backend is not None:
                    by_id = {r["id"]: r for r in site.config["roles"]}
                    self.frappe_backend.check_role_grants(tenant, {r: [p.get("entity") for p in by_id[r].get("permissions") or []
                                                                       if isinstance(p, dict)] for r in held})

                members = self.store.get_members(tenant)
                created = updated = disabled = unchanged = 0
                listed: set[str] = set()
                for m in inp["members"]:
                    listed.add(m["memberRef"])
                    new = {
                        "status": m["status"],
                        "roleIds": sorted(m["roleIds"]),
                        "displayName": m.get("displayName"),
                        "canAuthenticate": False,
                        "emailSent": False,
                    }
                    old = members.get(m["memberRef"])
                    if old is None:
                        created += 1
                    elif (
                        old["status"] == new["status"]
                        and old["roleIds"] == new["roleIds"]
                        and old["displayName"] == new["displayName"]
                    ):
                        unchanged += 1
                    else:
                        updated += 1
                        disabled += int(old["status"] == "active" and new["status"] == "disabled")
                    members[m["memberRef"]] = new

                if inp["mode"] == "full":
                    for ref, member in members.items():
                        if ref not in listed and member["status"] == "active":
                            member["status"] = "disabled"
                            disabled += 1

                result = {
                    "syncVersion": inp["syncVersion"],
                    "created": created,
                    "updated": updated,
                    "disabled": disabled,
                    "unchanged": unchanged,
                }
                # version (compare and set), members and key commit together; a lost key rolls all three back
                self._complete_or_refuse(tenant, "sync_members", inp, op_id, result)
                if not self.store.set_sync_version(tenant, inp["syncVersion"]):
                    raise AdapterError("stale_sync_version")
                self.store.replace_members(tenant, members)
                # BPL-033: the engine Users are written last, after both compare-and-set checks passed. The engine commits
                # on its own connection, so a lost key found after that write would leave Users (and their roles) the
                # store rolled back; a failed engine write raises here and rolls the three store writes back.
                if self.frappe_backend is not None:
                    self.frappe_backend.sync_members(tenant, inp["members"], inp["mode"], members)
            site.sync_version = inp["syncVersion"]
            self._repair_state_copy(tenant)  # the store has committed: mirror it (compare-and-set, never an older state)
            return result, False
        except BaseException:
            self._release_on_error(tenant, "sync_members", inp, op_id)
            raise


def _ranged_entities(config: dict[str, Any], role_set: tuple[str, ...]) -> list[str]:
    """The Blueprint entities on which two roles of `role_set` give different ranges (contract 5.9), judged as
    `plan_member` judges them: by engine type, so entities kept in one engine record count as one and every Blueprint
    id of that record that one of these roles grants is named (review M2). Sorted by id."""
    roles = {r["id"]: r for r in config["roles"]}
    keys: dict[str, set[tuple[str, frozenset[str]]]] = {}
    entities: dict[str, set[str]] = {}
    for rid in role_set:
        values = roles[rid]["scope"].get("values") or ()
        for v in plan_role(config, rid):
            keys.setdefault(v.doctype, set()).add((v.scope, frozenset(values) if v.scope in PLACE_KINDS else frozenset()))
            entities.setdefault(v.doctype, set()).add(v.entity)
    return sorted({e for doctype, found in keys.items() if len(found) > 1 for e in entities[doctype]})


__all__ = [
    "ADAPTER_ID",
    "ADAPTER_VERSION",
    "AdapterError",
    "ChangeEngineAdapter",
    "HooksDisabled",
]
