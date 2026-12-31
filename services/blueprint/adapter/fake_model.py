"""What the in-memory fake adapter (fake.py) is made of: its lists, errors, pointers and one site's state."""
from __future__ import annotations

import copy
from typing import Any

PLAN_TOKEN_TTL = 900
RETRYABLE = {"site_not_ready", "plan_token_invalid", "concurrent_change", "timeout", "engine_unavailable"}

STEP_KINDS = {  # kind -> (support, phase)
    "settings.set": "supported", "component.enable": "supported", "component.configure": "supported",
    "component.disable": "supported", "location.upsert": "supported", "location.disable": "supported",
    "entity.add": "supported", "entity.set_property": "supported", "entity.quarantine": "supported",
    "field.add": "supported", "field.set_property": "supported", "field.reorder": "supported",
    "field.quarantine": "supported", "option.add": "supported", "option.reorder": "supported",
    "option.quarantine": "supported", "relation.add": "supported", "relation.set_property": "supported",
    "relation.quarantine": "supported", "binding.add": "unsupported", "binding.set_property": "unsupported",
    "binding.disable": "unsupported", "role.upsert": "gated", "role.disable": "gated",
    "workflow.upsert": "supported", "workflow.disable": "supported", "approval.upsert": "supported",
    "approval.disable": "supported", "report.upsert": "supported", "report.disable": "supported",
}
# Protected subjects (ledger, tax, audit, identity). Fixture list; who owns it is open question 16.6.
PROTECTED_ENTITIES = {"general_ledger", "tax_ledger", "audit_log", "user_account", "session_token"}
SEMANTIC_PROPS = {"/type", "/unique", "/indexed", "/precision", "/maxLength", "/required", "/computed"}

SECTION_OF = {"component": "components", "location": "locations", "entity": "entities", "role": "roles",
              "workflow": "workflows", "approval": "approvals", "report": "reports"}
SETTINGS = ("company", "compliance", "i18n")  # exportedProperties keys: settings_company, settings_compliance, settings_intl (contract 5.1)
EXPORTED = {
    "settings_company": ["legalName", "tradeName", "country", "crNumber", "vatNumber", "sizeBand", "industry", "languages", "locale"],
    "settings_compliance": ["country", "countryPack", "eInvoicing", "vat", "hijriDisplay", "documentLanguages", "payroll"],
    "settings_intl": ["defaultLocale", "labelOverrides"],
    "component": ["id", "versionRange"],
    "location": ["id", "kind", "labels", "city"],
    "entity": ["id", "labels", "kind", "numbering", "workflow", "fields", "relations"],
    "field": ["id", "type", "required", "unique", "indexed", "maxLength", "precision", "min", "max", "options",
              "target", "computed", "readOnly", "labels"],
    "relation": ["id", "labels", "target", "kind"],
    "role": ["id", "labels", "function", "scope", "permissions", "isAdmin"],
    "workflow": ["id", "entity", "labels", "states", "transitions"],
    "state": ["id", "kind", "locksEditing", "labels"],
    "transition": ["id", "from", "to", "actionLabels", "allowedRoles", "guards"],
    "approval": ["id", "labels", "appliesTo", "conditions", "steps", "selfApproval"],
    "report": ["id", "kind", "labels", "entity", "metrics", "filters", "visibleToRoles"],
}
CHILDREN = {"entity": {"fields": "field", "relations": "relation"}, "workflow": {"states": "state", "transitions": "transition"}}
ORDERED = {"fields", "options", "states", "steps", "metrics"}  # order-significant collections (5.8)
FORBIDDEN_DETAIL_KEYS = {"stepSeq", "pointer", "postConditionId", "reasonCode", "fields", "limit", "allowed", "actual", "supported", "conflicts"}


_ULID = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid(n: int) -> str:
    out = ""
    for _ in range(26):
        out = _ULID[n % 32] + out
        n //= 32
    return out


class AdapterError(Exception):
    def __init__(self, code: str, details: dict | None = None, stage: str = "validate", retry_after_ms: int | None = None):
        super().__init__(code)
        self.code, self.details, self.stage, self.retry_after_ms = code, details or {}, stage, retry_after_ms

    def to_error(self) -> dict:
        err: dict = {"code": self.code, "messageKey": "errors.adapter." + self.code,
                     "retryable": self.code in RETRYABLE, "stage": self.stage}
        if self.retry_after_ms is not None:
            err["retryAfterMs"] = self.retry_after_ms
        if self.details:
            err["details"] = self.details
        return err


class HooksDisabled(Exception):
    """Raised when a test hook is called on a build without test hooks (ADP-C-069)."""


def _esc(seg: Any) -> str:
    return str(seg).replace("~", "~0").replace("/", "~1")


def _fields_of(errors) -> list[str]:
    fields = set()
    for e in errors:
        base = "".join("/" + _esc(p) for p in e.absolute_path)
        if e.validator == "additionalProperties" and isinstance(e.instance, dict):
            known = set(e.schema.get("properties", {}))
            for k in e.instance:
                if k not in known:
                    fields.add(base + "/" + _esc(k))
        else:
            fields.add(base or "/")
    return sorted(f[:256] for f in fields)[:32]


def _key(elem: dict) -> str:
    """Key of a collection element: `id`, `value` for select options (Blueprint), `order` for approval steps."""
    return str(elem.get("id", elem.get("value", elem.get("order"))))


def _walk(node: Any, segs: list[str]) -> Any:
    """Resolve id-based pointer segments. Returns _MISSING when absent."""
    for seg in segs:
        if isinstance(node, dict):
            if seg not in node:
                return _MISSING
            node = node[seg]
        elif isinstance(node, list):
            hit = [x for x in node if isinstance(x, dict) and _key(x) == seg]
            if not hit:
                return _MISSING
            node = hit[0]
        else:
            return _MISSING
    return node


class _Missing:
    def __repr__(self):
        return "MISSING"


_MISSING = _Missing()


def _segs(pointer: str) -> list[str]:
    return [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]


def _project(kind: str, node: dict) -> dict:
    out = {}
    for key in EXPORTED[kind]:
        if key in node:
            value = copy.deepcopy(node[key])
            child = CHILDREN.get(kind, {}).get(key)
            if child:
                value = _sorted_children(key, [_project(child, c) for c in value])
            out[key] = value
    return out


def _sorted_children(name: str, items: list) -> list:
    return items if name in ORDERED else sorted(items, key=lambda x: str(x.get("id", "")))


def _set_path(doc: dict, prop: str, params: dict) -> None:
    segs = _segs(prop)
    cur = doc
    for s in segs[:-1]:
        cur = cur.setdefault(s, {})
    if "after" in params:
        cur[segs[-1]] = copy.deepcopy(params["after"])
    else:
        cur.pop(segs[-1], None)


def _prune_empty(doc: dict) -> None:
    for key in [k for k, v in doc.items() if isinstance(v, dict)]:
        _prune_empty(doc[key])
        if not doc[key]:
            del doc[key]


class _Site:
    def __init__(self, params: dict):
        self.state = "ready"
        self.site_class = params["siteClass"]
        self.engine_target = params["engineTarget"]
        self.blueprint_id = params["blueprintId"]
        self.country_pack = params["countryPack"]
        self.applied: dict | None = None
        self.applied_ids: set[str] = set()
        self.history: list[dict] = []  # applied records, newest last; a rollback pops one and "rolls back to" the previous
        self.lock: str | None = None
        self.config = {"settings": {}, "modules": {}, **{s: [] for s in SECTION_OF.values()}}  # modules by key, as in the Blueprint
        self.retained: dict[str, dict] = {}
        self.tried: dict[str, list[dict]] = {}  # module never on after a finished run, each run that switched it on undone -> their nodes
        self.waiting: dict[str, dict] = {}  # restored entity -> its relations and link whose own steps have not run yet (5.6.4)
        self.built: tuple[dict, dict] | None = None  # what the mappings and the Blueprint said when the records were built
        self.undo: dict[str, dict] = {}  # artifactId applied here -> digest of its inverse, whether that is exact, the roles before, what it changed
        self.left: dict[str, dict] = {}  # entity that a run took off the site for good -> the roles as they were then, and their ranges since
        self.bound: dict[str, list[str]] = {}  # entity -> its concepts, as a run finds them and its own entity.add steps say
        self.data: dict[str, Any] = {}
        self.members: dict[str, dict] = {}
        self.lost: dict[str, dict] = {}  # account on the site that the adapter's own record of members has lost (5.9)
        self.lost_log: list[dict] = []  # the adapter's own log: one line for each call that switched such accounts off
        self.documents: dict[tuple[str, str], dict] = {}  # (kind, id) of a document on the site -> its kind, status and hours
        self.jobs: dict[str, dict] = {}  # id of a job that runs for a module -> the module, when it is due, its state
        self.sync_version = 0
        self.tokens: dict[str, int] = {}
        self.idem: dict[tuple, tuple[str, dict]] = {}
        self.evidence: dict[str, list] = {}

    def status(self) -> dict:
        return {"state": self.state, "siteClass": self.site_class, "engineTarget": copy.deepcopy(self.engine_target),
                "blueprintId": self.blueprint_id, "applied": copy.deepcopy(self.applied), "lockedBy": self.lock}


def _cfg_segs(pointer: str) -> list[str]:
    """Segments for walking site.config (settings pointers live under 'settings')."""
    segs = _segs(pointer)
    return ["settings"] + segs if segs and segs[0] in SETTINGS else segs


class _Early(Exception):
    def __init__(self, status: str, error: dict | None):
        super().__init__(status)
        self.status, self.error = status, error
