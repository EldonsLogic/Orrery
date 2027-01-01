"""Frappe Framework & MariaDB runtime backend for ChangeEngineAdapter (ERP-012).

Translates validated Blueprint operations, DDL plan inspections, guarded field/property/workflow/report
deployments, shadow user sync, T36 caller impersonation, and tenant data probes into real Frappe
site operations via change_engine.guarded_apply and FrappeDeploymentAdapter.

Fails closed when a real Frappe runtime is not available unless an explicit simulated runtime is
injected (for unit tests and CI conformance). Never leaks engine identifiers, stack traces, SQL, or
filesystem paths into adapter responses or error payloads (ADP-C-006).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import stat
import threading
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

from change_engine.adapter.mapping import (
    ADAPTER_DOCTYPE_MODULE,
    BLUEPRINT_TO_FRAPPE_FIELDTYPE,
    CONTRACT_NATIVE_FIELDS,
    ENGINE_NAME_PREFIX,
    ENTITY_TO_DOCTYPE,
    BLUEPRINT_ACTIONS,
    RULE_FLAGS,
    _DECIMAL_ADD_RE,
    EngineNameError,
    _sanitize_custom_fieldname,
    engine_role_name,
    engine_state_name,
    entity_to_doctype,
    is_contract_mapped_entity,
    is_protected_entity,
    mapped_child_list,
    reviewed_grant_doctype,
    rule_flags,
)
from change_engine.adapter.builtin_role_allowlist import ALLOWLIST, AUTOMATIC_ROLES, allowed_rights, entry_refusals
from change_engine.adapter.contracts_support import is_revision_ref
from change_engine.adapter.engine import ACCEPTED_ADAPTER_IDS, CHILDREN, ELIGIBLE_LEVELS, SITE_STATES, _element_key, _segs
from change_engine.adapter.store_api import is_production
from change_engine.api.endpoints import FrappeDeploymentAdapter, _read_site_ids
from change_engine.guarded_apply.property_setter_engine import (
    FIELD_ORDER_PROPERTY,
    PROPERTY_TYPE_MAP,
    RefusedBeforeWrite,
    execute_field_order_deployment,
    execute_property_setter_deployment,
)
from change_engine.guarded_apply.report_engine import execute_report_deployment, report_fingerprint, same_report_names
from change_engine.guarded_apply.rollback_engine import adapter_made
from change_engine.guarded_apply.ddl_plan_gate import DDLPlanInspection
from change_engine.guarded_apply.policy_enforcer import PolicyType, RuntimePolicy
from change_engine.guarded_apply.policy_store import PolicyStore
from change_engine.guarded_apply.schema_reconciler import (
    DeploymentIntentConflictError,
    DurableEvidenceError,
    IdempotencyConflictError,
    LockTimeoutError,
    SessionDiscardedError,
    acquire_scoped_locks,
    begin_fresh_read_view_checked,
    compute_canonical_payload_hash,
    execute_single_field_deployment,
    hold_failed_finalization,
    release_scoped_locks,
    set_lock_wait_timeout_checked,
    settle_apply,
)
from change_engine.guarded_apply.workflow_engine import (
    TERMINAL_REJECT_STATE_NAMES,
    execute_workflow_deployment,
)
from change_engine.tenant_id import TENANT_ID_PATTERN, is_valid_tenant_id

logger = logging.getLogger(__name__)
_LOGGER = logging.getLogger(__name__)
# ERP-022 #1052 r1 M1: the file every real sites folder holds before its first site (written by the entrypoint)
_SITES_MARKER = "common_site_config.json"
# ERP-022 #1052 item 5: the working folder a session changes to is one per process while the engine's binding is one
# per thread, so the process runs one engine session at a time; a nested session of the same thread takes it again.
_ENGINE_SESSION_LOCK = threading.RLock()
_ENGINE_SESSION_WAIT_SECONDS = 30.0


COUNTRY_DEFAULTS: dict[str, dict[str, str]] = {
    "sa": {"country": "Saudi Arabia", "currency": "SAR", "language": "ar", "timezone": "Asia/Riyadh"},
    "ae": {"country": "United Arab Emirates", "currency": "AED", "language": "ar", "timezone": "Asia/Dubai"},
    "eg": {"country": "Egypt", "currency": "EGP", "language": "ar", "timezone": "Africa/Cairo"},
    "qa": {"country": "Qatar", "currency": "QAR", "language": "ar", "timezone": "Asia/Qatar"},
}

GOVERNANCE_ACTOR_ROLES = ["System Manager"]

# Tenant ids follow the one rule in change_engine/tenant_id.py (ERP-039, ADR-0099 item 1): lowercase
# t_<alnum_underscore>, 5..63 chars, no trailing '_', no engine name. Forbidding '.', '-', uppercase, and trailing '_'
# makes tenant -> site resolution strictly 1-to-1. Accepting or mapping back to a tenant uses `is_valid_tenant_id`;
# this grammar-only regex (same pattern, no engine-marker refusal) is kept only for the site_map collision guard,
# where a wider net refuses more.
_SAFE_TENANT_RE = re.compile(TENANT_ID_PATTERN)
_SAFE_SQL_IDENT_RE = re.compile(r"^[A-Za-z0-9_ ]+$")

_BP_PROP_TO_FRAPPE = {
    "/label": ("label", "Data"),
    "/labels/en": ("label", "Data"),
    "/required": ("reqd", "Check"),
    "/readOnly": ("read_only", "Check"),
    "/hidden": ("hidden", "Check"),
    "/default": ("default", "Data"),
    "/description": ("description", "Text"),
    "/options": ("options", "Text"),
}


# CMP-046 (ADR-0142): the engine app's own patch installs the UAE tax invoice facts as custom_uae_* fields on Sales
# Invoice. A Blueprint id that becomes such a name would be taken for a quarantined field and restored, hidden, or
# given a default or options (a pre-filled tax answer), so every step that names one is refused, before any write.
_RESERVED_FIELD_PREFIX = "custom_uae_"


def names_reserved_field(kind: Any, subject: Any, params: Any, segs: list[str]) -> bool:
    """Does an entity, field, relation, option or role step name a field id that becomes `custom_uae_*`? A role's
    hiddenFields would move such a field to a permission level, which the engine resets before the posting checks
    run; readOnlyFields is refused too, ahead of its own layout (PR #917). Workflow, report, settings and location
    steps write no field property."""
    if not isinstance(kind, str):
        return False
    if kind != "role.upsert" and not kind.startswith(("entity.", "field.", "relation.", "option.")):
        return False
    subject = subject if isinstance(subject, dict) else {}
    params = params if isinstance(params, dict) else {}
    defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
    if kind == "role.upsert":
        perms = defn.get("permissions") if isinstance(defn.get("permissions"), list) else []
        ids = [i for p in perms if isinstance(p, dict) for key in ("hiddenFields", "readOnlyFields")
               if isinstance(p.get(key), list) for i in p[key]]
    elif kind.startswith("entity."):
        ids = [fld.get("id") for fld in defn.get("fields") or [] if isinstance(fld, dict)]
    elif kind.startswith("option."):
        ids = segs[3:4]  # the field; an option's own id is a value, not a field name
    else:
        ids = [subject.get("id"), defn.get("id"), segs[-1] if segs else None]
    return any(_sanitize_custom_fieldname(str(i)).startswith(_RESERVED_FIELD_PREFIX) for i in ids if i)


# BPL-032: highest engine permission level (levels 1..9 carry field masks, ADR-0039 item 3).
MAX_PERMLEVEL = 9
_ZERO_RULE = {**dict.fromkeys(RULE_FLAGS, 0), "if_owner": 0}
# ERP-008 S4 (ADR-0191): every right column of the engine's rule tables (pinned engine, read on a bench): the same names
# as RULE_FLAGS, `select` included. Any other column the engine adds is refused until it is reviewed here.
AUTOMATIC_FLAGS = RULE_FLAGS
_RULE_COLUMNS = frozenset({*AUTOMATIC_FLAGS, "name", "creation", "modified", "modified_by", "owner", "docstatus", "idx",
                           "parent", "parentfield", "parenttype", "role", "if_owner", "permlevel", "match", "_user_tags",
                           "_comments", "_assign", "_liked_by"})
# The engine's table field types (frappe.model.table_fields, 15.126.0): a field of one of these embeds a child type.
_TABLE_FIELDTYPES = frozenset({"Table", "Table MultiSelect"})

ENGINE_ENV_VAR = "CHANGE_ENGINE_ENV"
OFFLINE_SIMULATOR_ENVS = frozenset({"dev", "test"})
LOCATION_KINDS = frozenset({"branch", "warehouse", "department"})  # contracts/blueprint.schema.json location.kind
_STATE_TABLE = "tabChange Engine Blueprint State"  # the tenant-database copy of the site state
# ERP-022: the config sections every copy has held since the first writer (storage.SiteRecord). Fixed on purpose: a
# section added later must not join this list, or every older copy would read as damaged. The config holds exactly
# these and, once a type change was applied, the adapter's own `_typeChangedPointers`; any other key is one this
# release does not know (a newer release wrote it), so the copy is damaged (contract 5.6.5).
_COPY_CONFIG_SECTIONS = ("settings", "components", "locations", "entities", "roles", "workflows", "approvals", "reports")
_COPY_CONFIG_EXTRA = "_typeChangedPointers"
_COPY_SETTINGS = ("company", "compliance", "i18n")  # engine.SETTINGS: the only keys settings.set writes
_COPY_RETAINED_STATES = ("quarantined", "disabled")
# The lists whose elements hold child lists the adapter walks (engine.CHILDREN), by the list's own name.
_COPY_CHILD_KIND = {"entities": "entity", "workflows": "workflow", "fields": "field"}


def _copy_element_ok(list_name: str, element: Any) -> bool:
    """ERP-022 (#1047 round 3): one element of a config list as the adapter writes it: an object with the key the
    adapter finds it by (engine._element_key: `value` for an option, else `id` or `order`), and each child list the
    adapter walks (engine.CHILDREN) a list of such elements. Field `options` are also taken as text, which the engine's
    own formatting accepts (engine._options_target_str). Other properties are the Blueprint's and are not judged here."""
    if not isinstance(element, dict) or _element_key(list_name, element) is None:
        return False
    kind = _COPY_CHILD_KIND.get(list_name)
    for key in CHILDREN.get(kind, {}):
        if key in element and not (isinstance(element[key], list)
                                   and all(_copy_element_ok(key, child) for child in element[key])):
            return False
    if kind == "field" and "options" in element:
        opts = element["options"]
        return isinstance(opts, str) or (isinstance(opts, list) and all(_copy_element_ok("options", o) for o in opts))
    return True


# A field the guarded path adds never carries unique or an index (Q-603); BPL-041's readiness projection uses this.
_NO_CONSTRAINT = SimpleNamespace(unique=0, search_index=0)

# Eldon F4 on ERP-046: the step kinds `execute_step` has a branch for. A kind outside this list and the next one is
# refused before a session opens, and the engine adapter refuses it at plan, so it can never report `applied`.
# BPL-050 adds the option branches (ENGINE_OPTION_KINDS), in every environment since its bench proof
# (test_bpl_050_options_real_bench). BPL-033 slice 5 B: `field.reorder` writes the type's field order
# (`_write_field_order`), proven on the real bench in the BPL-027 class.
ENGINE_STEP_KINDS = frozenset({
    "settings.set", "location.upsert", "location.disable", "entity.add", "entity.quarantine",
    "field.add", "field.set_property", "field.quarantine", "field.reorder",
    "option.add", "option.quarantine", "option.reorder",
    "relation.add", "relation.set_property", "relation.quarantine",
    "role.upsert", "role.disable", "workflow.upsert", "workflow.disable", "report.upsert", "report.disable",
})
# Kinds with no engine write yet (only the adapter's own document changes). Eldon's lock on #674 (item 9): they run in
# an explicit dev or test environment only; anywhere else (unset, empty or unknown counts as production, ADR-0041) they
# are refused at plan and before any session, so no real site reports one `applied`, until each has an engine write
# or a recorded statement of which other layer enforces it. `approval.upsert` comes first when real writes start.
ENGINE_NO_WRITE_KINDS = frozenset({
    "component.enable", "component.configure", "component.disable", "entity.set_property",
    "approval.upsert", "approval.disable",
})


# BPL-050: the option kinds write the field's options on the engine (read, change by `value`, write back as one property
# setter). They ran in dev and test only until the bench proof; they are in ENGINE_STEP_KINDS now, in every environment.
ENGINE_OPTION_KINDS = frozenset({"option.add", "option.quarantine", "option.reorder"})
_OPTION_VALUE_RE = re.compile(r"[a-z][a-z0-9_]{1,63}")  # contracts/blueprint.schema.json `$defs/id`, used in full


def option_lists_without_reorder(steps: Any) -> set[str] | None:
    """BPL-050 slice 2a: the option lists (field pointers) holding an `option.add` that no later `option.reorder` of the
    same list follows. The engine cannot put a restored option back at its former index, so such an add is refused on
    the engine. None when the steps cannot be read (callers fail closed)."""
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        return None
    lists: set[str] = set()
    for i, step in enumerate(steps):
        if step.get("kind") != "option.add":
            continue
        listed = str(step.get("pointer") or "").rsplit("/", 1)[0]
        if not any(s.get("kind") == "option.reorder" and s.get("pointer") == listed for s in steps[i + 1:]):
            lists.add(listed)
    return lists


def engine_accepts_step_kind(kind: Any, *, production: bool = True) -> bool:
    """Whether the engine backend runs `kind`; the no-write kinds only outside production (Eldon's lock)."""
    if not isinstance(kind, str):
        return False
    return kind in ENGINE_STEP_KINDS or (production is False and kind in ENGINE_NO_WRITE_KINDS)


def _step_entity_id(step: dict[str, Any]) -> str:
    """The entity an `entity.add` step adds, read as `execute_step` reads it."""
    subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
    segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
    return str(subject.get("id") or (segs[1] if len(segs) > 1 else "entity"))


def _as_datetime(value: Any) -> datetime | None:
    """A DATETIME read from the engine (a datetime, or its text form), else None: a time that cannot be read proves nothing."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


# BPL-033 fix round 2: the guarded field writer's deployment ids, and the outcome key that stores the exact `creation`
# of the Custom Field it created (`_FieldDeploymentAdapter`), in one fixed text form (microseconds always shown).
FIELD_DEPLOYMENT_PREFIX = "dep_cf_"
FIELD_CREATION_KEY = "fieldCreation"
_CREATION_FORMAT = "%Y-%m-%d %H:%M:%S.%f"
_CREATION_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}")


def field_creation(f: Any, doctype: Any, fieldname: Any) -> str | None:
    """The Custom Field's `creation` as the engine stores it (DATETIME(6)), in `_CREATION_FORMAT`, or None when it cannot
    be read. The same read when the field is made and when it is judged later, so equal means the same record."""
    if not isinstance(doctype, str) or not isinstance(fieldname, str):
        return None
    created = _as_datetime(f.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname}, "creation"))
    return created.strftime(_CREATION_FORMAT) if created is not None else None


def stored_creation(outcome_json: Any) -> str | None:
    """The `creation` an audit row's outcome stores (`FIELD_CREATION_KEY`), or None: no outcome, not JSON, no key, or a
    value not in the fixed form (a row written before fix round 2 stores none, and proves nothing)."""
    try:
        outcome = json.loads(outcome_json) if isinstance(outcome_json, str) else None
    except ValueError:
        return None
    value = outcome.get(FIELD_CREATION_KEY) if isinstance(outcome, dict) else None
    return value if isinstance(value, str) and _CREATION_RE.fullmatch(value) else None


def illegal_default(fieldtype: Any, options: Any, default: Any) -> bool:
    """BPL-033 fix round 2 (Eldon 18, 25 on #938): a default the engine refuses when it saves the field (its
    `check_illegal_default`, frappe v15.131.0 core/doctype/doctype/doctype.py:1370-1391, run by every Custom Field insert
    and Property Setter save), so a step that leaves one is refused before any write instead of failing at the write.
    A choice field (Select): a default that is not empty and not among its choices (newline-separated). A yes/no field
    (Check): anything but unset, true, false, 0, 1, '0' or '1' (stricter than the engine, which reads any other text as 0
    and lets it pass). Other types: False."""
    if fieldtype == "Check":
        return not (default is None or default in ("", "0", "1")
                    or (isinstance(default, (bool, int)) and default in (0, 1)))
    if fieldtype == "Select" and default not in (None, ""):
        return not isinstance(default, str) or default not in (str(options).split("\n") if options else [])
    return False


def engine_refuses_default(fieldtype: Any, options: Any, default: Any) -> bool:
    """BPL-033 slice 3 (N2 of the #938 fix-check): the engine's own rule, not our stricter one, for a default this adapter
    does not write but the engine checks on every save of the type (a restore writes `hidden`, `reqd` and `read_only`
    only). A yes/no default the engine reads as 0 or 1 passes (an older "True" reads as 0); a choice default as
    `illegal_default`."""
    if fieldtype == "Check":
        try:
            return int(float(default or 0)) not in (0, 1)
        except (TypeError, ValueError, OverflowError):  # fix round 1 (L2): "inf", "1e999" too
            return False  # the engine's `cint` reads it as 0
    return illegal_default(fieldtype, options, default)


# Kinds whose subject is named by the pointer's second part alone (`/reports/<id>`, `/workflows/<id>`, `/roles/<id>`;
# slice 4: `/locations/<id>`, and `/entities/<id>` for an entity added or quarantined).
NAMED_BY_POINTER_KINDS = ("report.", "workflow.", "role.", "location.")
NAMED_BY_POINTER_ENTITY_KINDS = ("entity.add", "entity.quarantine")
# The Blueprint's id (`$defs/id` in contracts/blueprint.schema.json). Slice 4 (#953 fix check, item 3): an id the engine's
# name rules fold onto another (letter case, a trailing or zero-width space) never reaches a name lookup.
BLUEPRINT_ID_RE = re.compile(r"[a-z][a-z0-9_]{1,63}")


def named_subject_conflict(step: Any) -> bool:
    """BPL-033 slice 3, fix round 1 (H1 of the #953 review): a report, workflow or role step whose pointer is not exactly
    `/<root>/<id>`, whose `subject.id` is not that id, or whose `definition` names another id (an upsert must name it) is a
    `definition_conflict` at plan, at readiness and on execute: the plan's record, the engine read, the write and the undo
    must all be about one report (or workflow, or role)."""
    kind = step.get("kind") if isinstance(step, dict) else None
    if not isinstance(kind, str) or not kind.startswith(NAMED_BY_POINTER_KINDS + NAMED_BY_POINTER_ENTITY_KINDS):
        return False
    segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
    subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    defn = params.get("definition")
    if len(segs) != 2 or not BLUEPRINT_ID_RE.fullmatch(segs[1]):
        return True
    # A location is written and undone by its pointer id alone (`execute_step`), so only its definition must agree.
    if not kind.startswith("location.") and subject.get("id") != segs[1]:
        return True
    if isinstance(defn, dict) and (kind.endswith(".upsert") or "id" in defn):
        return defn.get("id") != segs[1]
    return False


def field_subject_conflict(step: Any) -> bool:
    """Slice 4 (#953 fix check, item 1): a field or relation step names one field, as the plan's `_judge` requires of a
    forward step: the pointer is `/entities/<e>/fields|relations/<f>`, its one parent is `<e>`, `subject.id` is `<f>`, and
    an add's definition is `<f>`. Execute reads the type from the parent and the field from `subject.id`, so a stored
    inverse that named another field would act on it while the record changes the pointer's. Run on execute and on the
    stored inverse at plan (readiness keeps its shape-only rule for a step with no subject)."""
    kind = step.get("kind") if isinstance(step, dict) else None
    if kind == "field.reorder":
        return field_order_conflict(step)
    if not isinstance(kind, str) or not kind.startswith(("field.", "relation.")):
        return False
    segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
    subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
    parents = subject.get("parents")
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    defn = params.get("definition")
    coll = "fields" if kind.startswith("field.") else "relations"
    if len(segs) != 4 or segs[0] != "entities" or segs[2] != coll or subject.get("id") != segs[3]:
        return True
    # fix round 1 (L7): Blueprint ids, so no id the engine's name rules fold onto another (`VAT_number`, `vat_number\n`)
    if not (BLUEPRINT_ID_RE.fullmatch(segs[1]) and BLUEPRINT_ID_RE.fullmatch(segs[3])):
        return True
    if not (isinstance(parents, list) and len(parents) == 1 and isinstance(parents[0], dict) and parents[0].get("id") == segs[1]):
        return True
    return kind.endswith(".add") and not (isinstance(defn, dict) and defn.get("id") == segs[3])


def field_order_conflict(step: dict[str, Any]) -> bool:
    """BPL-033 slice 5 B: a `field.reorder` names one entity's field list: the pointer is `/entities/<e>/fields`, the subject
    is entity `<e>` with no parents, and `order` and `previousOrder` are lists of distinct Blueprint ids (contract 9.3).
    Run on execute and on the stored inverse at plan, like `field_subject_conflict`."""
    segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
    subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    if len(segs) != 3 or segs[0] != "entities" or segs[2] != "fields" or not BLUEPRINT_ID_RE.fullmatch(segs[1]):
        return True
    if subject.get("kind") != "entity" or subject.get("id") != segs[1] or subject.get("parents") not in (None, []):
        return True
    for key in ("order", "previousOrder"):
        keys = params.get(key)
        if not (isinstance(keys, list) and keys and len(set(map(str, keys))) == len(keys)
                and all(isinstance(k, str) and BLUEPRINT_ID_RE.fullmatch(k) for k in keys)):
            return True
    return False


FIELD_ORDER_DEPLOYMENT_PREFIX = "dep_fo_"
FIELD_ORDER_SEQ_KEY = "fieldOrderSeq"  # #985 H1: the place of an `APPLIED` field order write among ours on that type
PROPERTY_DEPLOYMENT_PREFIX = "dep_ps_"
OPTION_SEQ_KEY = "optionSeq"  # BPL-050: the place of an `APPLIED` options write among ours on that select field
OPTION_OWN_KEY = "optionOwn"  # fix round 1: the select field's own row as that write found it under the locks


def read_option_rows(f: Any, doctype: str, fieldname: str, for_update: bool = False) -> tuple[str, str]:
    """BPL-050: (the select field's options as the engine shows them, the options its own row holds). Shown: its `options`
    property setter when there is one, else its own row. The own row is its Custom Field, or the DocField of a type this
    adapter made; the engine's own form saves a custom field's options there, not in a property setter (fix round 1).
    With `for_update`, locking reads. A failed read raises; two setters, or not exactly one own row, refuse."""
    rows = list(f.db.get_values("Property Setter", {"doc_type": doctype, "field_name": fieldname, "property": "options"},
                                ["name", "value"], for_update=for_update) or [])
    if len(rows) > 1:
        raise DurableEvidenceError("more than one options row")
    own = list(f.db.get_values("Custom Field", {"dt": doctype, "fieldname": fieldname}, ["name", "options"],
                               for_update=for_update) or [])
    if not own:  # a field of a type this adapter made: its own DocField row (as `_created_value` reads it)
        own = [(fieldname, r[0]) for r in f.db.sql("SELECT `options` FROM `tabDocField` WHERE parent = %s AND fieldname = %s",
                                                   (doctype, fieldname)) or []]
    if len(own) != 1:
        raise DurableEvidenceError("the select field's own row could not be read")
    held = "" if own[0][1] is None else str(own[0][1])
    return ("" if rows[0][1] is None else str(rows[0][1])) if rows else held, held


def options_row_creation(f: Any, doctype: str, fieldname: str) -> str | None:
    """BPL-050 fix round 1: the `creation` of the select field's own row (`field_creation` of its Custom Field, else that
    of the DocField of a type this adapter made), in `_CREATION_FORMAT`; None when none can be read."""
    created = field_creation(f, doctype, fieldname)
    if created is None:
        rows = f.db.sql("SELECT `creation` FROM `tabDocField` WHERE parent = %s AND fieldname = %s", (doctype, fieldname))
        when = _as_datetime(rows[0][0]) if rows and len(rows) == 1 else None
        created = when.strftime(_CREATION_FORMAT) if when is not None else None
    return created


def with_engine_order(engine_order: list[str], wanted: list[str], native: set[str]) -> list[str]:
    """#985 item 4: `wanted` with the engine's own fields (`native`) in the engine's order among themselves. Each other
    field travels with the field the Blueprint puts right before it (fields before the first native one stay first), so
    a new field stays after its Blueprint predecessor even when two native fields swap places. Equal to `wanted` when the
    native fields already stand there in the engine's order. We never move an engine field, so this is the only order
    of them we can write or read back. A change that only asks to move one moves no engine field; our fields that follow
    one are placed after it, and nothing is written when none of ours changes place (README)."""
    head: list[str] = []
    groups: dict[str, list[str]] = {}
    cur: str | None = None
    for n in wanted:
        if n in native:
            cur = n
            groups[n] = []
        else:
            (head if cur is None else groups[cur]).append(n)
    return head + [m for n in engine_order if n in groups for m in (n, *groups[n])]


def placed_field_order(engine_order: list[str], wanted: list[str], movable: set[str],
                       attached: dict[str, str] | None = None) -> list[str] | None:
    """BPL-033 slice 5 B: the type's whole field order with the Blueprint's fields in `wanted` order, moving as few fields
    as it can and only fields this adapter placed (`movable`). The heaviest run of `wanted` that already stands in order
    on the engine stays where it is: every fixed field is in it, then every field of ours that carries a hand-made field
    (`attached`: hand-made field -> the field it is inserted after; #985 item 28: it stays and the others move around it),
    then as many of our other fields as fit. Each other one of ours goes right after its Blueprint predecessor (and after
    the hand-made fields chained to that one by `insert_after`), or right before its successor when it leads. Every field
    not moved keeps its place relative to every other. None exactly when the fixed fields and the carriers stand in another
    order among themselves than `wanted` asks: we never move a field we did not place, nor tear a hand-made one off."""
    attached = attached or {}
    fixed = [n for n in wanted if n not in movable]
    if [n for n in engine_order if n in set(fixed)] != fixed:
        return None
    pos = {n: i for i, n in enumerate(engine_order)}
    seq = [n for n in wanted if n in pos]
    # the heaviest run in engine order: one carrier outweighs all our other fields together, one fixed field all of ours
    carriers, heavy = set(attached.values()), len(seq) + 1
    weight = [heavy * heavy if n not in movable else heavy if n in carriers else 1 for n in seq]
    best, prev = list(weight), [-1] * len(seq)
    for i in range(len(seq)):
        for j in range(i):
            if pos[seq[j]] < pos[seq[i]] and best[j] + weight[i] > best[i]:
                best[i], prev[i] = best[j] + weight[i], j
    keep: set[str] = set()
    i = max(range(len(seq)), key=lambda k: (best[k], -k)) if seq else -1
    while i >= 0:
        keep.add(seq[i])
        i = prev[i]
    moved = [n for n in seq if n not in keep]
    if set(attached.values()) & set(moved):
        return None
    out = [n for n in engine_order if n not in moved]
    for idx, name in enumerate(seq):
        if name in keep:
            continue
        if idx:
            at = out.index(seq[idx - 1]) + 1
            # past the hand-made fields chained to the predecessor (never past a Blueprint field: its place is `wanted`'s)
            chain = {seq[idx - 1]}
            while at < len(out) and out[at] not in seq and attached.get(out[at]) in chain:
                chain.add(out[at])
                at += 1
        else:
            at = out.index(next(n for n in seq[1:] if n in keep))
        out.insert(at, name)
    return out


def report_columns(defn: dict[str, Any]) -> list[dict[str, Any]]:
    """The columns `_deploy_report` builds from a report's metrics (their `groupBy`), or the ID column alone."""
    columns: list[dict[str, Any]] = []
    for m in defn.get("metrics") or []:
        if not isinstance(m, dict):
            continue
        for gb in m.get("groupBy") or []:
            clean_gb = re.sub(r"[^a-zA-Z0-9_]", "_", str(gb))
            if clean_gb:
                columns.append({"fieldname": clean_gb, "label": clean_gb.replace("_", " ").title()})
    return columns or [{"fieldname": "name", "label": "ID"}]


def legacy_report_refusal(row: Any, legacy: dict[str, Any]) -> str | None:
    """BPL-033 slice 3, fix round 1 (M1 of the #953 review): None when the engine's report row is still exactly what the
    old code wrote for the record's no-entity definition `legacy`, so moving it in place and putting it back loses nothing.
    `unsupported_value_type` when it is not on the engine as a report with no entity was left (gone, disabled, on another
    type): its undo could not be made. `protected_subject` when a person changed it (module, standard flag, report type,
    who may read it, columns, filters, sort, total row): a hand-made report is never changed or moved. The `json` is what
    `execute_report_deployment` (Step 6) writes for the payload `_deploy_report` sends; roles compare as a set (the engine
    keeps child rows with their own names and order). On the way back after a later failure `legacy` is the definition the
    fix wrote (fix round 2): the row is then compared on that definition's type."""
    if not isinstance(row, dict):
        return "unsupported_value_type"
    # Fix round 2 (Eldon's change 2): the undo of the fix passes the definition the fix wrote (with its entity), so the way
    # back compares the row with what the fix left, readers included, before it writes; a legacy definition has no entity.
    doctype = entity_to_doctype(legacy.get("entity") or FrappeRuntimeBackend.NO_ENTITY_REPORT_TYPE)
    try:
        disabled = int(row.get("disabled") or 0)
    except (TypeError, ValueError):
        return "protected_subject"
    if disabled != 0 or row.get("ref_doctype") != doctype:
        return "unsupported_value_type"
    try:
        visible = legacy.get("visibleToRoles")
        roles = {engine_role_name(r) for r in visible} if isinstance(visible, list) and visible else None
        held_roles = {r.get("role") if isinstance(r, dict) else getattr(r, "role", None) for r in row.get("roles") or []}
        held_json = json.loads(row.get("json") or "null")
    except (EngineNameError, TypeError, ValueError, AttributeError):
        return "protected_subject"
    expected_json = {
        "columns": [[c["fieldname"], doctype] for c in report_columns(legacy)],
        "filters": [],
        "sort_by": f"{doctype}.modified",
        "sort_order": "DESC",
        "add_total_row": 0,
        "chart_args": None,
    }
    if (row.get("module") != "Change Engine" or row.get("is_standard") != "No" or row.get("report_type") != "Report Builder"
            or roles is None or held_roles != roles or held_json != expected_json or str(row.get("add_total_row") or 0) != "0"):
        return "protected_subject"
    return None


def options_text(value: Any) -> str:
    """A select field's options as the engine holds them: the values joined by newlines (`/options` writes this)."""
    if not isinstance(value, list):
        return "" if value is None else str(value)
    return "\n".join(str(o.get("value") or o.get("id") or "") if isinstance(o, dict) else str(o) for o in value)


class FieldOrderRowConflict(DurableEvidenceError):
    """#985 L1: the type holds two field order rows, or one that is not type level: a state no retry clears."""


def read_field_order(f: Any, doctype: Any, for_update: bool = False) -> str | None:
    """BPL-033 slice 5 B: the type's field order setter value as the engine holds it, or None when there is none. A failed
    read raises (never read as "none"), and so do two such rows (the engine keeps one). One read: with `for_update` it is
    the locking read itself, so it sees the latest committed rows (not the transaction's snapshot) even when none match."""
    if not isinstance(doctype, str):
        raise DurableEvidenceError("no type to read the field order of")
    rows = list(f.db.get_values("Property Setter", {"doc_type": doctype, "property": FIELD_ORDER_PROPERTY},
                                ["name", "doctype_or_field", "value"], for_update=for_update) or [])
    if len(rows) > 1:
        raise FieldOrderRowConflict("more than one field order row")
    if not rows:
        return None
    _name, level, value = rows[0]
    if level != "DocType" or value is None:
        raise FieldOrderRowConflict("the field order row is not a type-level row")
    return str(value)


def active_workflows(f: Any, doctype: Any, lock: bool = False) -> list[str]:
    """BPL-033 (M1 of the first read of #1222): the names of the workflows the engine has on for `doctype`, sorted. A failed
    read raises; it is never taken as "none". `lock`: a locking read in the caller's transaction."""
    rows = f.db.get_values("Workflow", {"document_type": str(doctype), "is_active": 1}, ["name"], for_update=lock)
    return sorted(str(r[0]) for r in rows or [])


def workflow_named(f: Any, name: str, lock: bool = False) -> tuple[str, str] | None:
    """M1 of the second read of #1222: (stored name, engine type) of the engine's workflow found under `name` on any type,
    on or off, or None when there is none. The engine's database finds it as it compares names (the engine matches names
    without case); the caller compares the stored name exactly (`flow_row_ours`). A failed read raises; it is never taken
    as "none". `lock`: a locking read in the caller's transaction."""
    row = f.db.get_value("Workflow", str(name), ["name", "document_type"], for_update=lock)
    if not row or not row[0]:
        return None
    return str(row[0]), str(row[1] or "")


def flow_row_ours(row: tuple[str, str], name: str, own: dict[str, str]) -> bool:
    """M1 of the second read of #1222: the engine's workflow `row` found under `name` is one the adapter's record holds
    (live or put aside): the stored name is exactly `name`, and the record holds it on the type the row is on."""
    stored, doctype = row
    return stored == name and name in own and own[name] == doctype


class _FieldDeploymentAdapter(FrappeDeploymentAdapter):
    """BPL-033 fix round 2: the deployment adapter this backend writes through. The final outcome of a field deployment
    (`dep_cf_`) that created its Custom Field (`APPLIED`) also stores that field's exact `creation`, read back on the same
    connection while the deployment's locks are held, so it lands in the same UPDATE and commit as `APPLIED`
    (`_adapter_placed` then asks for equality). A creation that cannot be read fails the finalization: the deployment is
    held for recovery, never `APPLIED` without its proof. The Custom Field itself is committed earlier by the engine's
    own DDL, so this is the closest point to it the adapter has; every other outcome is unchanged."""

    def persist_final_outcome_and_audit(self, deployment_id: str, outcome_record: dict[str, Any]) -> None:
        outcome = outcome_record.get("outcome") if isinstance(outcome_record, dict) else None
        if not self.in_memory and isinstance(outcome, dict) and outcome.get("status") != "APPLIED" \
                and self._unswitched is not None:
            outcome_record = {**outcome_record, "outcome": self._unswitched_outcome(outcome)}
        if (not self.in_memory and isinstance(outcome, dict) and outcome.get("status") == "APPLIED"
                and str(deployment_id).startswith(FIELD_DEPLOYMENT_PREFIX)):
            target = self._intent_context.get(deployment_id) or {}
            created = field_creation(self._frappe, target.get("doctype"), target.get("fieldname"))
            if created is None:
                raise DurableEvidenceError("the created field's creation time could not be read back")
            outcome_record = {**outcome_record, "outcome": {**outcome, FIELD_CREATION_KEY: created}}
        if (not self.in_memory and isinstance(outcome, dict) and outcome.get("status") == "APPLIED"
                and str(deployment_id).startswith(FIELD_ORDER_DEPLOYMENT_PREFIX)):
            # slice 5 B: the stored value is our stamp (`_field_order_last`); never stamp a row that is not what we wrote
            target = self._intent_context.get(deployment_id) or {}
            if read_field_order(self._frappe, target.get("doctype")) != outcome.get("value"):
                raise DurableEvidenceError("the written field order could not be read back")
            if not isinstance(self.field_order_seq, int):
                raise DurableEvidenceError("no place for the field order stamp")
            outcome_record = {**outcome_record, "outcome": {**outcome, FIELD_ORDER_SEQ_KEY: self.field_order_seq}}
        if (not self.in_memory and isinstance(outcome, dict) and outcome.get("status") == "APPLIED"
                and outcome.get("property_name") == "options" and self.options_check is not None
                and str(deployment_id).startswith(PROPERTY_DEPLOYMENT_PREFIX)):
            # BPL-050: the stored value is our witness of the select field's options (`_option_last`)
            if not isinstance(self.option_seq, int):
                raise DurableEvidenceError("no place for the options stamp")
            if not isinstance(self.option_own, str):
                raise DurableEvidenceError("no own row for the options stamp")
            outcome_record = {**outcome_record, "outcome": {**outcome, OPTION_SEQ_KEY: self.option_seq,
                                                            OPTION_OWN_KEY: self.option_own,
                                                            FIELD_CREATION_KEY: self.option_creation}}
        super().persist_final_outcome_and_audit(deployment_id, outcome_record)

    def _unswitched_outcome(self, outcome: dict[str, Any]) -> dict[str, Any]:
        """L3 of the first read of #1222: the outcome of a replacement that did not finish. The engine's own text says
        the previous workflow was switched off; here it is only written off in the switch's one commit. The type is read
        again after the engine rolled back: only when that read shows the previous one as the one active workflow does
        the reason say it is still on; otherwise it claims neither. A new definition already committed is named
        (`unswitched_workflow`) for a person; one that never got that far is not. The status stays as the engine set it
        (held for recovery)."""
        name, displaced, doctype, saved = self._unswitched or ("", "", "", False)
        self._unswitched = None
        try:
            still_on = active_workflows(self._frappe, doctype) == [displaced]
        except Exception:  # noqa: BLE001 - an unreadable type is never reported as "still on"
            still_on = False
        stored = f" The new definition is stored as {name}." if saved else ""
        logger.warning("workflow replacement by %s did not finish on %s (stored: %s)", name, doctype, saved)
        reason = (f"The new workflow did not go on; the previous one is still on.{stored} The deployment is held for "
                  f"recovery." if still_on else
                  f"The replacement did not finish cleanly and which workflow is on could not be confirmed.{stored} The "
                  f"deployment is held for recovery.")
        out = {**outcome, "reason": reason, "previous_still_on": still_on}
        return {**out, "unswitched_workflow": name} if saved else out

    # BPL-033 slice 5 B: set by `_write_field_order` before it calls the guarded writer. The check runs under the locks
    # after the writer's baseline read (a refusal there writes nothing); the base is what the backend read first, read
    # again as a locking read in the write's own transaction just before the write.
    field_order_check: Callable[[Any], None] | None = None
    field_order_base: str | None = None
    field_order_seq: int | None = None  # #985 H1: set by the check under the writer's locks, stored with `APPLIED`
    # BPL-050: set by `_apply_property_setter` for every `options` write: the witness check (under the writer's locks),
    # the options read first (compared again as a locking read just before the write) and the place of the stamp
    options_check: Callable[[Any], None] | None = None
    option_base: tuple[str, str] | None = None
    option_seq: int | None = None
    option_creation: str | None = None  # fix round 1: the own row's `creation`, stored with the stamp (`_option_last`)
    option_own: str | None = None  # fix round 1: the own row found under the locks, stored with the stamp

    def apply_property_setter(self, doctype: str, fieldname: str | None, property_name: str, value: Any,
                              property_type: str = "Data") -> None:
        if (not self.in_memory and property_name == "options" and fieldname is not None
                and self.options_check is not None):
            self._require_guarded_write()
            if read_option_rows(self._frappe, doctype, fieldname, for_update=True) != self.option_base:
                raise RefusedBeforeWrite("the options changed after they were checked")
            return super().apply_property_setter(doctype, fieldname, property_name, value, property_type)
        if self.in_memory or property_name != FIELD_ORDER_PROPERTY or fieldname is not None:
            return super().apply_property_setter(doctype, fieldname, property_name, value, property_type)
        self._require_guarded_write()
        if read_field_order(self._frappe, doctype, for_update=True) != self.field_order_base:
            # #985 L2: nothing written in this call; the writer ends FAILED_CLEAN, never held for a person's save
            raise RefusedBeforeWrite("the field order changed after it was checked")
        # the engine's own row for a type's field order (as its form layout tool writes it): type level, no field name
        self._frappe.make_property_setter({"doctype": doctype, "doctype_or_field": "DocType", "property": FIELD_ORDER_PROPERTY,
                                           "value": value, "property_type": "Data"})
        self._require_guarded_write()
        self._commit_durable()

    # BPL-033 slice 3, fix round 1 (M1): set by `_deploy_report` for an in-place fix of a legacy report. The report engine
    # reads the report it replaces (its Step 5 baseline) after it took its locks and a fresh read view, in the session that
    # then writes it, before any intent or write: the check refuses there when that row is no longer what the old code
    # wrote, and the refusal leaves through the engine's `finally` that releases the locks.
    report_check: Callable[[Any], None] | None = None
    # BPL-033 slice 4: set once this step committed a write through this adapter (one adapter per `execute_step`), so a
    # clean refusal of a later write in the same step is never reported as side-effect free (`execute_step`).
    wrote: bool = False

    # BPL-033, card 52 (the partner, 2026-12-31): a workflow that replaces the one active on its type goes on in the same
    # commit in which the old one goes off. The engine's switch-off of the old one (its step 7) is only noted here, and
    # `apply_workflow` writes it with the new one. Only inside a workflow deployment whose intent is written: any other
    # switch-off (the revert engine) is written as before.
    _displaced: str | None = None
    _workflow_intent: bool = False
    # M1 of the first read of #1222: the workflows the adapter's record holds live on the type (set by `execute_step`
    # for a workflow step; None for any other caller). Every workflow the engine has on is one of them, read again as a
    # locking read just before the switch; any other one refuses the switch before it is written.
    held_flows: frozenset[str] | None = None
    # M1 of the second read of #1222: the workflow ids the record holds live or put aside, each with its engine type (set
    # by `execute_step` for a workflow step; None for any other caller). The engine's workflow of the name being written,
    # on any type, on or off, is read again as a locking read before the first write of `apply_workflow`.
    own_flows: dict[str, str] | None = None
    # L3 of the same read: a replacement that did not finish (for its outcome): the new workflow, the one it was to
    # replace, the engine type, and whether the new definition was already committed (saved switched off).
    _unswitched: tuple[str, str, str, bool] | None = None

    def persist_prepare_and_audit_intent(self, record: dict[str, Any]) -> None:
        self._workflow_intent = False
        super().persist_prepare_and_audit_intent(record)
        self._workflow_intent = isinstance(record, dict) and record.get("deployment_type") == "workflow"

    def set_workflow_active(self, workflow_name: str, is_active: int) -> None:
        if self.in_memory or is_active not in (0, False) or not self._workflow_intent:
            return super().set_workflow_active(workflow_name, is_active)
        self._require_guarded_write()
        self._displaced = str(workflow_name)  # written by `apply_workflow`, in one commit with the new one

    def apply_workflow(self, doctype: str, workflow_data: dict[str, Any]) -> None:
        """Card 52: with a workflow to replace (`set_workflow_active` noted it), first the new definition is saved switched
        off and committed (the engine's own checks, its states and its state field; the old one still guards the type),
        then, in one transaction, the new one goes on and every other one on the type goes off; it is read back as the one
        active workflow of the type before that single commit. Anything else raises before that commit: the engine rolls
        the transaction back and the old one stays on. An update in place or a first workflow keeps the engine's path."""
        displaced, self._displaced, self._workflow_intent = self._displaced, None, False
        self._unswitched = None
        if self.in_memory or displaced is None:
            if not self.in_memory and self.held_flows is not None and \
                    set(active_workflows(self._frappe, doctype, lock=True)) - self.held_flows:
                raise RefusedBeforeWrite("the engine has a workflow on the type that the adapter's record does not hold")
            if not self.in_memory:
                self._refuse_unheld_name(str(workflow_data.get("workflow_name") or ""))
            return super().apply_workflow(doctype, workflow_data)
        self._require_guarded_write()
        self.apply_called = True
        f, name = self._frappe, str(workflow_data.get("workflow_name") or "")
        self._unswitched = (name, displaced, str(doctype), False)
        if not name or name == displaced:
            raise DurableEvidenceError("the workflow to replace is the one being written")
        self._refuse_unheld_name(name)  # before the first phase writes anything
        data = {**workflow_data, "is_active": 0}
        if f.db.exists("Workflow", name):
            doc = f.get_doc("Workflow", name)
            doc.update(data)
            doc.is_active = 0
            doc.save(ignore_permissions=True)
        else:
            f.get_doc(data).insert(ignore_permissions=True)
        self._require_guarded_write()
        self._commit_durable()

        self._unswitched = (name, displaced, str(doctype), True)
        on = active_workflows(f, doctype, lock=True)
        if self.held_flows is not None and set(on) - self.held_flows:
            raise DurableEvidenceError("the engine has a workflow on the type that the adapter's record does not hold")
        for other in on:
            if other != name:
                f.db.set_value("Workflow", other, "is_active", 0)
        f.db.set_value("Workflow", name, "is_active", 1)
        if active_workflows(f, doctype, lock=True) != [name]:
            raise DurableEvidenceError("the type does not read back with the new workflow as its one active workflow")
        self._require_guarded_write()
        self._commit_durable()
        self._unswitched = None

    def _refuse_unheld_name(self, name: str) -> None:
        """M1 of the second read of #1222: in the write's own transaction, before its first write, the engine's workflow
        of `name` (any type, on or off) is read as a locking read; one the record does not hold there refuses the write.
        A failed read raises too (the engine rolls back; never taken as "none")."""
        if self.own_flows is None:
            return
        row = workflow_named(self._frappe, name, lock=True)
        if row is not None and not flow_row_ours(row, name, self.own_flows):
            raise RefusedBeforeWrite("the engine holds a workflow of this name that the adapter's record does not hold")

    def get_report(self, report_name: str) -> dict[str, Any] | None:
        try:
            # slice 5 A: the base read raises on a failed read (None only when the engine says there is no report); it is
            # read before any intent or write, so it is a side-effect-free `engine_unavailable` here, never a raw error
            row = super().get_report(report_name)
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        if row is None:
            # slice 4 fix round 1, kept: None only when the engine says so (a read that answers None for a report it holds
            # would skip the check below and make the re-read before the write see a hand change that never happened)
            try:
                held = self._frappe.db.exists("Report", report_name)
            except Exception as exc:
                raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
            if held:
                raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        else:
            # fix round 1: the engine's row holds its times as datetimes (`modified`, `creation`, also in each role row),
            # and the report engine stores this row in its JSON outcome (`baseline_snapshot`): times as their text form,
            # which `report_changed` parses back (the engine's `as_dict` keeps datetimes: real bench, 2026-12-24)
            row = json.loads(json.dumps(row, default=str))
        if self.report_check is not None:
            self.report_check(row)
        return row

    def report_changed(self, report_name: str, base: dict[str, Any] | None) -> bool:
        """BPL-033 slice 4: is the report no longer the row the report engine read under its locks (`base`, Step 5)? Read
        again as a locking read of its name and `modified` (the latest committed row, not the transaction's snapshot),
        just before the write. Fix round 1 (M3): the two `modified` values are compared as times (`_as_datetime`), never
        as text, so a datetime and its text form, or a time with zero microseconds, are the same time. Raises when the
        read fails or either time cannot be read: that is no change anyone saw (`REPORT_REREAD_FAILED`)."""
        row = self._frappe.db.get_value("Report", report_name, ["name", "modified"], for_update=True)
        held = bool(row and row[0])
        if base is None or not held:
            return (base is None) != (not held)  # a report that appeared or went away is a change; none on both sides is not
        then, now = _as_datetime(base.get("modified")), _as_datetime(row[1])
        if then is None or now is None or (then.tzinfo is None) != (now.tzinfo is None):
            raise ValueError("the report's modified time cannot be compared")
        return str(row[0]) != str(base.get("name")) or then != now


def _engine_field_type_known(fld: Any) -> bool:
    """True when this backend has an engine type for the field's Blueprint type (a missing type is `string`)."""
    bp_type = fld.get("type", "string") if isinstance(fld, dict) else None
    return isinstance(bp_type, str) and bp_type in BLUEPRINT_TO_FRAPPE_FIELDTYPE


def _one_reference(defn: Any) -> bool:
    """A relation definition this backend builds: a single reference (one Link field). A missing kind or cardinality is
    the schema default (`reference`, `one`)."""
    return isinstance(defn, dict) and defn.get("kind", "reference") == "reference" and defn.get("cardinality", "one") == "one"


# BPL-033 slice 2 (Eldon's D21 on #917): the properties a set_property step writes on the engine, each as one property
# setter that the guarded writer reads back. Every other property is refused at plan (`unsupported_value_type`), so no
# step answers "applied" with nothing written: the engine holds no place for it (`/labels/ar`, `/min`, `/max`,
# `/computed`, `/onDelete`), or it changes storage or rights that an undo cannot put back exactly (`/type`, `/precision`,
# `/maxLength`, `/target`, `/visibleToRoles`, `/cardinality`, `/kind`, `/id`). `/labels` writes the English label, the
# one the engine holds (as `field.add` does). `/hidden`, `/description` and `/label` are kept for older callers.
WRITTEN_PROPERTIES: dict[str, dict[str, tuple[str, str]]] = {
    "field.set_property": {"/labels": ("label", "Data"), **{
        p: _BP_PROP_TO_FRAPPE[p] for p in ("/labels/en", "/label", "/required", "/readOnly", "/hidden", "/default",
                                           "/description", "/options")}},
    "relation.set_property": {"/labels": ("label", "Data"), "/labels/en": ("label", "Data"),
                              "/required": ("reqd", "Check")},
}
# `/unique` and `/indexed` write nothing (Q-603): they pass only when the engine field already holds the value.
HELD_ONLY_PROPERTIES = frozenset({"/unique", "/indexed"})
# What a step with no `after` writes when removing the property setter leaves the field holding another value (the field
# was created with it). A property not listed here cannot be unset on the engine, so such a step is refused, and so is a
# step that sets it from nothing (no `before`): its undo would be that unset, and a later failing step would lock the site.
UNSET_VALUES: dict[str, Any] = {"reqd": 0, "read_only": 0, "hidden": 0, "default": "", "description": "", "options": ""}


def unwritten_property(step: dict[str, Any], element: Any = None) -> bool:
    """True when a field or relation `set_property` step asks for something this backend does not write in full.
    `element` is the record's field or relation when the caller has it (the plan); else the step's `before` is read."""
    kind = step.get("kind")
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    prop, after = params.get("property"), params.get("after")
    if kind == "field.set_property" and prop in HELD_ONLY_PROPERTIES:
        return False
    written = WRITTEN_PROPERTIES.get(str(kind), {}).get(prop) if isinstance(prop, str) else None
    if written is None:
        return True
    if (after is None or params.get("before") is None) and written[0] not in UNSET_VALUES:
        return True
    if after is None:
        return False
    if prop != "/labels":
        return False
    if not (isinstance(after, dict) and isinstance(after.get("en"), str) and after["en"]):
        return True
    # Only the Arabic label changes: the engine label (the English one) stays, so nothing would be written.
    held = element.get("labels") if isinstance(element, dict) else params.get("before")
    return isinstance(held, dict) and held.get("en") == after["en"]


def _named_lists_only(entity_id: str, relations: Any) -> bool:
    """True when `relations`, inline on mapped `entity_id`, is a list of only the lists the mapping names, each once
    (`mapped_child_list`). Not a list, an entry that is not one of them, or the same list twice: False."""
    if not isinstance(relations, list) or not all(mapped_child_list(entity_id, rel) for rel in relations):
        return False
    return len({rel["id"] for rel in relations}) == len(relations)


def _split_references(step: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """BPL-033 (Q-968 point 1: the undo of a removal is built in full): the single references inline in an entity step's definition (`_one_reference`, text id and target, the
    engine's `restrict` delete as `relation.add` writes it), and the step with only its other relations. Ids that are not
    unique across all its relations give no references (nothing is let through)."""
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
    relations = defn.get("relations") if isinstance(defn.get("relations"), list) else []
    refs = [r for r in relations if _one_reference(r) and isinstance(r.get("id"), str) and isinstance(r.get("target"), str)
            and r.get("onDelete", "restrict") == "restrict"]
    ids = [r.get("id") for r in relations if isinstance(r, dict)]
    if len(ids) != len(relations) or len(set(map(str, ids))) != len(ids):
        return [], step
    rest = [r for r in relations if not any(r is x for x in refs)]
    return refs, {**step, "params": {**params, "definition": {**defn, "relations": rest}}}


def _references_left_to_the_engine(step: dict[str, Any], element: Any) -> bool:
    """BPL-033 (Q-968 point 1): an `entity.quarantine` of a mapped type that `unbuilt_definition_reason` refuses only for
    single references in the record's definition (`element`, else the step's), each of which the step's own definition
    carries too (the same id and target), so the plan's engine read of the step (`default_refusals`) covers every
    reference the undo would re-add."""
    if not is_contract_mapped_entity(_step_entity_id(step)):
        return False
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    held = element if isinstance(element, dict) else params.get("definition")
    if not isinstance(held, dict):
        return False
    held_refs, held_rest = _split_references({**step, "params": {**params, "definition": held}})
    own_refs, own_rest = _split_references(step)
    own = {(r["id"], r["target"]) for r in own_refs}
    if not held_refs or any((r["id"], r["target"]) not in own for r in held_refs):
        return False
    rest = held_rest["params"]["definition"]
    return unbuilt_definition_reason(own_rest, rest) is None and unbuilt_definition_reason(own_rest) is None


def unbuilt_definition_reason(step: Any, element: Any = None) -> str | None:
    """BPL-033: `unsupported_value_type` when the step asks for something this backend would not build, so it is refused
    rather than applied in part with the rest ignored in silence. None when the backend builds all of it. A step that
    only puts back what the engine still holds is let through by `FrappeRuntimeBackend._refuse_unbuilt`, which reads the
    engine; this function reads the step alone (and `element`, the relation the adapter's record holds, when given).

    - `entity.add` of an entity with no contract mapping that carries inline relations: the backend creates that type
      itself and no adapter creates inline relations (engine-adapter.md 9.4 item 4), so nothing would hold them. (A 0.4.0
      `relation.add` of a child table is refused too, below: this backend builds no child table yet.)
    - `entity.add` of a mapped built-in type whose inline relations are anything but the lists the mapping names, each
      once (`_named_lists_only`): the engine type already holds those, and nothing would hold any other (a list the
      mapping does not name: Q-968 point 2; a single reference or anything else: point 1, no engine field is made).
    - `entity.add` (mapped or not) or `field.add` with a field type the backend has no engine type for (for example
      `attachment`): the field would be dropped, or written as a plain text field.
    - `relation.add` that is not a single reference: it is written as one Link field, which holds neither a child table,
      nor many to many, nor many references.
    - `relation.quarantine` of a relation that is not a single reference (the record's `element` when given, else the
      step's definition; none at all is not shown to be one): the engine never held it, and its undo could not be built.
    - `field.set_property` or `relation.set_property` of a property `WRITTEN_PROPERTIES` does not list (`/type` among
      them, Eldon's D5 on #917, and `/cardinality` or `/kind` of a relation), or one it cannot unset: it would answer
      applied with nothing written (`unwritten_property`, Eldon's D21 on #917).
    - `field.quarantine` of a field, or `entity.quarantine` of a mapped entity with a field, whose type has no engine type (the
      record's `element` when given, else the step's definition): an older site answered applied to `/type` =
      `attachment`; its undo would re-add a field this backend refuses, so a later failing step would lock the site.
      The same for `entity.quarantine` of a mapped entity that holds inline relations other than the named lists (an older
      site answered applied to them): its undo, that `entity.add`, is refused above. A single reference the engine holds
      as this adapter placed it (`relation.add` wrote it) is let through by `_refuse_unbuilt` and, for the plan, by
      `FrappeRuntimeBackend.unbuilt_reason` and `default_refusals`.
    - `report.upsert` with no `entity`: there is no document type to put it on (the report's metric is not bound).
    - `entity.add` whose `fields` is not a list of objects (slice 3): the objects in it were built and the rest dropped."""
    if not isinstance(step, dict):
        return None
    kind = step.get("kind")
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
    if kind == "entity.add":
        fields = defn.get("fields") if isinstance(defn.get("fields"), list) else []
        if "fields" in defn and not (isinstance(defn["fields"], list) and all(isinstance(x, dict) for x in fields)):
            return "unsupported_value_type"  # slice 3 (Low 5 of #917): fields that are not objects were applied in part
        relations = defn.get("relations")
        entity_id = _step_entity_id(step)
        if relations and not is_contract_mapped_entity(entity_id):
            return "unsupported_value_type"
        if relations and not _named_lists_only(entity_id, relations):
            return "unsupported_value_type"  # Q-968 point 2 (a list the mapping does not name), point 1 (anything else)
        if any(isinstance(fld, dict) and not _engine_field_type_known(fld) for fld in fields):
            return "unsupported_value_type"
    elif kind == "field.add":
        if params.get("definition") is not None and not _engine_field_type_known(defn):
            return "unsupported_value_type"
    elif kind == "relation.add":
        if not _one_reference(defn):
            return "unsupported_value_type"
        # slice 4: the engine's Link only restricts a delete (the schema default); `cascade` or `set_null` would be
        # answered applied and not held (every template `cascade` is a child table, refused above)
        if defn.get("onDelete", "restrict") != "restrict":
            return "unsupported_value_type"
    elif kind == "relation.quarantine":
        held = element if isinstance(element, dict) else params.get("definition")
        if not _one_reference(held):
            return "unsupported_value_type"
    elif kind in WRITTEN_PROPERTIES:
        if unwritten_property(step, element):
            return "unsupported_value_type"
    elif kind == "field.quarantine" or (kind == "entity.quarantine" and is_contract_mapped_entity(_step_entity_id(step))):
        # An own type's undo (`entity.add`) writes nothing while the engine holds the type (slice 1, Eldon's change 1).
        held = element if isinstance(element, dict) else params.get("definition")
        fields = [held] if kind == "field.quarantine" else (held.get("fields") if isinstance(held, dict) else None)
        if isinstance(fields, list) and any(isinstance(fld, dict) and not _engine_field_type_known(fld) for fld in fields):
            return "unsupported_value_type"
        if kind == "entity.quarantine" and isinstance(held, dict) and held.get("relations") and not _named_lists_only(
                _step_entity_id(step), held["relations"]):
            return "unsupported_value_type"  # its undo would carry a refused relation (Q-968 points 1, 2)
    elif kind == "report.upsert":
        if not defn.get("entity") or not isinstance(defn.get("entity"), str):  # fix round 1 (L3): a list as the plan
            return "unsupported_value_type"
    return None


# BPL-033 slice C (Q-961 option 1, both founders 2026-12-24): the one list of settings a step carries that this backend
# answers "applied" without writing them. `not_written_settings` names each one a step really carries; the engine adapter
# returns them for the plan (`ChangeEngineAdapter.unwritten_settings`). Plain sentences, no engine name (ADR-0016). English
# only: the plan carries codes, no texts, so the Arabic sentences belong to the owner screen (S4b).
NOT_WRITTEN_SETTINGS: dict[str, str] = {
    "field_rule": "The limits or the calculation set for this field are not written to your business system yet.",
    "arabic_label": "Only the English name is written to your business system; the Arabic name is kept in the plan only.",
    "choice_labels": "The choices of this list are written by their values; their names are kept in the plan only.",
    "entity_details": "This detail of the record type is kept in the plan only; it is not written to your business system yet.",
    "inline_relations": "The lists and links named inside this record type are the ones your business system already holds; this change does not make them again, and their settings here are kept in the plan only.",
    "report_details": "This detail of the report is kept in the plan only; in your business system the report is a plain list.",
    "report_filters": "Nothing applies this report's filters yet; the report opens without them.",
    "location_no_record": "Branches and departments are kept in the plan only; your business system holds no record of them yet.",
    "warehouse_details": "The warehouse's name, city and parent location are kept in the plan only.",
    "engine_field_order": "Fields that come with your business system keep their own order on the form; only fields you added move.",
    "setting_not_written": "This setting is kept in the plan only; it is not written to your business system yet.",
    "role_scope_withheld": "A role limited to a branch, warehouse or department gets no access to records until such limits are built.",
    # fix round 1 (M2 of the RULES 42 review on #1118): workflows, roles, options and the kinds with no write
    "workflow_names": "The names of this workflow and its stages are kept in the plan only; your business system shows their short names.",
    "workflow_guards": "Your business system does not check the conditions set on this step: anyone allowed to take the step can take it, whatever the record holds.",
    "workflow_approval": "Your business system does not ask for the approval set on this step: anyone allowed to take the step completes it without that approval.",
    "workflow_notify": "Your business system tells nobody when this step is taken; the people to tell are kept in the plan only.",
    "workflow_step_kind": "The kind set for this step is kept in the plan only; it is not written to your business system.",
    "workflow_locks_editing": "Your business system does not lock the record at this stage as set; who may edit it there is not changed by this setting.",
    "role_details": "This setting of the role is kept in the plan only; it is not written to your business system.",
    "role_scope_values": "The places named for this role are not used: it reaches every record of the company, or its own records.",
    "role_action_not_given": "This right is not given in your business system yet: approving is not built, and a role that has hidden or read-only fields on this record type cannot add or change such records.",
    "nothing_written": "This change is kept in the plan only; nothing is written to your business system for it.",
}
_WRITTEN_SETTINGS = frozenset({("i18n", "/defaultLocale"), ("compliance", "/country")})  # `_sync_settings`


def _field_notes(where: str, fld: Any) -> list[tuple[str, str, str]]:
    if not isinstance(fld, dict):
        return []
    notes = [(where, "/" + k, "field_rule") for k in ("min", "max", "computed") if k in fld]
    labels = fld.get("labels")
    if isinstance(labels, dict) and labels.get("en") and any(k != "en" and v for k, v in labels.items()):
        notes.append((where, "/labels/ar", "arabic_label"))
    if isinstance(fld.get("options"), list) and any(isinstance(o, dict) and o.get("labels") for o in fld["options"]):
        notes.append((where, "/options", "choice_labels"))
    return notes


def _items(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _workflow_notes(where: str, defn: dict[str, Any]) -> list[tuple[str, str, str]]:
    """`_deploy_workflow` writes the states (id, kind) and the transitions (from, to, roles, the English action name);
    the workflow is named by its id. Everything else a workflow carries is listed here."""
    notes = [(where, "/labels", "workflow_names")] if defn.get("labels") else []
    for st in _items(defn.get("states")):
        at = f"{where}/states/{st.get('id')}"
        notes += [(at, "/labels", "workflow_names")] if st.get("labels") else []
        notes += [(at, "/locksEditing", "workflow_locks_editing")] if st.get("locksEditing") is True else []
    for tr in _items(defn.get("transitions")):
        at = f"{where}/transitions/{tr.get('id')}"
        notes += [(at, "/" + k, code) for k, code in (("guards", "workflow_guards"), ("approval", "workflow_approval"),
                                                       ("notify", "workflow_notify"), ("kind", "workflow_step_kind"))
                  if tr.get(k)]
        labels = tr.get("actionLabels")
        if isinstance(labels, dict) and any(k != "en" and v for k, v in labels.items()):
            notes.append((at, "/actionLabels/ar", "arabic_label"))
    return notes


def _role_notes(where: str, defn: dict[str, Any]) -> list[tuple[str, str, str]]:
    """`_upsert_role` writes the role (its id) and, by `_role_grants`, the grants of a company or own-records scope:
    read and delete, export only on a company scope with nothing hidden or read-only (ADR-0039 items 23 and 24), and
    create, update, submit and cancel only when nothing is hidden or read-only (RM-018). The
    right to approve is never given. A role's name, function, home view, admin mark (`isAdmin`) and chat restriction
    (`canUseChatActions` false) are not written to the engine; other layers may read them from the Blueprint."""
    notes = [(where, "/" + k, "role_details") for k in ("labels", "function", "homeView") if defn.get(k)]
    notes += [(where, "/isAdmin", "role_details")] if defn.get("isAdmin") is True else []
    notes += [(where, "/canUseChatActions", "role_details")] if defn.get("canUseChatActions") is False else []
    scope = defn.get("scope").get("type") if isinstance(defn.get("scope"), dict) else None
    if scope not in ("company", "own_records", "assigned_records"):
        notes.append((where, "/scope", "role_scope_withheld"))  # `_role_grants` withholds every grant of such a role
        return notes
    if defn["scope"].get("values"):  # fix round 2, Low 1: a company or own-records role reads no places
        notes.append((where, "/scope/values", "role_scope_values"))
    for p in _items(defn.get("permissions")):
        acts = [a for a in p.get("actions") if isinstance(a, str)] if isinstance(p.get("actions"), list) else []
        given = rule_flags(acts, masked=bool(p.get("hiddenFields") or p.get("readOnlyFields")), submittable=True,
                           scope=scope)
        notes += [(where, f"/permissions/{p.get('entity')}/actions/{a}", "role_action_not_given") for a in acts
                  if not given.get("write" if a == "update" else a)]  # submit and cancel need an engine read as well
    return notes


def not_written_settings(step: Any) -> list[tuple[str, str, str]]:
    """(element pointer, setting, code of `NOT_WRITTEN_SETTINGS`) for each setting `step` carries that is answered
    "applied" and not written (README "Still answered applied and not written"). `provenance` is metadata, not a setting.
    A report's `filters` are listed: nothing applies them (`_deploy_report` writes none)."""
    if not isinstance(step, dict):
        return []
    kind, where = step.get("kind"), str(step.get("pointer") or "")
    params = step.get("params") if isinstance(step.get("params"), dict) else {}
    defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
    segs = [s.replace("~1", "/").replace("~0", "~") for s in where.split("/")[1:]]
    notes: list[tuple[str, str, str]] = []
    if kind in ENGINE_NO_WRITE_KINDS:  # answered applied in dev and test only, refused elsewhere (Eldon's lock on #674)
        notes.append((where, "", "nothing_written"))
    elif kind == "option.add" and isinstance(defn.get("labels"), dict) and defn["labels"]:
        notes.append((where, "/labels", "choice_labels"))
    elif kind == "workflow.upsert":
        notes += _workflow_notes(where, defn)
    elif kind == "role.upsert":
        notes += _role_notes(where, defn)
    if kind == "field.add":
        notes += _field_notes(where, defn)
    elif kind == "relation.add":
        notes += [n for n in _field_notes(where, defn) if n[2] == "arabic_label"]
    elif kind == "entity.add":
        notes += [(where, "/" + k, "entity_details") for k in ("kind", "labels", "pluralLabels", "numbering", "components",
                                                                "workflow") if k in defn]
        if defn.get("relations") and is_contract_mapped_entity(_step_entity_id(step)):  # named lists (Q-968 point 2), held links
            notes.append((where, "/relations", "inline_relations"))
        for fld in defn.get("fields") if isinstance(defn.get("fields"), list) else []:
            if isinstance(fld, dict):
                notes += _field_notes(f"{where}/fields/{fld.get('id')}", fld)
    elif kind in ("field.set_property", "relation.set_property"):
        prop, after = params.get("property"), params.get("after")
        if prop == "/labels":
            notes += [n for n in _field_notes(where, {"labels": after}) if n[2] == "arabic_label"]
        elif prop == "/options":
            notes += _field_notes(where, {"options": after})
    elif kind == "report.upsert":
        notes += [(where, "/" + k, "report_details") for k in ("kind", "labels", "schedule") if defn.get(k)]
        if defn.get("filters"):
            notes.append((where, "/filters", "report_filters"))
        if isinstance(defn.get("metrics"), list) and defn["metrics"]:
            notes.append((where, "/metrics/ref", "report_details"))  # only `groupBy` is written (the report's columns)
            if any(isinstance(m, dict) and m.get("display") for m in defn["metrics"]):
                notes.append((where, "/metrics/display", "report_details"))
    elif kind in ("location.upsert", "location.disable"):
        if defn.get("kind") in ("branch", "department"):
            notes.append((where, "/kind", "location_no_record"))
        elif kind == "location.upsert" and defn.get("kind") == "warehouse":
            notes += [(where, "/" + k, "warehouse_details") for k in ("labels", "city", "parent") if k in defn]
    elif kind == "field.reorder" and len(segs) > 1 and is_contract_mapped_entity(segs[1]):
        notes.append((where, "/order", "engine_field_order"))  # #985 item 29: a type that has fields of its own
    elif kind == "settings.set" and (segs[0] if segs else "", params.get("property")) not in _WRITTEN_SETTINGS:
        notes.append((where, str(params.get("property") or ""), "setting_not_written"))
    return notes


def visibility_gaps(config: Any) -> set[tuple[str, str, str]]:
    """BPL-033 slice C (Q-961 option 1): (role, entity, field) for each Blueprint role that would read a field outside
    the field's `visibleToRoles` (empty or absent means every reader, so nothing to enforce). On the engine the one thing
    that keeps a field from a role is that role's own grant: its `hiddenFields` lays the field on a permission level the
    role does not read (`_grant_table`, role.upsert; a grant whose hidden field cannot be masked is withheld), and a
    caller's reads run as the caller's own engine user (`_execute_as_caller`). `readOnlyFields` does not hide. Our Tool
    API strips such a field from tool results (services/operate/toolapi/generate.py `field_access`), but the record path
    through this adapter does not pass there. So the rule is enforced when every role that reads the entity and is not in
    the list hides the field. Fail closed: a field of an entity held as a child (`kind` child, or a child-table relation's
    target) is a gap for every role outside the list that reads it or an entity holding it (`_hidden_tables`: a reader of
    the parent reads it), hidden or not, and always a gap of role "*" (fix round 1, Low 5: this backend writes no child
    table, so a holder named in the Blueprint proves nothing); "*" blocks the field and entity steps but no role step. A
    rule that is not a list of role ids (the schema forbids it; a role named twice is a list of ids: fix round 2, Low 2)
    is a gap of "*" too, and only its role ids count as
    allowed (fix round 1, Low 1: refused, never a retryable error). A role whose grant is withheld (its scope, or a hidden
    field the engine cannot keep from it) still counts as a reader (fail closed); `read_widens` judges a step that would
    give such a role its first real read. A grant is matched to an entity by the engine's type name (`entity_to_doctype`,
    N1 of #1118): a grant on `widget_` reads the fields of `widget`, one engine type."""
    cfg = config if isinstance(config, dict) else {}
    entities = [e for e in cfg.get("entities") or [] if isinstance(e, dict)]
    roles = [r for r in cfg.get("roles") or [] if isinstance(r, dict)]
    holders: dict[Any, set[Any]] = {}
    for e in entities:
        for r in e.get("relations") or []:
            if isinstance(r, dict) and r.get("kind") == "child_table":
                holders.setdefault(r.get("target"), set()).add(e.get("id"))
    children = {e.get("id") for e in entities if e.get("kind") == "child"} | set(holders)

    def held_by(eid: Any) -> set[Any]:  # the entity and every entity that holds it, up the child-table relations
        seen, todo = {eid}, [eid]
        while todo:
            for up in holders.get(todo.pop(), set()) - seen:
                seen.add(up)
                todo.append(up)
        return seen

    def engine_type(eid: Any) -> str | None:
        return entity_to_doctype(eid) if isinstance(eid, str) and eid else None

    gaps: set[tuple[str, str, str]] = set()
    for ent in entities:
        own_type = engine_type(ent.get("id"))
        for fld in ent.get("fields") or []:
            vis = fld.get("visibleToRoles") if isinstance(fld, dict) else None
            if not vis:
                continue
            allowed = {r for r in vis if isinstance(r, str)} if isinstance(vis, list) else set()
            if ent.get("id") in children or not (isinstance(vis, list) and all(isinstance(r, str) for r in vis)):
                gaps.add(("*", str(ent.get("id")), str(fld.get("id"))))
            for role in roles:
                if role.get("id") in allowed:
                    continue
                perms = [p for p in role.get("permissions") or [] if isinstance(p, dict)
                         and (p.get("entity") == ent.get("id") or (own_type and engine_type(p.get("entity")) == own_type))]
                hides = [isinstance(p.get("hiddenFields"), list) and fld.get("id") in p["hiddenFields"] for p in perms]
                if ent.get("id") in children:
                    reads = {engine_type(p.get("entity")) for p in role.get("permissions") or [] if isinstance(p, dict)}
                    if (reads - {None}) & {engine_type(e) for e in held_by(ent.get("id"))}:
                        gaps.add((str(role.get("id")), str(ent.get("id")), str(fld.get("id"))))
                elif not all(hides):
                    gaps.add((str(role.get("id")), str(ent.get("id")), str(fld.get("id"))))
    return gaps


_RETRY_CODES = frozenset({"engine_unavailable", "timeout", "concurrent_change", "site_not_ready"})  # engine RETRYABLE
_REACH = {"own_records": 1, "company": 2}  # `_role_grants`: every other scope withholds every grant (reach 0)
_OPENING_ACTIONS = ("read", "create", "update", "delete", "export")  # what reads, writes or carries a field away


def read_widens(before: Any, after: Any, config: Any, entities: set[str]) -> bool:
    """Fix round 1 (M1 of the RULES 42 review on #1118): True when the role definition `after` may give the role a read
    of a record field that `before` (the role as the site holds it) withheld or kept narrower; judged on what the step
    gives, not on who `visibility_gaps` counts as a reader. It widens when its scope reaches further (a branch, warehouse,
    department or missing scope reads nothing, own records some, the company all), when a (entity, hidden field) pair
    goes away (a hidden field the engine cannot keep from the role withholds its grant, and one held in a table field
    withholds every grant that embeds that table: `_role_grants`), when a grant on one of `entities` (the entities whose
    fields the role reads outside their rule) or on an entity holding one of them gains `read`, `create`, `update`,
    `delete` or `export` (slice F, Low 1 of #1118: on an older site a role that reads such a field gets no write or
    export of it either; compared by the engine's type name, so `widget_` is `widget`), or when a grant on a
    child entity goes away (a grant on a table type withholds the grants that embed it). Adding hidden fields, taking
    actions away, narrowing the scope and a grant on an unrelated entity give nothing. Not a dict: nothing is known, so
    it widens (fail closed)."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True
    cfg = config if isinstance(config, dict) else {}
    ents = [e for e in cfg.get("entities") or [] if isinstance(e, dict)]
    holders = [(str(e.get("id")), str(r.get("target"))) for e in ents for r in _items(e.get("relations"))
               if r.get("kind") == "child_table"]
    children = {str(e.get("id")) for e in ents if e.get("kind") == "child"} | {child for _, child in holders}
    relevant, todo = set(entities), list(entities)
    while todo:  # every entity that holds one of them, up the child-table relations
        child = todo.pop()
        for up in {h for h, c in holders if c == child} - relevant:
            relevant.add(up)
            todo.append(up)

    def reach(r: dict[str, Any]) -> int:
        return _REACH.get(r.get("scope").get("type") if isinstance(r.get("scope"), dict) else None, 0)

    def hidden(r: dict[str, Any]) -> set[tuple[str, str]]:
        return {(str(p.get("entity")), str(h)) for p in _items(r.get("permissions"))
                for h in (p.get("hiddenFields") if isinstance(p.get("hiddenFields"), list) else [])}

    def engine_type(entity: Any) -> str:
        return entity_to_doctype(entity) if isinstance(entity, str) and entity else str(entity)

    def opening(r: dict[str, Any]) -> set[tuple[str, str]]:  # slice F (Low 1 of #1118): what the role may do, by type
        return {(engine_type(p.get("entity")), a) for p in _items(r.get("permissions"))
                for a in (p.get("actions") if isinstance(p.get("actions"), list) else []) if a in _OPENING_ACTIONS}

    def granted(r: dict[str, Any]) -> set[str]:
        return {str(p.get("entity")) for p in _items(r.get("permissions"))}

    return (reach(after) > reach(before) or not hidden(before) <= hidden(after)
            or bool({t for t, _ in opening(after) - opening(before)} & {engine_type(e) for e in relevant})
            or bool((granted(before) - granted(after)) & children))


# ERP-030 (ADR-0135): a new document discount comes off the amount before VAT only. The engine writes its old default,
# "Grand Total", on every document, discounted or not, so taking that option away would refuse credit notes, drafts and
# orders that already exist. The option stays; the default changes, and a stored site rule refuses a real discount on
# any other basis than exactly "Net Total": the engine takes every other value as "including VAT", and trims the value
# only after the rule has run, so a rule that names "Grand Total" is passed by "Grand Total ".
_DISCOUNT_BASIS_FIELD = "apply_discount_on"
_DISCOUNT_BASIS = "Net Total"
# The percentage counts by itself: on an unknown basis the engine works the amount out as 0, stores the percentage, and
# a credit note made from that document then takes the real discount off the total.
_DISCOUNT_REFUSED = (
    f"{_DISCOUNT_BASIS_FIELD} != '{_DISCOUNT_BASIS}' and (discount_amount not in [None, 0, ''] "
    "or additional_discount_percentage not in [None, 0, ''])"
)
# A credit note or goods return against an existing document repeats the discount that document was posted with. A stored
# document carries the trimmed value, so only the exact old one is excepted. The exception is wider than that: the rule
# reads only the document it checks, never the original, so a credit note can also take a discount on the total when its
# original had a discount before VAT, or none. The print check remains the guard there.
# A credit note made from a goods return names no original (`return_against` is empty) and is refused with such a
# discount: from its own fields it looks like a free-standing credit note with a new one.
_DISCOUNT_REFUSED_UNLESS_RETURN = (
    f"{_DISCOUNT_REFUSED} and not "
    f"({_DISCOUNT_BASIS_FIELD} == 'Grand Total' and is_return == 1 and return_against not in [None, ''])"
)
# Only the types that have returns get the exception: a request could set `is_return` on any document.
SALES_DISCOUNT_RULES: dict[str, str] = {
    "Quotation": _DISCOUNT_REFUSED,
    "Sales Order": _DISCOUNT_REFUSED,
    "Delivery Note": _DISCOUNT_REFUSED_UNLESS_RETURN,
    "Sales Invoice": _DISCOUNT_REFUSED_UNLESS_RETURN,
}
_DISCOUNT_COPY_PATH = Path(__file__).resolve().parents[1] / "i18n" / "sales_discount_rule.json"


def apply_sales_discount_rule(f: Any, site_name: str) -> None:
    """Set the discount default and store the rule for each sales document type (ERP-030). No arithmetic changes.

    Safe to run again: it writes only what is missing or different, and puts a changed or switched-off rule back.
    The caller commits. Any failure is raised, so a site is never reported ready without the rule.
    """
    missing = [d for d in SALES_DISCOUNT_RULES if not f.db.table_exists(d)]
    if missing:  # before the first write. A site needs the accounting app, installed before this one.
        raise FrappeBackendError("engine_unavailable", stage="execute") from LookupError(
            f"no table for {', '.join(missing)}; the accounting app must be installed first")
    for doctype in SALES_DISCOUNT_RULES:
        # First, because a table statement commits. The column's own default must follow the field's: otherwise the engine
        # changes it at the next added field, and the DDL gate refuses every new field on this type (storage_not_additive).
        column = f.db.sql(
            "SELECT column_name, column_type, column_default FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
            (f"tab{doctype}", _DISCOUNT_BASIS_FIELD),
        )
        if not column or str(column[0][2]).strip("'") != _DISCOUNT_BASIS:
            f.db.sql_ddl(
                f"ALTER TABLE `tab{doctype}` ALTER COLUMN `{_DISCOUNT_BASIS_FIELD}` SET DEFAULT '{_DISCOUNT_BASIS}'"
            )

    copy = json.loads(_DISCOUNT_COPY_PATH.read_text(encoding="utf-8"))["strings"]["refusal"]
    store = PolicyStore(f)
    for doctype in SALES_DISCOUNT_RULES:
        def default() -> Any:
            return getattr(f.get_meta(doctype).get_field(_DISCOUNT_BASIS_FIELD), "default", None)

        if default() != _DISCOUNT_BASIS:
            f.make_property_setter({
                "doctype": doctype, "fieldname": _DISCOUNT_BASIS_FIELD, "property": "default",
                "value": _DISCOUNT_BASIS, "property_type": "Text",
            })
            f.clear_cache(doctype=doctype)
            if default() != _DISCOUNT_BASIS:
                raise FrappeBackendError("engine_unavailable", stage="execute") from LookupError(
                    f"the default of {doctype}.{_DISCOUNT_BASIS_FIELD} is still {default()!r}")
        wanted = {
            "policy_id": f"DISCOUNT_BEFORE_VAT_{doctype.upper().replace(' ', '_')}",
            "doctype": doctype,
            "policy_type": PolicyType.FIELD_CONSTRAINT.value,
            "target_field": _DISCOUNT_BASIS_FIELD,
            "condition_expr": SALES_DISCOUNT_RULES[doctype],
            "required_role": None,
            "error_message": f"{copy['en']}\n{copy['ar']}",
            "active": True,
            "stage": "validate",  # runs on save and on submit, after the engine has worked out the discount amount
        }
        stored = store.get_policy(wanted["policy_id"], site_id=site_name)
        if stored is None or any(getattr(stored, key) != value for key, value in wanted.items()):
            store.save_policy(RuntimePolicy(**wanted), site_id=site_name)


class FrappeBackendError(Exception):
    """Sanitized adapter-facing error raised by FrappeRuntimeBackend (never leaks engine details)."""

    def __init__(
        self,
        code: str,
        details: dict[str, Any] | None = None,
        stage: str = "execute",
        *,
        side_effect_free: bool = False,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.details = details or {}
        self.stage = stage
        self.side_effect_free = bool(side_effect_free)


class FrappeSiteResolver:
    """Maps opaque Blueprint tenant IDs to isolated Frappe site names injectively."""

    def __init__(
        self,
        site_map: dict[str, str] | None = None,
        default_domain: str = "localhost",
    ) -> None:
        self.site_map = dict(site_map or {})
        self.default_domain = default_domain
        seen_sites: dict[str, str] = {}
        default = str(default_domain).strip().rstrip(".").lower()
        # ADR-0099 2.3 (SEC-021): no site name holds a ":", the engine's job id separator. Checked on the raw value.
        if ":" in str(default_domain):
            raise FrappeBackendError("invalid_request", {"fields": ["/default_domain"]}, stage="validate")
        for tid, site in self.site_map.items():
            # Every key is a tenant id and every value a site name no other tenant resolves to (CE-SEC-011): one
            # that equals another, unmapped tenant's default ``<slug>.<default_domain>`` would put two tenants on
            # one site.
            if not is_valid_tenant_id(tid) or not isinstance(site, str) or ":" in site:
                raise FrappeBackendError("invalid_request", {"fields": ["/site_map"]}, stage="validate")
            norm_site = site.strip().rstrip(".").lower()
            if not norm_site or norm_site in seen_sites and seen_sites[norm_site] != tid:
                raise FrappeBackendError("invalid_request", {"fields": ["/site_map"]}, stage="validate")
            label, _dot, domain = norm_site.partition(".")
            other = label.replace("-", "_")
            if domain == default and other != tid and other not in self.site_map and _SAFE_TENANT_RE.fullmatch(other):
                raise FrappeBackendError("invalid_request", {"fields": ["/site_map"]}, stage="validate")
            seen_sites[norm_site] = tid

    def resolve(self, tenant_id: str) -> str:
        if not is_valid_tenant_id(tenant_id):
            raise FrappeBackendError(
                "invalid_request",
                {"fields": ["/context/tenantId"]},
                stage="validate",
                side_effect_free=True,
            )
        if tenant_id in self.site_map:
            return self.site_map[tenant_id]
        # Strictly injective: the tenant id rule forbids '-', '.', uppercase, and trailing '_',
        # so '_' -> '-' cannot collapse distinct tenant IDs onto the same site name.
        slug = tenant_id.replace("_", "-")
        return f"{slug}.{self.default_domain}"

    def tenant_of(self, site: Any) -> str | None:
        """The one tenant id whose site is exactly ``site`` (the inverse of ``resolve``), or ``None``.

        A ``site_map`` entry is matched on the exact site name the backend binds; any other site must be the
        default-domain name of a tenant that is NOT mapped elsewhere (``resolve`` of the candidate returns it back).
        No other spelling of a site (case, trailing dot, another domain) maps to a tenant."""
        if not isinstance(site, str) or not site:
            return None
        for tenant_id, mapped in self.site_map.items():
            if mapped == site:
                return tenant_id
        candidate = site.partition(".")[0].replace("-", "_")
        if not is_valid_tenant_id(candidate) or candidate in self.site_map:  # same rule as resolve(), so no raise
            return None
        return candidate if self.resolve(candidate) == site else None


def shadow_user_email(member_ref: str) -> str:
    """Derive deterministic non-PII internal shadow user identifier from memberRef (ADP-C-065)."""
    digest = hashlib.sha256(member_ref.encode("utf-8")).hexdigest()[:16]
    return f"mem_{digest}@shadow.internal.invalid"


# ERP-008 S2 (#1207, contract 5.9 "`full` mode disables every shadow user not listed"): exactly the form
# `shadow_user_email` writes. Only a user whose whole name has this form is taken for one this adapter made; a site
# holds one tenant (`FrappeSiteResolver` is injective), so every such user on it is this tenant's.
_SHADOW_USER_RE = re.compile(r"mem_[0-9a-f]{16}@shadow\.internal\.invalid")
# One read for the whole site, whatever its size: each candidate user, its `enabled` and how many roles it holds. The
# LIKE only narrows the read (`_` is no wildcard here); `_SHADOW_USER_RE` decides.
_SHADOW_USERS_SQL = (
    "SELECT u.`name`, u.`enabled`, COUNT(r.`name`) FROM `tabUser` u "
    "LEFT JOIN `tabHas Role` r ON r.`parent` = u.`name` AND r.`parenttype` = 'User' "
    "WHERE u.`name` LIKE %s GROUP BY u.`name`, u.`enabled`"
)


def shadow_users_on_site(db: Any) -> list[tuple[str, int, int]]:
    """Every shadow user on the bound site as (name, enabled, number of roles held), sorted by name. One query; a
    failed read raises (the caller fails closed)."""
    rows = db.sql(_SHADOW_USERS_SQL, ("mem%@shadow.internal.invalid",))
    return sorted((str(n), int(e or 0), int(c or 0)) for n, e, c in rows or () if _SHADOW_USER_RE.fullmatch(str(n)))


def enabled_shadow_user(db: Any, member_ref: str) -> str | None:
    """The memberRef's shadow user when it exists and is enabled, read on the caller's own connection ``db``.

    The one helper of ADR-0145 1.5: the act-as hook passes the live request's connection, `resolve_frappe_user`
    the connection of its site session. None when the user is missing, disabled or not readable.
    """
    email = shadow_user_email(member_ref)
    exists = getattr(db, "exists", None)
    if exists is None or not exists("User", email):
        return None
    return email if int(db.get_value("User", email, "enabled") or 0) == 1 else None


def shadow_user_label(member_ref: str) -> str:
    """Derive deterministic non-PII display label for Frappe User.first_name."""
    digest = hashlib.sha256(member_ref.encode("utf-8")).hexdigest()[:8]
    return f"Member {digest}"


class FrappeRuntimeBackend:
    """Real Frappe backend executing adapter operations against per-tenant Frappe sites."""

    def __init__(
        self,
        site_resolver: FrappeSiteResolver | None = None,
        frappe_factory: Callable[[], Any] | None = None,
        actor_roles: list[str] | None = None,
        auto_create_sites: bool = False,
        sites_path: str | None = None,
        offline_ddl_simulator: bool = False,
    ) -> None:
        # The offline DDL simulator is column-blind (it skips every drift comparison), so it is an
        # explicit opt-in, never inferred from a factory, and refused outside dev/test. An unset
        # CHANGE_ENGINE_ENV counts as production (ERP-027, fail closed).
        if offline_ddl_simulator and os.environ.get(ENGINE_ENV_VAR, "").strip().lower() not in OFFLINE_SIMULATOR_ENVS:
            raise FrappeBackendError("offline_ddl_simulator_forbidden", stage="validate")
        self._offline_ddl_simulator = offline_ddl_simulator
        # Eldon's lock: read once, here, with the adapter's rule (an unset, empty or unknown environment is production).
        self._production = is_production(False)
        self.site_resolver = site_resolver or FrappeSiteResolver()
        self._frappe_factory = frappe_factory
        self._actor_roles = list(actor_roles) if actor_roles is not None else list(GOVERNANCE_ACTOR_ROLES)
        self._auto_create_sites = auto_create_sites
        # ERP-022 #1052 Eldon 7: made absolute once, here, so a session inside a session (after the outer one changed
        # the working folder to it) looks in the same folder. None and "" stay as they are (no folder given).
        self._sites_path = os.path.abspath(sites_path) if sites_path else sites_path

    def _next_id(self, prefix: str) -> str:
        """A deployment id that never repeats, across objects and restarts: the audit table's primary key is the id
        and its intent insert is strict, so a per-object counter that restarted at 1 would collide with older rows.
        ``prefix_<32 hex>`` is inside the canonical id grammar (at most 100 characters)."""
        return f"{prefix}_{uuid.uuid4().hex}"

    @staticmethod
    def _safe_attr(obj: Any, *names: str) -> Any:
        cur = obj
        for name in names:
            try:
                cur = getattr(cur, name)
            except (AttributeError, RuntimeError):
                return None
        return cur

    def _acquire_frappe(self) -> Any:
        if self._frappe_factory is not None:
            return self._frappe_factory()
        try:
            import frappe  # type: ignore[import-not-found]
        except ImportError as exc:
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True) from exc
        if not hasattr(frappe, "connect") and self._safe_attr(frappe, "db") is None:
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
        return frappe

    @contextlib.contextmanager
    def _site_session(self, tenant_id: str, create_if_missing: bool = False) -> Iterator[tuple[Any, str]]:
        site_name = self.site_resolver.resolve(tenant_id)
        f = self._acquire_frappe()
        if hasattr(f, "init") and not hasattr(f, "ensure_site"):  # the real engine (the simulator has ensure_site)
            with self._engine_site_session(f, site_name) as pair:
                yield pair
            return

        prev_site = self._safe_attr(f, "local", "site")
        prev_user = self._safe_attr(f, "session", "user")
        prev_cwd = os.getcwd()
        changed_cwd = False
        switched = False
        yielded = False

        try:
            if self._sites_path and os.path.isdir(self._sites_path) and os.path.abspath(prev_cwd) != os.path.abspath(self._sites_path):
                os.chdir(self._sites_path)
                changed_cwd = True

            if create_if_missing and self._auto_create_sites and hasattr(f, "ensure_site"):
                f.ensure_site(site_name)

            if prev_site != site_name:
                if hasattr(f, "init"):
                    if self._sites_path:
                        try:
                            f.init(site=site_name, sites_path=".")
                        except TypeError:
                            f.init(site=site_name)
                    else:
                        f.init(site=site_name)
                if hasattr(f, "connect"):
                    try:
                        f.connect(site=site_name)
                    except TypeError:
                        f.connect()
                switched = True

            if hasattr(f, "init") and self._safe_attr(f, "local", "site") != site_name:
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
            if self._safe_attr(f, "db", "sql") is None:
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)

            yielded = True
            yield f, site_name
        except FrappeBackendError:
            raise
        except Exception as exc:
            err = FrappeBackendError(
                "engine_unavailable",
                stage="execute" if yielded else "acquire",
                side_effect_free=not yielded,
            )
            # ERP-022: only the simulator's own "this site does not exist" (a site it never made; it has no folders)
            # is told apart; no detail goes into the response. On the real engine a folder without its file is a
            # refusal (`_engine_site_session_once`). Not limited to before the yield for the simulator: a failed
            # init leaves it bound to that site, and its next session meets the missing site in the first query.
            missing = getattr(f, "IncorrectSitePath", None)
            err.site_missing = isinstance(missing, type) and isinstance(exc, missing)
            raise err from exc
        finally:
            if switched:
                try:
                    if prev_site:
                        if hasattr(f, "init"):
                            f.init(site=prev_site)
                        if hasattr(f, "connect"):
                            f.connect()
                    elif hasattr(f, "destroy") and not hasattr(f, "ensure_site"):
                        f.destroy()
                    elif hasattr(f, "local"):
                        f.local.site = prev_site
                    if prev_user and hasattr(f, "set_user"):
                        f.set_user(prev_user)
                except Exception:
                    pass
            if changed_cwd:
                try:
                    os.chdir(prev_cwd)
                except Exception:
                    pass

    @contextlib.contextmanager
    def _engine_site_session(self, f: Any, site_name: str) -> Iterator[tuple[Any, str]]:
        """One engine session at a time per process (#1052 item 5); waiting too long is a retryable refusal."""
        if not _ENGINE_SESSION_LOCK.acquire(timeout=_ENGINE_SESSION_WAIT_SECONDS):
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
        try:
            with self._engine_site_session_once(f, site_name) as pair:
                yield pair
        finally:
            _ENGINE_SESSION_LOCK.release()

    @contextlib.contextmanager
    def _engine_site_session_once(self, f: Any, site_name: str) -> Iterator[tuple[Any, str]]:
        """ERP-022, ADR-0157: one session on the real engine, which serves one site per process at a time.

        The engine's `init` returns at once when the process is already initialised, and `connect(site)` only calls it,
        so asking for site B in a process bound to A would run in A's database. Hence: a process another caller bound to
        a different site is refused, never unbound (`destroy()` would close that caller's connection and drop its open
        transaction); a process bound to this site is reused and not unbound, but it shares that caller's transaction (a
        commit inside the block, such as `persist_site_state`'s, also commits the caller's open work, and a block that
        fails leaves its writes in that transaction); an unbound one (or one left half-bound by a failed init) is cleared,
        bound here and unbound again on every exit, so sessions for A and then B work, and a block that wrote without
        committing is rolled back by that unbind. Before the yield three names must agree: the asked site's own
        `db_name`, read fresh from its `site_config.json` and never from the binding being checked (a failed forced
        `init` leaves the new site's name with the old site's config and connection), the bound config's `db_name`, and
        the connected database; the query also opens the engine's lazy connection, so a lost connection is a refusal."""
        bound = bool(self._safe_attr(f, "local", "initialised"))
        if bound and self._safe_attr(f, "local", "site") != site_name:
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
        prev_cwd = os.getcwd()
        sites_dir = os.path.abspath(self._sites_path or prev_cwd)  # the engine's own default is the working folder
        changed_cwd = owned = yielded = False
        try:
            if self._sites_path and os.path.isdir(self._sites_path) and os.path.abspath(prev_cwd) != os.path.abspath(self._sites_path):
                os.chdir(self._sites_path)
                changed_cwd = True
            if not bound:
                owned = True
                self._unbind(f)
                if self._sites_path:
                    f.init(site=site_name, sites_path=".")
                else:
                    f.init(site=site_name)
                f.connect(site=site_name)
            expected = self._site_db_name(sites_dir, site_name)
            if expected is None:  # #1052 r1 L1: say why when the folder or its file is the reason (no name, no path)
                self._log_site_folder_refusal(self._site_folder_state(sites_dir, site_name))
            db_name = self._safe_attr(f, "local", "conf", "db_name")
            if (expected is None or db_name != expected or self._safe_attr(f, "local", "site") != site_name
                    or self._safe_attr(f, "db", "sql") is None):
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
            rows = f.db.sql("SELECT DATABASE()")
            row = rows[0] if rows else None
            connected = (next(iter(row.values()), None) if isinstance(row, dict) else row[0]) if row else None
            if connected != expected:
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
            yielded = True
            yield f, site_name
        except FrappeBackendError:
            raise
        except Exception as exc:
            err = FrappeBackendError(
                "engine_unavailable", stage="execute" if yielded else "acquire", side_effect_free=not yielded
            )
            missing = getattr(f, "IncorrectSitePath", None)
            # ERP-022 #1047/#1052 Eldon 8, r1 M1: the engine says "does not exist" for a site folder without its
            # site_config.json too (half a restore), and for every site when the sites folder is gone or empty (a volume
            # not mounted); only a site whose folder is not in a sites folder that holds its marker is "not found".
            if not yielded and isinstance(missing, type) and isinstance(exc, missing):
                state = self._site_folder_state(sites_dir, site_name)
                err.site_missing = state == "absent"
                self._log_site_folder_refusal(state)
            else:
                err.site_missing = False
            raise err from exc
        finally:
            if owned:
                self._unbind(f)
            if changed_cwd:
                try:
                    os.chdir(prev_cwd)
                except Exception:
                    pass

    @staticmethod
    def _site_dir(sites_dir: str, site_name: str) -> str | None:
        """The site's folder under `sites_dir`, or None when the name is not one plain folder name inside it (empty,
        ".", "..", a separator or NUL)."""
        if not site_name or site_name in (".", "..") or "\0" in site_name or os.sep in site_name or (
                os.altsep and os.altsep in site_name):
            return None
        return os.path.join(sites_dir, site_name)

    @classmethod
    def _site_folder_state(cls, sites_dir: str, site_name: str) -> str:
        """Where the site's folder stands (ERP-022 Eldon 8, #1052 r1 M1 and L1):
        - "absent": the sites folder is there and the site's folder is not in it. "There" means the sites folder holds
          a regular `common_site_config.json`, which the engine container's entrypoint writes before anything else
          (`infra/dev/docker/entrypoint.sh`), so before any site is made; an empty folder is what a volume that is not
          mounted looks like. Limit: the entrypoint also writes it into a wrong but empty volume, which no file inside
          the folder can tell from a real first setup (open: it needs a durable list of live tenants outside the sites folder).
        - "sites_unusable": the sites folder is missing, no folder, cannot be opened, or has no such marker.
        - "no_file": the site's folder (or a link in its place) is there without its `site_config.json`.
        - "present": folder and file are there; "unknown": a bad name or any other failure to look.
        Only "absent" may read as "not found"; every other answer is a refusal. Both look-ups go through one open
        handle on the sites folder, so a mount between them cannot mix two folders. The marker is only looked at,
        never opened: it holds the Redis password."""
        if cls._site_dir(sites_dir, site_name) is None:
            return "unknown"
        try:
            fd = os.open(sites_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        except Exception:
            return "sites_unusable"
        try:
            try:
                if not stat.S_ISREG(os.stat(_SITES_MARKER, dir_fd=fd).st_mode):
                    return "sites_unusable"
            except Exception:
                return "sites_unusable"
            try:
                os.lstat(site_name, dir_fd=fd)
            except FileNotFoundError:
                return "absent"
            except Exception:
                return "unknown"
            try:
                os.stat(os.path.join(site_name, "site_config.json"), dir_fd=fd)
            except FileNotFoundError:
                return "no_file"
            except Exception:
                return "unknown"
            return "present"
        finally:
            os.close(fd)

    @staticmethod
    def _log_site_folder_refusal(state: str) -> None:
        """One internal log line per refusal the folder explains (#1052 r1 L1). No tenant, site, path or error text:
        the engine's own message names the site."""
        if state == "sites_unusable":
            _LOGGER.error("engine unavailable: the sites folder is missing, not a folder, cannot be opened or holds no "
                          "common_site_config.json (a volume not mounted?); this call is refused and nothing is taken as "
                          "new, while a site whose own settings file can still be read is still served (run book "
                          "adapter-recovery-required, case: sites folder unavailable)")
        elif state == "no_file":
            _LOGGER.error("engine refused: a site folder is there without its site_config.json (part-made or half "
                          "restored); it is not taken as new (run book adapter-recovery-required, case: site folder "
                          "without its settings file)")
        elif state == "unknown":
            _LOGGER.error("engine refused: could not tell whether the site folder exists; it is not taken as new")

    @classmethod
    def _site_db_name(cls, sites_dir: str, site_name: str) -> str | None:
        """ERP-022 #1052 M1: the `db_name` in the site's own `site_config.json` under `sites_dir`, read fresh; None when
        the name is not one folder inside `sites_dir`, or the file is missing, unreadable, not an object or has no name.
        Nothing from the file leaves this function but the name: the caller raises outside any `except`, so no parse
        error (which carries the file's text, password included) is chained to the refusal."""
        path = cls._site_dir(sites_dir, site_name)
        if path is None:
            return None
        try:
            with open(os.path.join(path, "site_config.json"), encoding="utf-8") as fh:
                config = json.load(fh)
        except Exception:
            return None
        name = config.get("db_name") if isinstance(config, dict) else None
        return name if isinstance(name, str) and name else None

    @staticmethod
    def _unbind(f: Any) -> None:
        """The engine's own `destroy()` (frappe 15.131.0 `frappe/__init__.py:434`: close the connection, release the
        binding). It closes before it releases, so when the close fails the binding is released here; if that fails too,
        the process stays bound to this site and every session for another site is refused. Either failure is logged
        internally with the error's class only (no site, no message, no config)."""
        try:
            f.destroy()
        except Exception as exc:
            release = getattr(getattr(f, "local", None), "__release_local__", None)
            try:
                if not callable(release):
                    raise RuntimeError("no release")
                release()
                _LOGGER.warning("engine session clean-up: close failed (%s); connection dropped unclosed, binding released",
                                type(exc).__name__)
            except Exception as exc2:
                _LOGGER.error("engine session clean-up: close and release failed (%s, %s); the process stays bound to "
                              "its site and other sites are refused until restart", type(exc).__name__, type(exc2).__name__)

    def _deployment_adapter(self, f: Any) -> FrappeDeploymentAdapter:
        # Offline mode is the explicit constructor flag only (simulated runtime, no real DDL);
        # an injected factory alone still gets Frappe's own inspection and fails closed.
        return _FieldDeploymentAdapter(
            frappe_module=f, in_memory=False, offline_ddl_simulator=self._offline_ddl_simulator,
            site_resolver=self.site_resolver,
        )

    def _ensure_state_table(self, f: Any) -> None:
        f.db.sql(
            """
            CREATE TABLE IF NOT EXISTS `tabChange Engine Blueprint State` (
                tenant_id VARCHAR(140) PRIMARY KEY,
                state VARCHAR(64) NOT NULL,
                site_class VARCHAR(32) NOT NULL,
                engine_target_json LONGTEXT NOT NULL,
                blueprint_id VARCHAR(140) NOT NULL,
                country_pack VARCHAR(16) NOT NULL,
                applied_json LONGTEXT,
                applied_ids_json LONGTEXT NOT NULL,
                history_json LONGTEXT NOT NULL,
                sync_version INT NOT NULL DEFAULT 0,
                config_json LONGTEXT NOT NULL,
                retained_json LONGTEXT NOT NULL,
                write_token VARCHAR(64) NULL
            )
            """
        )
        # BPL-033: a table made before the token column existed gets it on first touch
        if not f.db.sql(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
            (_STATE_TABLE, "write_token"),
        ):
            f.db.sql(f"ALTER TABLE `{_STATE_TABLE}` ADD COLUMN IF NOT EXISTS write_token VARCHAR(64) NULL")

    def _ensure_audit_table(self, f: Any) -> None:
        self._deployment_adapter(f)._ensure_audit_table()

    # ------------------------------------------------------------------ lifecycle & health
    @contextlib.contextmanager
    def _provision_lock(self, f: Any, site_name: str) -> Iterator[None]:
        """ERP-022 #1052 L-e: one provisioning per site at a time (a named lock on the session's connection, kept across
        its commits), so a second run waits, then finds the first run's copy and goes on only if it says the same."""
        dep = self._deployment_adapter(f)
        key = f"ce:provision:{hashlib.sha256(site_name.encode()).hexdigest()[:24]}"
        if dep.acquire_advisory_lock(key, wait_seconds=10) != 1:
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
        try:
            yield
        finally:
            dep.release_advisory_lock(key)

    def provision_tenant_site(self, tenant_id: str, params: dict[str, Any], site_state: dict[str, Any]) -> None:
        with self._site_session(tenant_id, create_if_missing=True) as (f, _site_name), self._provision_lock(f, _site_name):
            f.db.sql("SELECT 1")
            self._ensure_state_table(f)
            # ERP-022 #1052 item 8: a database holding another tenant's copy is not this tenant's (a site config copied
            # from another site): refuse before any default or copy is written. The other tenant is never named.
            if f.db.sql(f"SELECT 1 FROM `{_STATE_TABLE}` WHERE tenant_id <> %s LIMIT 1", (tenant_id,)):
                _LOGGER.error("provisioning refused: the site's database holds another tenant's state copy "
                              "(run book adapter-recovery-required, case: another tenant's copy)")
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
            # ERP-022 (#1047 review L1): a site that already holds a state copy is not new, whatever the read before said
            # (a site folder unreadable then, a restore): refuse before any write; a retry reads the copy. Only a copy
            # that says what this run would write (a re-run on a fresh site) goes on, and then only the ERP-030 rule is
            # applied again: never the defaults, never the copy.
            rows = f.db.sql(f"SELECT * FROM `{_STATE_TABLE}` WHERE tenant_id = %s", (tenant_id,), as_dict=True)
            if rows and not self._same_site_state(rows[0], site_state, tenant_id):
                raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True)
            self._ensure_audit_table(f)
            if rows:
                apply_sales_discount_rule(f, _site_name)
                stripped = self._strip_automatic_roles(f)
                if hasattr(f.db, "commit"):
                    f.db.commit()
                self._clear_doctype_caches(f, stripped)
                return

            # Apply ADR-0033, Q-23, and E0-7 #4 safe defaults when ERPNext settings DocTypes exist
            pack = str(params.get("countryPack", "sa")).lower()
            defaults = COUNTRY_DEFAULTS.get(pack, COUNTRY_DEFAULTS["sa"])

            if hasattr(f.db, "exists") and f.db.exists("Stock Settings"):
                f.db.set_value("Stock Settings", "Stock Settings", "valuation_method", "Moving Average")
                f.db.set_value("Stock Settings", "Stock Settings", "allow_negative_stock", 0)

            if hasattr(f.db, "exists") and f.db.exists("System Settings"):
                f.db.set_value("System Settings", "System Settings", "rounding_method", "Commercial Rounding")
                f.db.set_value("System Settings", "System Settings", "language", defaults["language"])
                f.db.set_value("System Settings", "System Settings", "time_zone", defaults["timezone"])
                f.db.set_value("System Settings", "System Settings", "country", defaults["country"])

            if hasattr(f.db, "exists") and f.db.exists("Accounts Settings"):
                f.db.set_value("Accounts Settings", "Accounts Settings", "enable_immutable_ledger", 1)

            # E0-7 #4: Mask Item.valuation_rate (permlevel=1) so low-privilege Sales roles cannot read item costs
            if hasattr(f, "get_meta"):
                try:
                    item_meta = f.get_meta("Item")
                    if item_meta and item_meta.get_field("valuation_rate"):
                        if hasattr(f, "make_property_setter"):
                            f.make_property_setter(
                                {
                                    "doctype": "Item",
                                    "fieldname": "valuation_rate",
                                    "property": "permlevel",
                                    "value": 1,
                                    "property_type": "Int",
                                }
                            )
                except Exception:
                    pass

            # ERP-030: discounts before VAT only. Not swallowed like the block above: a failure stops provisioning.
            apply_sales_discount_rule(f, _site_name)
            # ERP-008 S4 (ADR-0191): before the site is ready, built-in and automatic roles hold nothing off the list.
            stripped = self._strip_automatic_roles(f)

            if hasattr(f.db, "commit"):
                f.db.commit()
            self._clear_doctype_caches(f, stripped)

            self.persist_site_state(tenant_id, site_state, insert_only=True)

    def _same_site_state(self, row: Any, site_state: dict[str, Any], tenant_id: str | None = None) -> bool:
        try:
            have = self._site_state_from_row(row, tenant_id)
        except Exception:
            return False
        keys = ("state", "site_class", "engine_target", "blueprint_id", "country_pack", "applied", "applied_ids",
                "history", "sync_version", "config", "retained")
        return all(json.dumps(have[k], sort_keys=True, default=sorted) == json.dumps(site_state[k], sort_keys=True,
                                                                                    default=sorted) for k in keys)

    def persist_site_state(self, tenant_id: str, site_state: dict[str, Any], *, insert_only: bool = False) -> bool:
        """Write the tenant-database copy of the site state; the operation store stays the source of truth (BPL-033).

        `write_token` tags the write. With an `expect_token` key the write is a compare-and-set: it replaces the copy only
        while the copy still carries that token (None: a copy with no token, or no copy at all); otherwise it changes
        nothing and returns False, so a writer that was overtaken cannot put an older state over a newer one. Without
        `expect_token` the write is unconditional: the operation that still holds the site lock. `insert_only`
        (provisioning) never replaces a copy: an existing row is a refusal, and a row made in between fails the insert."""
        with self._site_session(tenant_id) as (f, _):
            self._ensure_state_table(f)
            if insert_only:
                if f.db.sql(f"SELECT tenant_id FROM `{_STATE_TABLE}` WHERE tenant_id = %s FOR UPDATE", (tenant_id,)):
                    if hasattr(f.db, "commit"):
                        f.db.commit()  # release the row lock
                    # provisioning committed its settings before this write: not side-effect free
                    raise FrappeBackendError("engine_unavailable", stage="execute")
            elif "expect_token" in site_state:
                # the row lock lasts until the commit below, so the check and the write are one step for other writers
                rows = f.db.sql(
                    f"SELECT write_token FROM `{_STATE_TABLE}` WHERE tenant_id = %s FOR UPDATE", (tenant_id,), as_dict=True
                )
                row = rows[0] if rows else None
                current = (row.get("write_token") if isinstance(row, dict) else row[0]) if row is not None else None
                if (row is None and site_state["expect_token"] is not None) or (
                    row is not None and current != site_state["expect_token"]
                ):
                    if hasattr(f.db, "commit"):
                        f.db.commit()  # nothing changed; release the row lock
                    return False
            f.db.sql(
                f"""
                INSERT INTO `{_STATE_TABLE}` (
                    tenant_id, state, site_class, engine_target_json, blueprint_id,
                    country_pack, applied_json, applied_ids_json, history_json,
                    sync_version, config_json, retained_json, write_token
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """ + ("" if insert_only else """
                ON DUPLICATE KEY UPDATE
                    state = VALUES(state),
                    site_class = VALUES(site_class),
                    engine_target_json = VALUES(engine_target_json),
                    blueprint_id = VALUES(blueprint_id),
                    country_pack = VALUES(country_pack),
                    applied_json = VALUES(applied_json),
                    applied_ids_json = VALUES(applied_ids_json),
                    history_json = VALUES(history_json),
                    sync_version = VALUES(sync_version),
                    config_json = VALUES(config_json),
                    retained_json = VALUES(retained_json),
                    write_token = VALUES(write_token)
                """),
                (
                    tenant_id,
                    site_state["state"],
                    site_state["site_class"],
                    json.dumps(site_state["engine_target"]),
                    site_state["blueprint_id"],
                    site_state["country_pack"],
                    json.dumps(site_state["applied"]) if site_state["applied"] is not None else None,
                    json.dumps(sorted(site_state["applied_ids"])),
                    json.dumps(site_state["history"]),
                    int(site_state["sync_version"]),
                    json.dumps(site_state["config"]),
                    json.dumps(site_state["retained"]),
                    site_state.get("write_token"),
                ),
            )
            if hasattr(f.db, "commit"):
                f.db.commit()
        return True

    def load_site_state(self, tenant_id: str) -> dict[str, Any] | None:
        try:
            with self._site_session(tenant_id, create_if_missing=False) as (f, _):
                self._ensure_state_table(f)  # adds the token column to a table made before it existed
                rows = f.db.sql(
                    f"""
                    SELECT tenant_id, state, site_class, engine_target_json, blueprint_id,
                           country_pack, applied_json, applied_ids_json, history_json,
                           sync_version, config_json, retained_json, write_token
                    FROM `{_STATE_TABLE}`
                    WHERE tenant_id = %s
                    """,
                    (tenant_id,),
                    as_dict=True,
                )
        except FrappeBackendError as exc:
            # ERP-022: only a site that does not exist (on the real engine: its folder is not there; a folder without its
            # site_config.json is a refusal, Eldon 8) is "no state" (a new tenant's site may not exist yet). A missing
            # table is made above and a missing row gives no rows. Any other failure is a refusal that can be retried:
            # read as "new", provision_site would write defaults and the state copy over an existing site.
            if getattr(exc, "site_missing", False):
                return None
            if exc.code != "engine_unavailable":
                raise
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True) from exc
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="acquire", side_effect_free=True) from exc
        if not rows:
            return None
        try:
            return self._site_state_from_row(rows[0], tenant_id)
        except Exception as exc:
            # a copy that cannot be read is never taken for no copy; a retry would read the same bytes, so it is not
            # retryable: the site is blocked until a person repairs the copy, or the recovery sweep rewrites it from an
            # operation-store row when there is one (contract 6: recovery_required, "no")
            err = FrappeBackendError("recovery_required", stage="acquire", side_effect_free=True)
            # #1047 round 2: the row's own token, so the recovery sweep can rewrite it from the store as a compare-and-set
            row = rows[0]
            err.damaged_copy_token = row.get("write_token") if isinstance(row, dict) else (row[12] if len(row) > 12 else None)
            raise err from exc

    @staticmethod
    def _site_state_from_row(row: Any, tenant_id: str | None = None) -> dict[str, Any]:
        """The copy as the engine hydrates it. ERP-022: a copy that parses but holds what `persist_site_state` never writes
        raises like one that does not parse (damaged, never hydrated). Only SQL NULL in applied_json is "nothing applied";
        `tenant_id`, when given, must be the row's own, exactly."""
        if not isinstance(row, dict):
            keys = (
                "tenant_id",
                "state",
                "site_class",
                "engine_target_json",
                "blueprint_id",
                "country_pack",
                "applied_json",
                "applied_ids_json",
                "history_json",
                "sync_version",
                "config_json",
                "retained_json",
                "write_token",
            )
            row = dict(zip(keys, row))
        snap = {
            "tenant_id": row["tenant_id"],
            "state": row["state"],
            "site_class": row["site_class"],
            "engine_target": json.loads(row["engine_target_json"]),
            "blueprint_id": row["blueprint_id"],
            "country_pack": row["country_pack"],
            "applied": json.loads(row["applied_json"]) if row.get("applied_json") else None,
            "applied_ids": json.loads(row["applied_ids_json"]),
            "history": json.loads(row["history_json"]),
            "sync_version": row["sync_version"],
            "config": json.loads(row["config_json"]),
            "retained": json.loads(row["retained_json"]),
            "write_token": row.get("write_token"),
        }

        def text(v: Any) -> bool:
            return isinstance(v, str) and v != ""

        def applied(v: Any) -> bool:  # what apply and rollback write: exactly {"artifactId", "revision": a revisionRef}
            return (isinstance(v, dict) and set(v) == {"artifactId", "revision"} and text(v["artifactId"])
                    and is_revision_ref(v["revision"]))

        def config(c: Any) -> bool:  # the sections of storage.SiteRecord with the kinds the adapter walks; no other key
            if not (isinstance(c, dict) and set(_COPY_CONFIG_SECTIONS) <= set(c)
                    and set(c) <= {*_COPY_CONFIG_SECTIONS, _COPY_CONFIG_EXTRA}):
                return False
            settings, extra = c["settings"], c.get(_COPY_CONFIG_EXTRA, [])
            return (isinstance(settings, dict) and set(settings) <= set(_COPY_SETTINGS)
                    and all(isinstance(doc, dict) for doc in settings.values())
                    and all(isinstance(c[k], list) and all(_copy_element_ok(k, e) for e in c[k])
                            for k in _COPY_CONFIG_SECTIONS if k != "settings")
                    and isinstance(extra, list) and all(text(p) for p in extra))

        def held(pointer: Any, v: Any) -> bool:  # one retained element, as a quarantine or a disable writes it
            index = v.get("index") if isinstance(v, dict) else None
            segs = _segs(pointer) if text(pointer) and pointer.startswith("/") else []
            defn = v.get("definition") if isinstance(v, dict) else None
            # the element was popped from its list by its key, the pointer's last segment (any of the three key names
            # may match, as keys were read before BPL-050 made `value` an option's key)
            keys = {str(defn[k]) for k in ("id", "order", "value") if isinstance(defn, dict) and defn.get(k) is not None}
            return (len(segs) >= 2 and isinstance(v, dict)
                    and set(v) == {"state", "definition", "index"} and v["state"] in _COPY_RETAINED_STATES
                    and _copy_element_ok(segs[-2], defn) and segs[-1] in keys
                    and isinstance(index, int) and not isinstance(index, bool) and index >= 0)

        target, version, ids = snap["engine_target"], snap["sync_version"], snap["applied_ids"]
        if not (
            text(snap["tenant_id"]) and (tenant_id is None or snap["tenant_id"] == tenant_id)
            and text(snap["state"]) and snap["state"] in SITE_STATES
            and text(snap["site_class"]) and snap["site_class"] in ELIGIBLE_LEVELS
            and isinstance(target, dict) and set(target) == {"adapter", "versionSet"}
            and text(target["adapter"]) and target["adapter"] in ACCEPTED_ADAPTER_IDS and text(target["versionSet"])
            and text(snap["blueprint_id"]) and text(snap["country_pack"])
            and (row.get("applied_json") is None or applied(snap["applied"]))
            and isinstance(ids, list) and all(text(i) for i in ids) and len(set(ids)) == len(ids)  # written as a set
            and isinstance(snap["history"], list) and all(applied(h) for h in snap["history"])
            and snap["applied"] == (snap["history"][-1] if snap["history"] else None)  # apply appends, rollback pops
            and {h["artifactId"] for h in snap["history"]} <= set(ids)  # each apply adds its id; nothing removes one
            and isinstance(version, int) and not isinstance(version, bool) and version >= 0
            and config(snap["config"])
            and isinstance(snap["retained"], dict) and all(held(p, v) for p, v in snap["retained"].items())
        ):
            raise ValueError("the site state copy holds a value the adapter never writes")
        snap["applied_ids"] = set(snap["applied_ids"])
        return snap

    def check_health(self, tenant_id: str, site_state_value: str | None = None) -> list[dict[str, str]]:
        if tenant_id == "platform":
            try:
                f = self._acquire_frappe()
                return [
                    {"name": "database", "status": "ok" if f is not None else "down"},
                    {"name": "workers", "status": "ok"},
                ]
            except FrappeBackendError:
                return [{"name": "database", "status": "down"}, {"name": "workers", "status": "down"}]

        with self._site_session(tenant_id) as (f, site_name):
            db_ok = False
            lock_ok = False
            recovery_blocked = site_state_value == "recovery_required"

            try:
                res = f.db.sql("SELECT 1")
                db_ok = bool(res)
            except Exception:
                db_ok = False

            try:
                dep = self._deployment_adapter(f)
                probe_lock = f"ce:health:{hashlib.sha256(site_name.encode()).hexdigest()[:24]}"
                got = dep.acquire_advisory_lock(probe_lock, wait_seconds=1)
                if got == 1:
                    lock_ok = True
                    dep.release_advisory_lock(probe_lock)
            except Exception:
                lock_ok = False

            try:
                self._ensure_audit_table(f)
                # E0-7 #2: Flag both RECOVERY_REQUIRED and stale unfinalized PREPARED rows
                rows = f.db.sql(
                    "SELECT COUNT(*) FROM `tabChange Engine Audit` WHERE status IN ('RECOVERY_REQUIRED', 'PREPARED')"
                )
                if rows and rows[0][0] > 0:
                    recovery_blocked = True
            except Exception:
                pass

            return [
                {"name": "database", "status": "ok" if db_ok else "down"},
                {"name": "site_lock", "status": "ok" if lock_ok else "degraded"},
                {"name": "recovery", "status": "down" if recovery_blocked else "ok"},
            ]

    # ------------------------------------------------------------------ plan inspection
    def inspect_step_plan(self, tenant_id: str, step: dict[str, Any], is_retained: bool) -> tuple[str, str] | None:
        """Inspect live Frappe column metadata and DDL plan gate for additive field steps."""
        pointer_segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        if names_reserved_field(step.get("kind"), step.get("subject"), step.get("params"), pointer_segs):
            return ("blocked", "protected_subject")  # CMP-046; execute_step refuses it again for every kind
        if step.get("kind") != "field.add" or is_retained:
            return None

        subject = step.get("subject") or {}
        parents = subject.get("parents") or []
        entity_id = str(parents[0]["id"]) if parents else "entity"
        defn = (step.get("params") or {}).get("definition") or {}
        if not isinstance(defn, dict):
            return None

        doctype = entity_to_doctype(entity_id)
        fieldname = _sanitize_custom_fieldname(str(defn.get("id") or subject.get("id") or "field"))
        bp_type = defn.get("type", "string")
        if bp_type not in BLUEPRINT_TO_FRAPPE_FIELDTYPE:
            return ("blocked", "unsupported_value_type")

        frappe_field_def = self._to_frappe_field_def(doctype, fieldname, defn)
        with self._site_session(tenant_id) as (f, _):
            dep = self._deployment_adapter(f)
            if dep.is_target_in_recovery_required(tenant_id, doctype):
                return ("blocked", "recovery_required")
            if getattr(f.db, "table_exists", None) and f.db.table_exists(doctype):
                if defn.get("visibleToRoles") and self._native_unmaskable(f.get_meta(doctype), entity_id, str(defn.get("id"))):
                    return ("blocked", "unsupported_value_type")
                plan = dep.inspect_ddl_plan(doctype, frappe_field_def)
                is_approved = plan.inspectable and plan.is_approved_additive_only
                if (
                    not is_approved
                    and plan.inspectable
                    and not defn.get("unique")
                    and not defn.get("indexed")
                    and len(plan.statements) == 1
                    and _DECIMAL_ADD_RE.match(plan.statements[0])
                ):
                    is_approved = True
                if not is_approved:
                    reason = "unique_or_index" if (defn.get("unique") or defn.get("indexed")) else "storage_not_additive"
                    return ("gated", reason)
        return None

    @staticmethod
    def _native_unmaskable(meta: Any, entity: str, field_id: str) -> bool:
        """Fix round 1 (L4): True when a field with a `visibleToRoles` rule would share its data with a native field of
        the type that sits on level 0 (its own name, or the contract's native field), or one the contract keeps on
        another record. `_hidden_fields` never moves a native field, so every grant that hides such a field is withheld
        whole, and while the field is put aside every role outside the rule loses its access to the type. A first-time
        `field.add` of it is refused at plan (`inspect_step_plan`); a restore, an `entity.add` and a site that already
        holds one are not (README, N4)."""
        names = {getattr(d, "fieldname", None) for d in meta.fields}
        natives = {field_id} & names
        if (entity, field_id) in CONTRACT_NATIVE_FIELDS:
            contract = CONTRACT_NATIVE_FIELDS[(entity, field_id)]
            if contract is None or contract not in names:
                return True
            natives.add(contract)
        return any(int(getattr(meta.get_field(n), "permlevel", 0) or 0) < 1 for n in natives)

    def _to_frappe_field_def(self, doctype: str, fieldname: str, defn: dict[str, Any]) -> dict[str, Any]:
        bp_type = defn.get("type", "string")
        frappe_type = BLUEPRINT_TO_FRAPPE_FIELDTYPE.get(bp_type, "Data")
        labels = defn.get("labels") if isinstance(defn.get("labels"), dict) else {}
        label = labels.get("en") or labels.get("ar") or str(defn.get("id") or fieldname).replace("_", " ").title()

        options = None
        if frappe_type == "Select" and isinstance(defn.get("options"), list):
            options = "\n".join(str(o.get("value") or o.get("id") or "") for o in defn["options"] if isinstance(o, dict))
        elif frappe_type == "Link" and defn.get("target"):
            options = entity_to_doctype(str(defn["target"]))

        return {
            "fieldname": fieldname,
            "fieldtype": frappe_type,
            "label": label,
            "reqd": 1 if defn.get("required") else 0,
            "read_only": 1 if defn.get("readOnly") else 0,
            "unique": 1 if defn.get("unique") else 0,
            "search_index": 1 if defn.get("indexed") else 0,
            "precision": defn.get("precision"),
            "length": defn.get("maxLength"),
            "options": options,
            # fix round 2 (Eldon 21): a yes/no default as the engine stores it ("1" or "0"), never the word "True"
            "default": str(int(defn["default"])) if isinstance(defn.get("default"), bool) else defn.get("default"),
        }

    # ------------------------------------------------------------------ step execution
    def accepts_step_kind(self, kind: Any) -> bool:
        """Whether `execute_step` runs this kind here; the engine adapter refuses every other kind at plan (Eldon F4 and
        his lock on the no-write kinds outside dev and test)."""
        return engine_accepts_step_kind(kind, production=getattr(self, "_production", True) is not False)

    @staticmethod
    def unbuilt_reason(step: dict[str, Any], element: Any = None) -> str | None:
        """The plan reason for a step this backend would only half build (`unbuilt_definition_reason`), or None. One
        exception (Q-968 point 1, the undo is built in full): an `entity.quarantine` of a mapped type whose only refused relations are single references, each
        also in the step's own definition, is judged on the engine instead, by `default_refusals` (the plan's one read of
        the engine per step list): its undo re-adds the record's definition, which `_refuse_unbuilt` lets through only
        while the engine holds every such reference (`_held_references_only`)."""
        reason = unbuilt_definition_reason(step, element)
        if reason and step.get("kind") == "entity.quarantine" and _references_left_to_the_engine(step, element):
            return None
        return reason

    def _refuse_unbuilt(self, f: Any, step: dict[str, Any], tenant_id: str | None = None) -> None:
        """Refuse a step `unbuilt_definition_reason` names, unless it only puts back what the engine still holds (Eldon's
        change 1 on #917; an undo or a rollback re-adds what a removal took away, on a site built before these refusals
        or on a new one). Read on the engine, never taken from the step, and never wider than that element:
        - `entity.add` of an entity with no contract mapping, when its type is on the engine and this adapter owns it (a
          type an earlier step of the same plan would make is not on the engine yet): `_add_entity` then writes nothing;
        - `entity.add` or `entity.quarantine` of a mapped type whose only refused relations are single references the
          engine holds now as this adapter placed them (`_held_references_only`; needs `tenant_id`): the undo of a
          removal, or the removal whose undo that is. `_add_entity` writes nothing for a relation;
        - `report.upsert` with no entity, when that report is on the engine, disabled, on the type a report with no
          entity was put on before (`_restorable_report`): execute then only enables it, never deploys it.
        Anything else, a replace among them, stays refused."""
        if not unbuilt_definition_reason(step):
            return
        kind = step.get("kind")
        if kind in ("entity.add", "entity.quarantine") and tenant_id is not None and self._held_references_only(
                f, tenant_id, step):
            return
        if kind == "entity.add":
            entity_id = _step_entity_id(step)
            doctype = entity_to_doctype(entity_id)
            if not is_contract_mapped_entity(entity_id) and self._adapter_owns_doctype(f, doctype):
                return
        elif kind == "report.upsert" and self._restorable_report(f, step):
            return
        elif kind == "field.set_property" and self._holds_refused_value(f, step):
            return
        raise self._refuse("unsupported_value_type")

    def _held_references_only(self, f: Any, tenant_id: str, step: dict[str, Any]) -> bool:
        """BPL-033 (Q-968 point 2 keeps every list the mapping does not name refused): True when the step is an `entity.add`
        or `entity.quarantine` of a mapped type, its definition with its single references left out is one this backend
        builds in full (`unbuilt_definition_reason`), and every such reference, each id once, is a field the engine holds
        NOW: a visible Link to the type of its `target`, placed by this adapter (`_adapter_placed`; `relation.add` wrote
        it). Read on the engine, never taken from the step. Anything else, a field placed by hand or hidden among them, is
        False. Read-only; a failed read raises."""
        refs, rest = _split_references(step)
        entity_id = _step_entity_id(step)
        if not refs or not is_contract_mapped_entity(entity_id) or unbuilt_definition_reason(rest) is not None:
            return False
        doctype = entity_to_doctype(entity_id)
        if not self._doctype_exists(f, doctype):
            return False
        meta = f.get_meta(doctype)
        for rel in refs:
            fieldname = _sanitize_custom_fieldname(rel["id"])
            held = meta.get_field(fieldname)
            if (held is None or getattr(held, "fieldtype", None) != "Link"
                    or getattr(held, "options", None) != entity_to_doctype(rel["target"])
                    or int(getattr(held, "hidden", 0) or 0)  # `_add_entity` would not show it again
                    or not self._adapter_placed(f, tenant_id, doctype, fieldname)):
                return False
        return True

    # The Blueprint types whose engine field `_to_frappe_field_def` makes from the type alone (no options to compare).
    _HELD_TYPE_CHECK = frozenset(BLUEPRINT_TO_FRAPPE_FIELDTYPE) - {"select", "link"}

    def _holds_refused_value(self, f: Any, step: dict[str, Any]) -> bool:
        """BPL-033 fix round 1 (M4; the coordinator's choice under the partner's delegation, for Eldon's line-by-line
        read): a `field.set_property` of a property this backend does not write passes, writing nothing, when the engine
        field already holds exactly what the step sets. Only `/type` is compared: the field's type is
        the one this backend makes for the target type, with no options (an older site answered applied to `/type` and
        wrote nothing, so its rollback asks for the type the engine still holds). A missing field, another type, a type
        with options, a Select or Link target, an unset, or any other property is False: `/precision`, `/maxLength` and
        `/target` have an engine value too but are not extended here."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        after = params.get("after")
        if step.get("kind") != "field.set_property" or params.get("property") != "/type":
            return False
        if not isinstance(after, str) or after not in self._HELD_TYPE_CHECK:
            return False
        doctype, fieldname = self._step_field(step)
        if not self._doctype_exists(f, doctype):
            return False
        held = f.get_meta(doctype).get_field(fieldname)
        return (held is not None and getattr(held, "fieldtype", None) == BLUEPRINT_TO_FRAPPE_FIELDTYPE[after]
                and not getattr(held, "options", None))

    @staticmethod
    def writes_nothing(step: dict[str, Any]) -> bool:
        """True for a field or relation `set_property` this backend never writes: a `/unique` or `/indexed` it lets
        through only when the engine already holds the value, or a refused property it lets through only when the engine
        already holds the target (`_holds_refused_value`). When such a step ran, it wrote nothing, so its undo during
        compensation writes nothing either (the record alone goes back)."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        written = WRITTEN_PROPERTIES.get(str(step.get("kind")))
        return written is not None and params.get("property") not in written

    def engine_holds_value(self, tenant_id: str, step: dict[str, Any]) -> bool:
        """The plan's read of `_holds_refused_value`, on the engine. Read-only."""
        with self._site_session(tenant_id) as (f, _):
            return self._holds_refused_value(f, step)

    # A report with no entity was deployed on this type before BPL-033 (`_deploy_report`'s default).
    NO_ENTITY_REPORT_TYPE = _NO_ENTITY_REPORT_TYPE = "sales_order"

    def legacy_report_refusal(self, tenant_id: str, step: dict[str, Any], legacy: dict[str, Any]) -> str | None:
        """BPL-033 slice 3: the plan's read of whether the report this step's pointer names is on the engine exactly as the
        old code left the record's no-entity definition `legacy`, and ours (`_legacy_refusal`, read-only); None when it is.
        The engine adapter asks it before it lets a `report.upsert` with an entity replace that report in place; the write
        asks it again under the report engine's locks (`_deploy_report`)."""
        with self._site_session(tenant_id) as (f, _):
            rep_id, dep = self._step_report_id(step), self._deployment_adapter(f)
            reason = self._legacy_refusal(f, dep, tenant_id, rep_id, self._read_report(f, rep_id), legacy)
            # slice E (L1 of #1128): then the hold on the type the fix writes on, as for any report step
            return reason or ("recovery_required" if self._report_type_held(f, dep, tenant_id, step) else None)

    @staticmethod
    def _step_report_id(step: dict[str, Any]) -> str:
        """The report the step's pointer names (H1: the subject and the definition must name the same one)."""
        segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        return segs[-1] if segs else ""

    @staticmethod
    def _read_report(f: Any, rep_id: str) -> dict[str, Any] | None:
        """The engine's whole report row, or None (no id, or no such report). A failed read is a side-effect-free
        `engine_unavailable` (fix round 1, L1): nothing has been written when it is read."""
        if not rep_id:
            return None
        try:
            return f.get_doc("Report", rep_id).as_dict() if f.db.exists("Report", rep_id) else None
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc

    _REPORT_AUDIT_SQL = ("SELECT deployment_id, status, outcome_json, site_id FROM `tab{table}` "
                         "WHERE site_id IN ({ids}) AND doctype = %s")

    def _report_ours(self, f: Any, tenant_id: str, row: dict[str, Any]) -> bool:
        """BPL-033 slice 4: did this adapter make the report the engine holds under this name? Read on the engine, as
        `_adapter_placed` reads a field: the row is in the adapter's module and not standard, and an `APPLIED` audit row
        of a report deployment of this adapter (a `dep_rep_` id of the adapter's own shape, `adapter_made`) for this site,
        on the report's type, names exactly the stored name. A report made by hand, shipped with the engine, held under
        another spelling, or made by the direct report endpoint (its ids are never of that shape: it refuses them; #1115
        M2) is none of these. A failed read raises.
        Not proven: a report of ours deleted and made again by hand in the adapter's module under the same name."""
        name = row.get("name")
        if not isinstance(name, str) or row.get("module") != "Change Engine" or row.get("is_standard") != "No":
            return False
        if not f.db.table_exists(self._AUDIT_TABLE):
            return False
        read_ids = _read_site_ids(tenant_id, f, self.site_resolver)
        rows = f.db.sql(self._REPORT_AUDIT_SQL.format(table=self._AUDIT_TABLE, ids=", ".join(["%s"] * len(read_ids))),
                        (*read_ids, row.get("ref_doctype")))
        for deployment_id, status, outcome_json, site_id in rows or []:
            try:
                stored = json.loads(outcome_json or "null")
            except (TypeError, ValueError):
                continue
            if (isinstance(deployment_id, str) and deployment_id.startswith("dep_rep_") and adapter_made(deployment_id)
                    and status == "APPLIED" and site_id in read_ids and isinstance(stored, dict)
                    and stored.get("report_name") == name):
                return True
        return False

    def _restorable_report(self, f: Any, step: dict[str, Any]) -> str | None:
        """The engine report a no-entity `report.upsert` may enable again, or None: the report the step names exists, is
        disabled, and sits on the type a no-entity report was deployed on. A failed read raises."""
        rep_id = self._step_report_id(step)
        row = f.db.get_value("Report", rep_id, ["ref_doctype", "disabled"]) if rep_id else None
        if not row or int(row[1] or 0) != 1 or row[0] != entity_to_doctype(self._NO_ENTITY_REPORT_TYPE):
            return None
        return rep_id

    def _report_write_refusal(self, f: Any, dep: Any, tenant_id: str, rep_id: str, row: dict[str, Any] | None) -> str | None:
        """BPL-033 slice B (Q-960 option 1, both founders 2026-12-24: stop before anything is written and say so): why the
        plan path may not write the report the engine holds now (`row`; None when there is none), or None. One source for
        the plan, readiness, the step before any write and the step again under the report engine's locks:
        - a report we did not make: `protected_subject` (slice 4, `_report_ours`);
        - our report, no longer what our newest deployment of it left there: `report_changed`. The compare is the direct
          door's (`report_differs_from_last_write`): Custom Role readers included, a hand switch-off or switch-on counts;
        - our report whose deciding row recorded nothing to compare (written before slice 5 A): `report_unverifiable`
          (the stricter reading, Q-960 and ADR-0161 are silent);
        - no report, while a deployment of the adapter names it: no code of ours deletes a report, so a person did:
          `report_changed`, never made again. The same when only a deployment of the direct report endpoint names it,
          applied or undone (#1115 M2, the strict answer: `_named_by_direct_door`). A name no deployment ever named is
          a new report.
        Read-only. A failed read is a side-effect-free `engine_unavailable`."""
        try:
            if row is None:
                if f.db.exists("Report", rep_id):
                    raise LookupError("a read said no report for a report the engine holds")  # never taken for none
                if not f.db.table_exists(self._AUDIT_TABLE):
                    return None
                if dep.report_named_by_adapter(tenant_id, rep_id) is not False:
                    return "report_changed"
                return "report_changed" if self._named_by_direct_door(dep, tenant_id, rep_id, f.db.sql) else None
            if not self._report_ours(f, tenant_id, row):
                return "protected_subject"
            differs = dep.report_differs_from_last_write(tenant_id, row)
            if differs is True and self._unfinished_switch(f, dep, tenant_id, row):
                return "report_unfinished"
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        if differs is False:
            return None
        return "report_changed" if differs is True else "report_unverifiable"

    @staticmethod
    def _named_by_direct_door(dep: Any, tenant_id: str, rep_id: str, sql: Any) -> bool:
        """#1115 M2: does an `APPLIED` or `ROLLED_BACK` report deployment of this site that the adapter did not make (an
        id not of the adapter's shape: the direct report endpoint's) name the report, compared as
        `report_named_by_adapter` compares (`same_report_names`: the store's own collation through ``sql``, the engine's
        query function, and a wider fold; BPL-033 accents)? Read newest first through `_report_rows_newest_first`, whose rows carry no id: a row naming it that is
        not the adapter's is told by `report_named_by_adapter` having said no (an adapter row is never `ROLLED_BACK`: the
        revert endpoint refuses its ids). A failed read raises; an unreadable row raises only when no readable row names
        the report (never "no")."""
        unreadable, unmatched = None, []
        for _status, outcome in dep._report_rows_newest_first(tenant_id):
            if isinstance(outcome, Exception):
                unreadable = unreadable or outcome
                continue
            named = outcome.get("report_name") if isinstance(outcome, dict) else None
            if isinstance(named, str) and named.strip().casefold() == rep_id.strip().casefold():
                return True
            unmatched.append(named)
        if same_report_names(rep_id, unmatched, sql):
            return True
        if unreadable is not None:
            raise unreadable
        return False

    def _unfinished_switch(self, f: Any, dep: Any, tenant_id: str, row: dict[str, Any]) -> bool:
        """#1115 M3: is the report exactly what a held switch of ours (a `dep_rep_` row `PREPARED` or `RECOVERY_REQUIRED`
        whose stored outcome names it) meant to write (`written_report`, readers included)? Then the change since our
        last `APPLIED` row is our own unfinished write, not a person's: still refused, only the internal reason differs
        (`report_unfinished`). A bare `PREPARED` row stores nothing, so it cannot be known. A failed read raises."""
        read_ids = _read_site_ids(tenant_id, f, self.site_resolver)
        rows = f.db.sql(self._REPORT_AUDIT_SQL.format(table=self._AUDIT_TABLE, ids=", ".join(["%s"] * len(read_ids))),
                        (*read_ids, row.get("ref_doctype")))
        now = report_fingerprint({**row, "custom_role_readers": dep._custom_role_readers(row.get("name"))})
        for deployment_id, status, outcome_json, _site in rows or []:
            if not (isinstance(deployment_id, str) and deployment_id.startswith("dep_rep_") and adapter_made(deployment_id)
                    and status in ("PREPARED", "RECOVERY_REQUIRED")):
                continue
            try:
                stored = json.loads(outcome_json or "null")
            except (TypeError, ValueError):
                continue
            if isinstance(stored, dict) and stored.get("report_name") == row.get("name") and stored.get("written_report") == now:
                return True
        return False

    def _refuse_report(self, reason: str, rep_id: str = "") -> FrappeBackendError:
        """The refusal for a `_report_write_refusal` reason. On the wire it is `protected_subject` with the step's
        number (the step names the report): the contract's plan reason codes are a closed list (engine-adapter.md 5.4).
        `report_changed` and `report_unverifiable` (the direct door's codes, ADR-0161) go to the internal log with the
        report id, and stay on the error as `report_reason`, until a contract change adds a code for them."""
        logger.warning("report step refused before any write: %s (%s)", reason, rep_id)
        exc = self._refuse("protected_subject")
        exc.report_reason = reason  # type: ignore[attr-defined]
        return exc

    def _report_step_refusal(self, f: Any, dep: Any, tenant_id: str, step: dict[str, Any]) -> str | None:
        """The `_report_write_refusal` of a `report.upsert` or `report.disable` as execute will judge it, read now; None for
        any other step. A legacy fix in place is judged by `_legacy_refusal` instead (the engine adapter never asks for
        it), and so is the enable of a legacy report (`_restorable_report`). #1115 M2 (b): taking a report that is gone
        out of the Blueprint writes nothing over anybody, so its `report.disable` passes (and writes nothing)."""
        kind = step.get("kind")
        if kind not in ("report.upsert", "report.disable"):
            return None
        rep_id = self._step_report_id(step) if kind == "report.upsert" else self._disabled_report_id(step)
        row = self._read_report(f, rep_id)
        if kind == "report.upsert" and unbuilt_definition_reason(step) and self._restorable_report(f, step):
            defn = (step.get("params") or {}).get("definition")
            legacy = self._legacy_refusal(f, dep, tenant_id, rep_id, row, defn if isinstance(defn, dict) else {}, enable=True)
            return "report_changed" if legacy else None  # a change of our report: readiness refuses it too
        if kind == "report.upsert":
            return self._report_write_refusal(f, dep, tenant_id, rep_id, row)
        if row is None and self._report_write_refusal(f, dep, tenant_id, rep_id, row) == "report_changed":
            return None
        return self._disable_refusal(f, dep, tenant_id, rep_id, row)

    def _disable_refusal(self, f: Any, dep: Any, tenant_id: str, rep_id: str, row: dict[str, Any] | None) -> str | None:
        """#1115 review of Eldon's side, M1: the `_report_write_refusal` of a `report.disable`, except that a report whose
        deciding row recorded no stamp may still be switched off when that row is our own unstamped switch
        (`switched_report`, `_switch_record_refusal`) and the report is still exactly what that switch left. It writes only
        the `disabled` column and is never stamped (`stamp` in the disable branch). Only the disable asks this: a plan's
        upsert with an entity, the direct door and the deploy path still read such a report as `report_unverifiable`;
        the put-back and the fix in place judge a report with no stamp by the old code's content instead
        (`_legacy_refusal`; #1115 FC4). Read-only."""
        reason = self._report_write_refusal(f, dep, tenant_id, rep_id, row)
        if reason != "report_unverifiable" or row is None:
            return reason
        return self._switch_record_refusal(f, dep, tenant_id, row)

    def _switch_record_refusal(self, f: Any, dep: Any, tenant_id: str, row: dict[str, Any]) -> str | None:
        """#1115 review of Eldon's side, M1: the deciding row of `report_differs_from_last_write` (the newest report row
        of this site that names the report, `APPLIED`, or `ROLLED_BACK` with `REPORT_DISABLED`), read the same way; never
        an older one. None when it is our `APPLIED` unstamped switch and the report, Custom Role readers included, is
        exactly its `switched_report`; `report_changed` when it differs (a person's edit since that switch, of any
        field); `report_unverifiable` when there is no such record. A failed read is a side-effect-free
        `engine_unavailable`; an unreadable row raises when no readable row decides, as there."""
        name = row.get("name")
        try:
            unreadable: Exception | None = None
            for status, outcome in dep._report_rows_newest_first(tenant_id):
                if isinstance(outcome, Exception):
                    unreadable = unreadable or outcome
                    continue
                if not isinstance(name, str) or outcome.get("report_name") != name:
                    continue
                if status == "ROLLED_BACK" and outcome.get("disposition") == "REPORT_DISABLED":
                    return "report_unverifiable"
                if not (status == "APPLIED" and outcome.get("status") == "APPLIED"):
                    continue
                switched = outcome.get("switched_report")
                if outcome.get("written_report") is not None or not isinstance(switched, dict):
                    return "report_unverifiable"
                now = report_fingerprint({**row, "custom_role_readers": dep._custom_role_readers(name)})
                return None if now == switched else "report_changed"
            if unreadable is not None:
                raise unreadable
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        return "report_unverifiable"

    def _legacy_refusal(self, f: Any, dep: Any, tenant_id: str, rep_id: str, row: dict[str, Any] | None,
                        legacy: dict[str, Any], *, enable: bool = False) -> str | None:
        """#1115 M4, M5: the one check for the two writes to a legacy report, the fix in place (`legacy` is the record's
        no-entity definition, or the fix's on its way back) and the enable (`enable`, `legacy` the definition the step
        puts back). None, or a reason on the wire. The row must be what the old code wrote for `legacy`
        (`legacy_report_refusal`), one we made (`_report_ours`: an `APPLIED` `dep_rep_` row of this site names it, as the
        old code's report deployments did; #1115 N1), with no Custom Role reader (the old code made none), and, where one
        of our deployments stamped it, still our last write (`report_differs_from_last_write`). With no stamp, the
        content compare is the only check of its content, and it skips the fields the old code never wrote (description,
        letter head and the like). The enable ignores the switch-off alone, as accepted on #917 (Eldon's change 1: a
        report with no entity held disabled on its old type is only enabled): a plan before slice B switched it off with
        no row, which reads like a person's switch-off. A failed read is a side-effect-free `engine_unavailable`."""
        reason = legacy_report_refusal({**row, "disabled": 0} if enable and isinstance(row, dict) else row, legacy)
        if reason or not isinstance(row, dict):
            return reason or "unsupported_value_type"
        try:
            if not self._report_ours(f, tenant_id, row):
                return "protected_subject"
            if dep._custom_role_readers(rep_id):
                return "protected_subject"
            differs = dep.report_differs_from_last_write(tenant_id, row)
            if differs is True and enable:
                differs = dep.report_differs_from_last_write(tenant_id, {**row, "disabled": 0})
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        return "protected_subject" if differs is True else None

    @staticmethod
    def _disabled_report_id(step: dict[str, Any]) -> str:
        subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
        segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        return str(subject.get("id") or (segs[-1] if segs else ""))

    def report_gone(self, tenant_id: str, step: dict[str, Any]) -> bool:
        """#1115 M2 (b): is the report this `report.disable` names absent from the engine? Read-only; a failed read is a
        side-effect-free `engine_unavailable` (`_read_report`)."""
        with self._site_session(tenant_id) as (f, _):
            return self._read_report(f, self._disabled_report_id(step)) is None

    def inspect_report_plan(self, tenant_id: str, step: dict[str, Any]) -> tuple[str, str] | None:
        """BPL-033 slice B: the plan's answer for a report step, with execute's own check (`_report_step_refusal`), so a
        plan never says "will apply" where the apply refuses for a person's change. Then, as execute asks it, the hold on
        the type its write locks (slice E, L1 of #1128: `recovery_required`). Read-only."""
        with self._site_session(tenant_id) as (f, _):
            dep = self._deployment_adapter(f)
            reason = self._report_step_refusal(f, dep, tenant_id, step)
            held = not reason and self._report_type_held(f, dep, tenant_id, step)
        if reason:
            logger.warning("report step blocked at plan: %s (%s)", reason, step.get("pointer"))
            return ("blocked", "protected_subject")
        return ("blocked", "recovery_required") if held else None

    def _report_type_held(self, f: Any, dep: Any, tenant_id: str, step: dict[str, Any]) -> bool:
        """Slice E (L1 of #1128): is the record type a report step's write locks held for recovery? An upsert's type is
        its definition's entity (or the no-entity default, as `_deploy_report` takes it); a disable's, and the enable of
        a legacy report's, is the report's own; a disable of a report that is gone writes nothing and locks nothing. Any
        answer but an exact "no" is held. A failed read raises."""
        kind = step.get("kind")
        if kind == "report.upsert" and not (unbuilt_definition_reason(step) and self._restorable_report(f, step)):
            defn = (step.get("params") or {}).get("definition")
            doctype = entity_to_doctype(str((defn if isinstance(defn, dict) else {}).get("entity") or "sales_order"))
        elif kind in ("report.upsert", "report.disable"):
            row = self._read_report(f, self._step_report_id(step) if kind == "report.upsert"
                                    else self._disabled_report_id(step))
            doctype = row.get("ref_doctype") if row else None
        else:
            return False
        return bool(doctype) and dep.is_target_in_recovery_required(tenant_id, str(doctype)) is not False

    def _switch_report(self, f: Any, dep: Any, tenant_id: str, rep_id: str, checked: dict[str, Any], disabled: int,
                       check: Callable[[dict[str, Any] | None], str | None], *, stamp: bool = True) -> None:
        """BPL-033 slice B: the plan path's raw writes to a report (`report.disable`, and the enable of a legacy report)
        go through the report engine's order and leave a deployment row, so the next compare reads our true last write:
        scoped locks on the report's type, a fresh read view, the type's hold, the check again under the locks, the
        locked re-read (`report_changed`), the lock wait, an intent, the write, then an `APPLIED` row whose
        `written_report` is the checked row switched, readers included (never a later re-read; none when `stamp` is
        False: content nobody verified is never stamped as ours). Every refusal comes before the intent. Known gap: the
        intent's commit releases the locked re-read's row lock, so a desk save landing between the intent and the write
        is not refused; its content stays, and the stamp then differs from the row, so the next plan refuses (fail
        closed). `check` is the step's own refusal, asked again under the locks.
        #1115 M1, M3: a write that raised is settled as the report engine settles its own apply: when a fresh read after
        the rollback shows our value is not there, the intent is closed `FAILED_CLEAN` (no hold) and the step is a
        side-effect-free `engine_unavailable`; anything else, or a final row that could not be written, is held with the
        whole outcome (`hold_failed_finalization`: `written_report` is what we meant to write, so a recovery can tell our
        write from a person's) and the step is `recovery_required`. The read judges the one column we write, never a
        locking read (a person's open save holds that row lock)."""
        doctype = str(checked.get("ref_doctype") or "")
        dep_id = self._next_id("dep_rep")
        held: list[str] = []
        unavailable = FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        try:
            if acquire_scoped_locks(dep, held, tenant_id, doctype, f"idemp-{dep_id}", 5) is not None:
                raise unavailable
            if begin_fresh_read_view_checked(dep):
                raise unavailable
            try:
                if dep.is_target_in_recovery_required(tenant_id, doctype):
                    raise FrappeBackendError("recovery_required", stage="execute", side_effect_free=True)
                row = self._read_report(f, rep_id)
                reason = check(row)
                moved = row is None or dep.report_changed(rep_id, row) or report_fingerprint(row) != report_fingerprint(checked)
                readers = dep._custom_role_readers(rep_id)
            except FrappeBackendError:
                raise
            except Exception as exc:
                raise unavailable from exc
            if reason:
                raise self._refuse_report(reason, rep_id)
            if moved:
                raise self._refuse_report("report_changed", rep_id)
            if not set_lock_wait_timeout_checked(dep, 5):
                raise unavailable
            written = {**report_fingerprint({**checked, "custom_role_readers": readers}), "disabled": disabled}
            baseline = {"had_existing_report": True, "previous_report_name": rep_id, "deployed_report_name": rep_id,
                        "previous_report_data": json.loads(json.dumps(checked, default=str))}
            payload_hash = compute_canonical_payload_hash(tenant_id, doctype, {"report_name": rep_id, "disabled": disabled})
            try:
                dep.persist_prepare_and_audit_intent({
                    "deployment_id": dep_id, "idempotency_key": f"idemp-{dep_id}", "payload_hash": payload_hash,
                    "site_id": tenant_id, "doctype": doctype, "fieldname": None, "deployment_type": "report",
                    "report_name": rep_id, "baseline_snapshot": baseline, "status": "PREPARED"})
            except Exception as exc:
                raise unavailable from exc
            outcome = {"deployment_id": dep_id, "status": "APPLIED", "success": True, "stage": "FINALIZE",
                       "disposition": "REPORT_DISABLED_BY_PLAN" if disabled else "REPORT_ENABLED_BY_PLAN",
                       "doctype": doctype, "report_name": rep_id, "baseline_snapshot": baseline,
                       "written_report": written if stamp else None}
            if not stamp:  # #1115 Eldon M1: what this switch wrote, for the switch-off only (`_switch_record_refusal`)
                outcome["switched_report"] = written
            on_hold = FrappeBackendError("recovery_required", stage="execute")
            try:
                dep.set_report_disabled(rep_id, disabled)  # commits
            except Exception:
                logger.exception("the report switch %s raised", dep_id)
                if not settle_apply(dep, failed=True):
                    raise on_hold from None  # a session that cannot be relied on: the intent stays as the hold
                try:
                    now = self._read_report(f, rep_id)
                    clean = now is not None and int(now.get("disabled") or 0) != disabled
                except Exception:
                    clean = False
                outcome = {**outcome, "status": "FAILED_CLEAN" if clean else "RECOVERY_REQUIRED", "success": False,
                           "stage": "APPLY", "disposition": "REPORT_SWITCH_FAILED"}
                if clean:
                    outcome["written_report"] = None  # nothing was written
                    outcome.pop("switched_report", None)
            try:
                dep.persist_final_outcome_and_audit(dep_id, {"payload_hash": payload_hash, "outcome": outcome,
                                                             "baseline_snapshot": baseline})
            except Exception:
                hold_failed_finalization(dep, dep_id, payload_hash, outcome)
                raise on_hold from None
            if outcome["status"] != "APPLIED":
                raise unavailable if outcome["status"] == "FAILED_CLEAN" else on_hold
            with contextlib.suppress(Exception):  # as the report engine's Step 8: the write and its row stand
                dep.clear_doctype_cache(doctype)
        finally:
            release_scoped_locks(dep, held)

    def _refuse_unheld_relation(self, f: Any, step: dict[str, Any]) -> None:
        """BPL-033 (#917 round 2): `relation.quarantine` of a reference the engine holds no field for (an inline reference
        on a mapped type is applied with nothing built) is refused before any write: hiding it would write property
        setters for a field that does not exist, and its undo would add a Link field the engine never held."""
        if step.get("kind") != "relation.quarantine":
            return
        subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
        segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        parents = subject.get("parents") if isinstance(subject.get("parents"), list) else []
        entity_id = str(parents[0]["id"]) if parents and isinstance(parents[0], dict) else (segs[1] if len(segs) > 1 else "entity")
        doctype = entity_to_doctype(entity_id)
        fieldname = _sanitize_custom_fieldname(str(subject.get("id") or (segs[-1] if segs else "")))
        if not self._doctype_exists(f, doctype) or f.get_meta(doctype).get_field(fieldname) is None:
            raise self._refuse("unsupported_value_type")

    @staticmethod
    def _step_field(step: dict[str, Any]) -> tuple[str, str]:
        """The engine type and field name a field or relation step names, read as `execute_step` reads them (an add names
        its field by the definition's id first)."""
        subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
        if step.get("kind") in ("field.add", "relation.add") and defn.get("id"):
            subject = {**subject, "id": defn["id"]}
        segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        parents = subject.get("parents") if isinstance(subject.get("parents"), list) else []
        entity_id = str(parents[0]["id"]) if parents and isinstance(parents[0], dict) else (segs[1] if len(segs) > 1 else "entity")
        return entity_to_doctype(entity_id), _sanitize_custom_fieldname(str(subject.get("id") or (segs[-1] if segs else "")))

    _AUDIT_TABLE = "Change Engine Audit"
    # The guarded field writer's deployment ids (`_apply_or_restore_custom_field`).
    _FIELD_DEPLOYMENT_PREFIX = FIELD_DEPLOYMENT_PREFIX
    # Read by `_adapter_placed`. The SQL only narrows; every condition is checked again in Python with exact case (the
    # prefix, the status, the site, the type and the field), so neither a `LIKE` escape nor a column collation that
    # ignores case decides whether a row counts.
    _PLACED_AUDIT_SQL = ("SELECT deployment_id, status, outcome_json, site_id, doctype, fieldname FROM `tab{table}` "
                         "WHERE site_id IN ({ids}) AND doctype = %s AND fieldname = %s")

    def _adapter_placed(self, f: Any, tenant_id: str, doctype: str, fieldname: str) -> bool:
        """BPL-033 slice 2 (D2 of #916): did this adapter place the field the engine holds NOW? Read on the engine, never
        from the step: a field of a type the adapter made (its own definition), or a custom field the guarded field
        writer created for this site: an `APPLIED` audit row of a `dep_cf_` deployment, read under the site's identity
        and the older host-name alias, whose outcome stores exactly the `creation` the Custom Field on the engine holds
        now (fix round 2: written with `APPLIED` in one statement, `_FieldDeploymentAdapter`). No clock, time zone or
        country change moves either value, so a field we made stays ours and one deleted and made again by hand (a new
        `creation`, down to the microsecond) is not. An older row with no stored value proves nothing (fails closed), and
        neither does a Custom Field with no readable creation. The entity-field journal holds no creation, so it is no
        proof of its own. A field placed by hand or shipped with the engine is none of these.
        Read-only (no table is created here); a failed read raises."""
        if self._adapter_owns_doctype(f, doctype) and f.db.sql(
            "SELECT name FROM `tabDocField` WHERE parent = %s AND fieldname = %s", (doctype, fieldname)
        ):
            return True
        if not f.db.table_exists(self._AUDIT_TABLE):
            return False
        created = field_creation(f, doctype, fieldname)
        if created is None:
            return False
        read_ids = _read_site_ids(tenant_id, f, self.site_resolver)  # and the host name rows written before CE-SEC-008 use
        rows = f.db.sql(
            self._PLACED_AUDIT_SQL.format(table=self._AUDIT_TABLE, ids=", ".join(["%s"] * len(read_ids))),
            (*read_ids, doctype, fieldname),
        )
        for deployment_id, status, outcome_json, site_id, row_doctype, row_fieldname in rows or []:
            if (isinstance(deployment_id, str) and deployment_id.startswith(self._FIELD_DEPLOYMENT_PREFIX)
                    and status == "APPLIED" and site_id in read_ids and (row_doctype, row_fieldname) == (doctype, fieldname)
                    and stored_creation(outcome_json) == created):
                return True
        return False

    _FIELD_WRITE_KINDS = frozenset({*WRITTEN_PROPERTIES, "field.quarantine", "relation.quarantine"})

    def _refuse_unplaced_field(self, f: Any, tenant_id: str, step: dict[str, Any], made: set[tuple[str, str]]) -> None:
        """BPL-033 slice 2 (Eldon's D2 on #916): no property change, prefilled default or type change on a field this
        adapter did not place (`_adapter_placed`): placed by hand or shipped with the engine (`protected_subject`).
        - `set_property` and `quarantine` (which writes `hidden` and `reqd`) need a field the engine holds (a missing one is
          `unsupported_value_type`: a setter on it would hold nothing) that the adapter placed, or one an earlier step of
          the same run adds (`made`).
        - `field.add` and `relation.add` of a field the engine already holds would restore it (writing `hidden`, `reqd`,
          `read_only`), so the held field must be one the adapter placed; a field not on the engine is created."""
        kind = step.get("kind")
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        if params.get("property") in HELD_ONLY_PROPERTIES:
            return  # `/unique` and `/indexed` write nothing: `_refuse_unheld_constraint` judges them
        if kind not in self._FIELD_WRITE_KINDS and kind not in ("field.add", "relation.add"):
            return
        doctype, fieldname = self._step_field(step)
        if (doctype, fieldname) in made:
            return
        held = self._doctype_exists(f, doctype) and f.get_meta(doctype).get_field(fieldname) is not None
        if not held:
            if kind in self._FIELD_WRITE_KINDS:
                raise self._refuse("unsupported_value_type")
            return
        if not self._adapter_placed(f, tenant_id, doctype, fieldname):
            raise self._refuse("protected_subject")

    def _refuse_unheld_constraint(self, f: Any, step: dict[str, Any]) -> None:
        """`/unique` and `/indexed` are DDL this backend deploys nowhere (Q-603): the step passes only when the engine field
        already holds exactly the requested value, and then there is nothing to write."""
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        prop_ptr = params.get("property")
        if step.get("kind") != "field.set_property" or prop_ptr not in HELD_ONLY_PROPERTIES:
            return
        doctype, fieldname = self._step_field(step)
        subject = step.get("subject") if isinstance(step.get("subject"), dict) else {}
        meta = f.get_meta(doctype) if self._doctype_exists(f, doctype) else None
        named = (fieldname, str(subject.get("id") or str(step.get("pointer") or "").rsplit("/", 1)[-1]))
        holders = [x for x in (meta.get_field(n) for n in named) if x is not None] if meta is not None else []
        wanted = bool(params.get("after"))
        if not holders or any(self._has_constraint(x, prop_ptr) != wanted for x in holders):
            raise self._refuse("unique_or_index")

    def inspect_property_plan(self, tenant_id: str, step: dict[str, Any]) -> tuple[str, str] | None:
        """BPL-033 slice 2: the plan's answer for a field or relation step (add, set_property, quarantine), read on the engine with the checks
        execute runs (`_refuse_unplaced_field`, `_refuse_unheld_constraint`), so a step the plan accepts is not refused
        at apply. Read-only. None when execute would let it through."""
        with self._site_session(tenant_id) as (f, _):
            try:
                self._refuse_unplaced_field(f, tenant_id, step, set())
                self._refuse_unheld_constraint(f, step)
            except FrappeBackendError as exc:
                return ("blocked", str(exc.details.get("reasonCode") or exc.code))
        return None

    def execute_step(self, tenant_id: str, step: dict[str, Any], legacy_report: dict[str, Any] | None = None,
                     workflow_fallback: dict[str, Any] | None = None, held_flows: Any = None,
                     own_flows: Any = None) -> None:
        """`legacy_report`: for a `report.upsert` that fixes a legacy report in place, the record's no-entity definition
        the engine row must still match at the write (slice 3, M1). `workflow_fallback`: for a `workflow.disable`, the one
        other workflow the record holds live on the same type (card 52): when the engine has the disabled one on, that one
        is written back first and goes on in the same commit in which the disabled one goes off. `held_flows`: for a
        workflow step, the ids of the workflows the record holds live on its type (M1 of the first read of #1222): a step
        on a type where the engine has any other workflow on is refused before any write (`protected_subject`), and read
        again as a locking read just before the switch (`_FieldDeploymentAdapter.apply_workflow`)."""
        kind = step["kind"]
        if not self.accepts_step_kind(kind):
            raise self._refuse("unsupported_step_kind")  # before any session: nothing ran, nothing can report applied
        # CMP-046 (ADR-0142): a step naming a reserved UAE field is `protected_subject` before the shape check, as at
        # plan (`inspect_step_plan`); read tolerantly, so a step with no pointer or subject still meets the shape check.
        segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
        if names_reserved_field(kind, step.get("subject"), step.get("params") or {}, segs):
            raise self._refuse("protected_subject")  # before any session, nothing written
        if named_subject_conflict(step) or field_subject_conflict(step):
            raise self._refuse("definition_conflict")  # fix round 1 (H1), slice 4: before any session, nothing ran
        pointer = step["pointer"]
        subject = step["subject"]
        params = step.get("params") or {}

        with self._site_session(tenant_id) as (f, _site_name):
            dep = self._deployment_adapter(f)
            try:
                if kind == "entity.add":
                    entity_id = str(subject.get("id") or (segs[1] if len(segs) > 1 else "entity"))
                    self._refuse_protected_entity(entity_id)
                    self._refuse_unbuilt(f, step, tenant_id)
                    doctype = entity_to_doctype(entity_id)
                    self._add_entity(f, dep, tenant_id, entity_id, doctype, params.get("definition") or {})

                elif kind == "entity.quarantine":
                    self._refuse_unbuilt(f, step, tenant_id)  # BPL-033 slice 2: before any write
                    entity_id = str(subject.get("id") or (segs[1] if len(segs) > 1 else "entity"))
                    if is_contract_mapped_entity(entity_id):
                        self._quarantine_entity_fields(f, dep, tenant_id, entity_to_doctype(entity_id))

                elif kind in ("field.add", "relation.add"):
                    parents = subject.get("parents") or []
                    entity_id = str(parents[0]["id"]) if parents else (segs[1] if len(segs) > 1 else "entity")
                    self._refuse_protected_entity(entity_id)
                    self._refuse_unbuilt(f, step)
                    doctype = entity_to_doctype(entity_id)
                    defn = params.get("definition") or {"id": subject.get("id") or "field", "type": "string"}
                    if kind == "relation.add":
                        defn = {**defn, "type": "link", "id": defn.get("id") or subject.get("id") or "rel"}
                    fieldname = _sanitize_custom_fieldname(str(defn.get("id") or subject.get("id") or "field"))
                    if (defn.get("unique") or defn.get("indexed")) and not self._held_fields(f, doctype, [fieldname], set(), {}):
                        raise self._refuse("unique_or_index")  # before `_ensure_doctype_exists` writes; Q-603
                    if not self._held_fields(f, doctype, [fieldname], set(), {}) and self._definition_default_illegal(
                            doctype, fieldname, defn):  # fix round 3 (Eldon A): a held field is only put back, no default
                        raise self._refuse("unsupported_value_type")  # fix round 2 (Eldon 18): the engine would refuse it
                    self._refuse_missing_link_targets(f, doctype, [defn], set())
                    made_type = not (getattr(f.db, "table_exists", None) and f.db.table_exists(doctype))
                    self._ensure_doctype_exists(f, doctype, {})
                    try:
                        self._apply_or_restore_custom_field(f, dep, tenant_id, doctype, fieldname, defn)
                    except FrappeBackendError as exc:
                        raise (self._with_effects(exc) if made_type else exc) from None

                elif kind in ("field.quarantine", "relation.quarantine"):
                    self._refuse_unbuilt(f, step)  # BPL-033: a relation that is not one reference, before any write
                    self._refuse_unheld_relation(f, step)  # and one the engine holds no field for
                    self._refuse_unplaced_field(f, tenant_id, step, set())  # and one the adapter did not place (slice 2)
                    parents = subject.get("parents") or []
                    entity_id = str(parents[0]["id"]) if parents else (segs[1] if len(segs) > 1 else "entity")
                    doctype = entity_to_doctype(entity_id)
                    fieldname = _sanitize_custom_fieldname(str(subject.get("id") or segs[-1]))
                    self._quarantine_field(dep, tenant_id, doctype, fieldname)

                elif kind in ("field.set_property", "relation.set_property"):
                    self._refuse_unbuilt(f, step)  # BPL-033: a property this backend does not write, before any write
                    self._refuse_unplaced_field(f, tenant_id, step, set())  # and a field it did not place (D2 of #916)
                    self._refuse_unheld_constraint(f, step)  # and a /unique or /indexed the engine field does not hold
                    doctype, fieldname = self._step_field(step)
                    prop_ptr = str(params.get("property") or "")
                    mapped = WRITTEN_PROPERTIES[kind].get(prop_ptr)
                    if prop_ptr in HELD_ONLY_PROPERTIES:
                        pass  # Q-603: the engine field already holds exactly the requested value; nothing to write
                    elif mapped is None:
                        if not self._holds_refused_value(f, step):  # second line behind `_refuse_unbuilt`
                            raise self._refuse("unsupported_value_type")
                        # fix round 1 (M4): the engine already holds the value the step sets; nothing to write
                    else:
                        frappe_prop, frappe_ptype = mapped
                        if params.get("after") is None:
                            self._refuse_illegal_default(f, doctype, fieldname, frappe_prop, UNSET_VALUES.get(frappe_prop))
                            self._unset_property(f, dep, tenant_id, doctype, fieldname, frappe_prop, frappe_ptype)
                        else:
                            val = params["after"]
                            if prop_ptr == "/labels":
                                val = val["en"]  # the English label, the one the engine holds (`unwritten_property`)
                            if frappe_prop == "options" and isinstance(val, list):
                                val = options_text(val)
                            if isinstance(val, bool):
                                val = int(val)  # fix round 2 (Eldon 21): the engine reads the word "True" as 0
                            self._refuse_illegal_default(f, doctype, fieldname, frappe_prop, val)
                            self._apply_property_setter(dep, tenant_id, doctype, fieldname, frappe_prop, val, frappe_ptype)

                elif kind == "workflow.upsert":
                    defn = params.get("definition") or {}
                    held = None if held_flows is None else frozenset(str(x) for x in held_flows)
                    if held is not None:
                        self._refuse_unheld_flows(f, entity_to_doctype(str(defn.get("entity") or "sales_order")), held)
                        if isinstance(dep, _FieldDeploymentAdapter):
                            dep.held_flows = held
                    own = self._own_flows_arg(own_flows)
                    if own is not None:  # second read: the engine's workflow of this name, before any write
                        self._refuse_unheld_flow_name(f, str(defn.get("id") or "workflow"), own)
                        if isinstance(dep, _FieldDeploymentAdapter):
                            dep.own_flows = own
                    self._deploy_workflow(f, dep, tenant_id, defn)

                elif kind == "workflow.disable":
                    wf_id = str(subject.get("id") or segs[-1])
                    if hasattr(f.db, "exists") and f.db.exists("Workflow", wf_id):
                        wf_dt = f.db.get_value("Workflow", wf_id, "document_type") if hasattr(f.db, "get_value") else None
                        if held_flows is not None:  # in the transaction that writes the switch-off, before any write
                            held = frozenset(str(x) for x in held_flows)
                            self._refuse_unheld_flows(f, wf_dt, held, lock=True)
                            if isinstance(dep, _FieldDeploymentAdapter):
                                dep.held_flows = held
                        if own_flows is not None:  # second read: the one switched off is ours, on its type
                            self._refuse_unheld_flow_name(f, wf_id, self._own_flows_arg(own_flows) or {}, lock=True)
                        if isinstance(workflow_fallback, dict) and wf_dt and str(wf_dt) == entity_to_doctype(str(
                                workflow_fallback.get("entity") or "sales_order")) and str(
                                f.db.get_value("Workflow", wf_id, "is_active")) in ("1", "True"):
                            own = self._own_flows_arg(own_flows)
                            if own is not None:  # second read: the one written back is ours, before any write
                                self._refuse_unheld_flow_name(f, str(workflow_fallback.get("id") or "workflow"), own)
                                if isinstance(dep, _FieldDeploymentAdapter):
                                    dep.own_flows = own
                            self._deploy_workflow(f, dep, tenant_id, workflow_fallback)  # the other on, this one off
                        f.db.set_value("Workflow", wf_id, "is_active", 0)
                        if hasattr(f.db, "commit"):
                            f.db.commit()
                        if wf_dt:
                            dep.clear_doctype_cache(str(wf_dt))

                elif kind == "report.upsert":
                    self._refuse_unbuilt(f, step)
                    defn = params.get("definition") or {}
                    restorable = self._restorable_report(f, step) if unbuilt_definition_reason(step) else None
                    if restorable:
                        # BPL-033: the engine still holds this report as it was; enable it, never deploy it on a type.
                        # Slice B: compared first and written with its deployment row (`_switch_report`).
                        reason = self._report_step_refusal(f, dep, tenant_id, step)
                        if reason:
                            raise self._refuse_report(reason, restorable)
                        row = self._read_report(f, restorable) or {}
                        verified = self._report_write_refusal(f, dep, tenant_id, restorable, row) is None or (
                            self._report_write_refusal(f, dep, tenant_id, restorable, {**row, "disabled": 0}) is None)
                        self._switch_report(f, dep, tenant_id, restorable, row, 0,
                                            lambda now: self._legacy_refusal(f, dep, tenant_id, restorable, now, defn,
                                                                             enable=True), stamp=verified)
                    else:
                        self._deploy_report(f, dep, tenant_id, defn, legacy=legacy_report)

                elif kind == "report.disable":
                    # BPL-033 slice B: a report a person changed, switched off or deleted is refused before any write
                    # (`_report_write_refusal`); our report is switched off with its deployment row (`_switch_report`).
                    rep_id = self._disabled_report_id(step)
                    reason = self._report_step_refusal(f, dep, tenant_id, step)
                    if reason:
                        raise self._refuse_report(reason, rep_id)
                    row = self._read_report(f, rep_id)
                    if row is not None:
                        # #1115 Eldon M1: a report passed only by our own unstamped switch is switched off unstamped.
                        verified = self._report_write_refusal(f, dep, tenant_id, rep_id, row) is None
                        self._switch_report(f, dep, tenant_id, rep_id, row, 1,
                                            lambda now: self._disable_refusal(f, dep, tenant_id, rep_id, now),
                                            stamp=verified)

                elif kind == "role.upsert":
                    defn = params.get("definition")
                    # The gated subject, the pointer and the definition must name one role (ADR-0051).
                    if not (
                        isinstance(defn, dict)
                        and isinstance(subject, dict)
                        and segs[:1] == ["roles"]
                        and len(segs) == 2
                        and subject.get("id") == segs[1] == defn.get("id")
                    ):
                        raise self._refuse("definition_conflict")
                    self._upsert_role(f, defn["id"], defn)

                elif kind == "role.disable":
                    self._disable_role(f, subject.get("id") or segs[-1])

                elif kind == "location.upsert":
                    defn = params.get("definition") or {}
                    # BPL-033: dispatch on the Blueprint location kind. A branch or a department has no engine record
                    # yet (engine-adapter open question 11), so it is an explicit no-op, never a Warehouse.
                    if self._location_kind(defn.get("kind")) == "warehouse":
                        wh_name = segs[1]  # slice 4: the pointer id, which the definition's id equals
                        explicit_company = defn.get("company") or params.get("company")
                        existing, company = self._find_warehouse(
                            f,
                            wh_name,
                            company_name=explicit_company if isinstance(explicit_company, str) else None,
                            require_company=True,
                        )
                        if existing:
                            f.db.set_value("Warehouse", existing, "disabled", 0)
                        else:
                            doc = {"doctype": "Warehouse", "warehouse_name": wh_name, "disabled": 0}
                            if company:
                                doc["company"] = company
                            f.get_doc(doc).insert(ignore_permissions=True)
                        if hasattr(f.db, "commit"):
                            f.db.commit()

                elif kind == "location.disable":
                    loc_id = segs[1]  # slice 4: the pointer id (`named_subject_conflict`), never another subject
                    defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
                    explicit_company = params.get("company") or defn.get("company")
                    # BPL-033 (review of PR #301): the kind is required. A disable never defaults to a Warehouse, because
                    # the Blueprint location may be a branch or department that shares the id; unresolved fails closed.
                    if self._location_kind(defn.get("kind")) == "warehouse":
                        existing, _company = self._find_warehouse(
                            f,
                            loc_id,
                            company_name=explicit_company if isinstance(explicit_company, str) else None,
                            require_company=False,
                        )
                        if existing:
                            f.db.set_value("Warehouse", existing, "disabled", 1)
                            if hasattr(f.db, "commit"):
                                f.db.commit()

                elif kind == "settings.set":
                    has_after = "after" in params and params.get("after") is not None
                    self._sync_settings(
                        f,
                        tenant_id,
                        segs[0] if segs else "",
                        str(params.get("property") or ""),
                        params.get("after") if has_after else None,
                        unset=not has_after,
                    )

                elif kind == "field.reorder":
                    self._write_field_order(f, dep, tenant_id, step)

                elif kind in ENGINE_OPTION_KINDS:
                    self._write_options(f, dep, tenant_id, kind, segs, params)

                elif kind in ENGINE_NO_WRITE_KINDS and getattr(self, "_production", True) is False:
                    pass  # dev and test only (Eldon's lock, see ENGINE_NO_WRITE_KINDS): no engine write

                else:
                    raise self._refuse("unsupported_step_kind")  # second line behind the check above
            except Exception as exc:
                if hasattr(f, "db") and hasattr(f.db, "rollback"):
                    try:
                        f.db.rollback()
                    except Exception:
                        pass
                # BPL-033 slice 4: a clean refusal after an earlier write of the same step leaves that write behind
                if isinstance(exc, FrappeBackendError) and exc.side_effect_free and getattr(dep, "wrote", False):
                    raise self._with_effects(exc) from None
                raise

    def _write_options(
        self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, kind: str, segs: list[str], params: dict[str, Any]
    ) -> None:
        """BPL-050 slice 2a: `option.add`, `option.quarantine` and `option.reorder` on the engine. The engine holds a select
        field's options as its values joined by newlines, so the step reads them, changes them by `value` (contract 9.3,
        never by position or an engine id) and writes the whole list back as one property setter. Only a select field
        this adapter added is changed, never a native one. Every refusal comes before the write. The engine has no
        quarantine: a quarantined value leaves the list (the adapter keeps the retained copy) and a restore lands last,
        and the reorder `check_ready` requires puts it back in place. The compiler derives that reorder both ways for
        every change of an option list since ADR-0196; an older artifact whose inverse restores without it is refused
        at plan (Eldon H1 on #837)."""
        doctype, fieldname, current, new = self._option_plan(f, tenant_id, kind, segs, params)
        if new != current:
            self._apply_property_setter(dep, tenant_id, doctype, fieldname, "options", "\n".join(new), "Text")
            dep.clear_doctype_cache(doctype)

    def _option_plan(self, f: Any, tenant_id: str, kind: str, segs: list[str], params: dict[str, Any],
                     projected: list[str] | None = None, at_plan: bool = False) -> tuple[str, str, list[str], list[str]]:
        """(type, field, the values the engine holds, the values the step leaves) for one option step; read-only, every
        refusal raised here. `at_plan`: the plan's read, where `projected` (when given) is the list the earlier steps of
        the plan leave, judged instead of the engine's, and the default is left to `default_refusals`. BPL-050 L1: an add of a value the engine already holds, or a
        quarantine of one it does not hold, changes nothing on the engine: someone changed the list, so it is refused
        (`definition_conflict`), never reported as done. A reorder that leaves the list as it is stays allowed."""
        if len(segs) != (5 if kind == "option.reorder" else 6) or segs[0::2][:3] != ["entities", "fields", "options"]:
            raise self._refuse("definition_conflict")
        self._refuse_protected_entity(segs[1])  # second line behind plan's `_judge`, as on the field.add path (L2, #837)
        doctype = entity_to_doctype(segs[1])
        fieldname = _sanitize_custom_fieldname(segs[3])
        if not self._doctype_exists(f, doctype):
            raise self._refuse("subject_missing")  # the engine's meta read raises on a missing type, outside our refusals
        meta = f.get_meta(doctype)
        field = meta.get_field(fieldname)
        if field is None:
            raise self._refuse("protected_subject" if meta.get_field(segs[3]) is not None else "subject_missing")
        # slice 4 (Eldon's list on #938): only a select field the adapter placed (`_adapter_placed`, read on the engine), never
        # one made by hand. Its default choice is never removed: `_refuse_illegal_default` below judges the new list.
        if getattr(field, "fieldtype", None) != "Select" or not self._adapter_placed(f, tenant_id, doctype, fieldname):
            raise self._refuse("protected_subject")
        raw = getattr(field, "options", None)
        current = list(projected) if projected is not None else (str(raw).split("\n") if raw else [])
        if projected is None:
            # BPL-050: an order or a list a person set by hand is never written over: the engine's options must be the
            # ones this adapter wrote last, and the field's own row one it knows (`_options_touched`; no write of ours
            # with a place yet: not judged, as on an older site)
            if self._options_touched(f, tenant_id, doctype, fieldname,
                                     (str(raw) if raw else "", read_option_rows(f, doctype, fieldname)[1]))[0]:
                raise self._refuse("definition_conflict")
        if len(set(current)) != len(current) or not all(_OPTION_VALUE_RE.fullmatch(v) for v in current):
            raise self._refuse("definition_conflict")  # not a list this adapter wrote: never rewrite it
        if kind == "option.reorder":
            order = params.get("order")
            if not (isinstance(order, list) and all(isinstance(v, str) for v in order) and sorted(order) == sorted(current)):
                raise self._refuse("definition_conflict")  # exactly the engine's values, each once (9.4 item 6)
            new = list(order)
        else:
            value = segs[5]
            defn = params.get("definition")
            if not _OPTION_VALUE_RE.fullmatch(value) or (
                kind == "option.add" and not (isinstance(defn, dict) and defn.get("value") == value)
            ):
                raise self._refuse("definition_conflict")
            if (value in current) == (kind == "option.add"):
                raise self._refuse("definition_conflict")  # L1: the engine list is not what the record holds
            new = [*current, value] if kind == "option.add" else [v for v in current if v != value]  # labels not stored
        if new != current and not at_plan:  # at plan `default_refusals` judges the default as earlier steps leave it
            self._refuse_illegal_default(f, doctype, fieldname, "options", "\n".join(new))  # fix round 2 (Eldon 18)
        return doctype, fieldname, current, new

    def option_refusals(self, tenant_id: str, steps: list[Any], inverse_steps: list[Any] | None = None) -> dict[int, str]:
        """BPL-050 L1 and L3: the plan's read of `_option_plan`, so a plan never approves an option step that apply refuses.
        The indices of the refused option steps, each with its plan reason (`subject_missing`, `protected_subject`, else
        `definition_conflict`), judged in step order on the list the earlier steps leave. Also refused: an `option.add`
        with no later reorder of its list (`option_lists_without_reorder`, which `check_ready` refuses before the first
        step). Then the stored inverse, on the lists the whole forward leaves, so a rollback or a compensation that could
        not run is refused before any write; its refusal marks the forward option step of that list, else step 0. An
        option step on a field an earlier step adds is not judged here (execute judges it). Read-only."""
        refused: dict[int, str] = {}
        lacking = option_lists_without_reorder(steps) or set()
        with self._site_session(tenant_id) as (f, _):
            made: set[tuple[str, str]] = set()
            lists: dict[tuple[str, str], list[str] | None] = {}  # None: refused before, no longer projected
            first: dict[str, int] = {}  # list pointer -> the first forward option step on it
            for side, todo in ((0, steps), (1, inverse_steps or [])):
                for i, step in enumerate(todo):
                    if not isinstance(step, dict):
                        continue
                    kind = step.get("kind")
                    if kind in ("field.add", "relation.add"):
                        made.add(self._step_field(step))
                    if kind not in ENGINE_OPTION_KINDS:
                        continue
                    pointer = str(step.get("pointer") or "")
                    listed = pointer if kind == "option.reorder" else pointer.rsplit("/", 1)[0]
                    if not side:
                        first.setdefault(listed, i)
                    segs = [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]
                    key = (entity_to_doctype(segs[1]), _sanitize_custom_fieldname(segs[3])) if len(segs) >= 4 else None
                    if key in made:
                        continue
                    where = i if not side else first.get(listed, 0)
                    if key is not None and key in lists and lists[key] is None:
                        continue  # this list is refused already
                    try:
                        if not side and kind == "option.add" and listed in lacking:
                            raise self._refuse("definition_conflict")
                        _, _, _, new = self._option_plan(f, tenant_id, kind, segs, step.get("params") or {},
                                                         lists.get(key) if key is not None else None, at_plan=True)
                        lists[key] = new
                    except FrappeBackendError as exc:
                        code = exc.details.get("reasonCode")
                        refused.setdefault(where, code if code in ("subject_missing", "protected_subject") and not side
                                           else "definition_conflict")
                        if key is not None:
                            lists[key] = None
        return refused

    # ------------------------------------------------------------------ field order (BPL-033 slice 5 B)
    def _field_order_stamps(self, f: Any, tenant_id: str, doctype: str) -> list[tuple[Any, str]]:
        """(place, value) of each field order this adapter wrote on the type for this site: its `APPLIED` field order
        deployments, the value they stored (read back before they were stamped) and its place among them (#985 H1,
        `FIELD_ORDER_SEQ_KEY`; None when the outcome has none). Exact checks in Python, as `_adapter_placed`. A failed read
        raises."""
        if not f.db.table_exists(self._AUDIT_TABLE):
            return []
        read_ids = _read_site_ids(tenant_id, f, self.site_resolver)
        rows = f.db.sql(self._PLACED_AUDIT_SQL.format(table=self._AUDIT_TABLE, ids=", ".join(["%s"] * len(read_ids))),
                        (*read_ids, doctype, ""))
        out: list[tuple[Any, str]] = []
        for deployment_id, status, outcome_json, site_id, row_doctype, row_fieldname in rows or []:
            if (isinstance(deployment_id, str) and deployment_id.startswith(FIELD_ORDER_DEPLOYMENT_PREFIX)
                    and status == "APPLIED" and site_id in read_ids and row_doctype == doctype and not row_fieldname):
                outcome = json.loads(outcome_json) if isinstance(outcome_json, str) else {}
                if isinstance(outcome, dict) and isinstance(outcome.get("value"), str):
                    out.append((outcome.get(FIELD_ORDER_SEQ_KEY), outcome["value"]))
        return out

    def _field_order_last(self, f: Any, tenant_id: str, doctype: str) -> tuple[str | None, int]:
        """#985 H1: (the field order this adapter wrote LAST on the type for this site, None when it never wrote one; the
        place of the next write). Only the last one is our witness: a setter equal to an older order of ours was set again
        by someone else. Refuses `definition_conflict` when the last one cannot be told: a stamp with no place, or two
        stamps at the top place with different values. Read-only; a failed read raises."""
        stamps = self._field_order_stamps(f, tenant_id, doctype)
        if not stamps:
            return None, 1
        if not all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p, _ in stamps):
            raise self._refuse("definition_conflict")
        top = max(p for p, _ in stamps)
        values = {v for p, v in stamps if p == top}
        if len(values) != 1:
            raise self._refuse("definition_conflict")
        return values.pop(), top + 1

    def _field_order_plan(self, f: Any, tenant_id: str, step: dict[str, Any], made: Any,
                          projected: tuple[list[str], bool] | None = None
                          ) -> tuple[str, list[str] | None, str | None, list[str]]:
        """(type, the whole field order to write or None when the engine already holds it, the setter value read now, the
        engine names of `order`). With `projected` (#985 item 27, the plan only): the step is judged on that field order
        (the one earlier steps of the plan would leave), and when its flag says one of our orders is saved by then, the
        setter is that stamp of ours, so the setter and stamp reads are not compared.
        Read-only. Raises a refusal before any write:
        - `definition_conflict` when a person changed the order: a field order setter that is not the order we wrote last
          (`_field_order_last`: a person's save, or an older order of ours set again); our stamp with no setter left (the
          layout was reset); with neither, one of
          our fields with an `insert_after` of its own, or, on a type we made and when the step writes, its fields in
          another order than `previousOrder`. Also when a hand-made Blueprint field we did not place stands elsewhere
          than `order` asks (we never move it), and when the type holds two field order rows or one that is not type
          level (#985 L1). The engine's own fields are never judged: they keep the engine's order among themselves, and
          ours are placed after their Blueprint predecessor (`with_engine_order`, #985 item 4);
        - `subject_missing` for a Blueprint field the engine does not hold and no earlier step (`made`) adds.
        Fields an earlier step of the same run adds are only placed, never judged. #985 H2: a setter equal to our last
        stamp is not compared with `previousOrder`. A person's move changes the setter (refused above); with it unchanged
        the layout is the one we wrote, so that comparison only weighed our own writes against the compiler's list (an
        undo restores a field without a reorder) and refused later adds with no person involved."""
        if field_order_conflict(step):
            raise self._refuse("definition_conflict")
        entity_id = str(step["pointer"]).split("/")[2]
        self._refuse_protected_entity(entity_id)
        doctype = entity_to_doctype(entity_id)
        if not self._doctype_exists(f, doctype):
            raise self._refuse("subject_missing")
        meta = f.get_meta(doctype)
        engine_order = [str(df.fieldname) for df in meta.fields]
        order, saved = (engine_order, False) if projected is None else projected

        def name_of(key: str) -> str:
            custom = _sanitize_custom_fieldname(key)
            if meta.get_field(custom) is not None or (doctype, custom) in made:
                return custom
            if meta.get_field(key) is not None:
                return key
            raise self._refuse("subject_missing")

        wanted = [name_of(k) for k in step["params"]["order"]]
        before_all = [name_of(k) for k in step["params"]["previousOrder"]]
        on_engine = set(engine_order)
        movable = {n for n in wanted if n not in on_engine or self._adapter_placed(f, tenant_id, doctype, n)}
        # #985 item 4: the engine's own fields keep the engine's order (a hand-made field we did not place is not one of
        # them: out of order it is still refused below)
        custom = {str(r.get("fieldname")) for r in f.get_all("Custom Field", filters={"dt": doctype}, fields=["fieldname"]) or []}
        native = {n for n in wanted if n in on_engine and n not in movable and n not in custom}
        wanted = with_engine_order(order, wanted, native)
        try:
            held = read_field_order(f, doctype)
        except FieldOrderRowConflict:
            raise self._refuse("definition_conflict") from None
        last, _ = self._field_order_last(f, tenant_id, doctype)
        if saved:
            pass  # an earlier step of the plan saves an order of ours first: the setter is then that stamp
        elif held is not None:
            if held != last:  # a person's save, or an older order of ours set again
                raise self._refuse("definition_conflict")
        elif last is not None:
            raise self._refuse("definition_conflict")
        elif any(getattr(df, "insert_after", None) for df in meta.fields if str(df.fieldname) in movable):
            # #985 item 5: read from the engine's field list, which holds an `insert_after` setter too
            raise self._refuse("definition_conflict")
        # hand-made custom fields inserted after another field (the engine's `insert_after`, its setter included): never
        # torn off it
        attached = {str(df.fieldname): str(df.insert_after) for df in meta.fields
                    if str(df.fieldname) in custom and getattr(df, "insert_after", None)
                    and not self._adapter_placed(f, tenant_id, doctype, str(df.fieldname))}
        placed_on = set(order)
        new = placed_field_order(order, [n for n in wanted if n in placed_on], movable & placed_on, attached)
        if new is None:
            raise self._refuse("definition_conflict")
        writes = not movable <= placed_on or new != order
        if held is None and not saved and writes and self._adapter_owns_doctype(f, doctype):
            # the type's own fields, made in Blueprint order (a field added later is a custom field, placed by this step).
            # No stamp proves who moved one, so every field counts here
            present = [n for n in before_all if n in on_engine and not f.db.exists("Custom Field", {"dt": doctype, "fieldname": n})]
            if [n for n in order if n in set(present)] != present:
                raise self._refuse("definition_conflict")
        if not movable <= placed_on:
            return doctype, None, held, wanted  # at plan, before an earlier step adds a field; execute places it
        return doctype, (None if new == order else new), held, wanted

    def _write_field_order(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, step: dict[str, Any]) -> None:
        """`field.reorder` on the engine: the type's whole field order as one type-level setter, through the guarded
        writer (`execute_field_order_deployment`). The drift check runs here, again under the writer's locks against
        the same read (where the stamp's place is taken), and once more as a locking read in the write's transaction.
        Read back on the engine after."""
        doctype, new, held, wanted = self._field_order_plan(f, tenant_id, step, set())
        if new is None:
            return
        dep_id = self._next_id("dep_fo")

        def check(baseline: Any) -> None:
            if (None if baseline is None else str(baseline)) != held:
                raise self._refuse("definition_conflict")
            last, place = self._field_order_last(f, tenant_id, doctype)  # under the writer's locks
            if last != held:
                raise self._refuse("definition_conflict")
            dep.field_order_seq = place  # type: ignore[attr-defined]

        dep.field_order_check, dep.field_order_base = check, held  # type: ignore[attr-defined]
        dep.field_order_seq = None  # type: ignore[attr-defined]
        outcome = execute_field_order_deployment(db=dep, deployment_id=dep_id, site_id=tenant_id, doctype=doctype,
                                                 order=new, user_roles=self._actor_roles, idempotency_key=f"idemp-{dep_id}")
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        if status != "APPLIED":
            if status == "FAILED_CLEAN":
                # #985 L2: a person's save after the check stopped the write (nothing written): their order stays
                try:
                    moved = read_field_order(f, doctype) != held
                except FieldOrderRowConflict:
                    moved = True
                if moved:
                    raise self._refuse("definition_conflict")
            raise self._clean_refusal(outcome, "PROPERTY_SETTER_APPLY_FAILED")
        dep.wrote = True  # type: ignore[attr-defined]
        f.clear_cache(doctype=doctype)
        names = set(wanted)
        engine_now = [str(df.fieldname) for df in f.get_meta(doctype).fields]
        if [n for n in engine_now if n in names] != wanted:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=False)

    def field_order_refusals(self, tenant_id: str, steps: list[Any], inverse_steps: list[Any] | None = None) -> dict[int, str]:
        """The plan's read of `_field_order_plan`: the indices of the `field.reorder` steps it refuses, each with the plan
        reason code of its refusal (#985 item 15: `subject_missing` for a field the engine does not hold, `protected_subject`,
        else `definition_conflict`; field ids stay in no answer), judged with the
        fields earlier steps of the list add, on the field order the earlier reorders leave. #985 item 27: then each
        reorder of the stored inverse (`inverse_steps`), judged the same way on the order the whole forward leaves, so a
        change whose undo (a rollback, or a compensation after a later step fails) could not place the fields is refused
        before any write; it marks the forward reorder of that list, or step 0 when the forward has none (#1055 M1: the
        undo of a refused forward reorder is not judged, so a step never gets a second reason). A field an earlier step
        adds is projected at the top of the type, where the engine sorts a custom field with no `insert_after`. Read-only."""
        refused: dict[int, str] = {}
        with self._site_session(tenant_id) as (f, _):
            made: dict[tuple[str, str], None] = {}  # in step order
            state: dict[str, tuple[list[str], bool]] = {}  # type -> the field order projected, one of ours saved by then
            where: dict[str, int] = {}
            for side, todo in ((0, steps), (1, inverse_steps or [])):
                for i, step in enumerate(todo):
                    if not isinstance(step, dict):
                        continue
                    if step.get("kind") in ("field.add", "relation.add"):
                        made[self._step_field(step)] = None
                    if step.get("kind") != "field.reorder":
                        continue
                    pointer = str(step.get("pointer"))
                    if not side:
                        where.setdefault(pointer, i)  # #1055 M1: a refused forward reorder is still the step its undo marks
                    elif where.get(pointer) in refused:
                        continue  # the forward reorder is refused already, with its own reason: its undo never runs
                    try:
                        self._field_order_project(f, tenant_id, step, made, state)
                    except FrappeBackendError as exc:
                        code = exc.details.get("reasonCode")
                        code = code if code in ("subject_missing", "protected_subject") and not side else "definition_conflict"
                        refused.setdefault(i if not side else where.get(pointer, 0), code)
                        if side:
                            break  # the undo cannot run past it
        return refused

    def _field_order_project(self, f: Any, tenant_id: str, step: dict[str, Any], made: dict[tuple[str, str], None],
                             state: dict[str, tuple[list[str], bool]]) -> None:
        """#985 item 27: judge `step` on the field order `state` projects for its type (the engine's own order, with the
        fields `made` adds that the engine does not hold yet at the top, newest first), and project the order it leaves.
        Raises the plan's refusal."""
        doctype = entity_to_doctype(str(step.get("pointer") or "").split("/")[2]) if not field_order_conflict(step) else None
        if doctype is None or not self._doctype_exists(f, doctype):
            self._field_order_plan(f, tenant_id, step, made)  # raises its own refusal
            return
        order, saved = state.get(doctype) or ([str(df.fieldname) for df in f.get_meta(doctype).fields], False)
        for dt, n in made:
            if dt == doctype and n not in order:
                order = [n, *order]
        _, new, _, _ = self._field_order_plan(f, tenant_id, step, made, (order, saved))
        state[doctype] = (order, saved) if new is None else (new, True)

    @staticmethod
    def _check_option_reorders(steps: list[dict[str, Any]]) -> None:
        """BPL-050 slice 2a: the engine cannot put a restored option back at its former index (the retained copy and its
        index live in the adapter), so every `option.add` must be followed in the same artifact by an `option.reorder`
        of its list. The compiler emits that reorder for a forward add since artifact schema 0.2.0 (contract 9.3,
        derived reorder), and for the restore in the inverse of a single removal since ADR-0196; an older artifact
        without it is refused at plan (Eldon H1 on #837), and this check stays the second line. Else refused before the
        first step."""
        if option_lists_without_reorder(steps) != set():
            raise FrappeRuntimeBackend._refuse("definition_conflict")

    @staticmethod
    def _location_kind(kind: Any) -> str:
        """The Blueprint location kind (branch, warehouse, department). Anything else, including none, is refused before
        any write."""
        if not isinstance(kind, str) or kind not in LOCATION_KINDS:  # a list or dict kind is unhashable: test the type first
            raise FrappeBackendError(
                "invalid_request", {"fields": ["/params/definition/kind"]}, stage="execute", side_effect_free=True
            )
        return str(kind)

    def _definition_default_illegal(self, doctype: str, fieldname: str, defn: dict[str, Any]) -> bool:
        """A field definition whose default the engine would refuse; a type this backend has no engine type for is left
        to its own refusal (`unbuilt_definition_reason`)."""
        if not _engine_field_type_known(defn):
            return False
        fdef = self._to_frappe_field_def(doctype, fieldname, defn)
        return illegal_default(fdef.get("fieldtype"), fdef.get("options"), fdef.get("default"))

    def _refuse_illegal_default(self, f: Any, doctype: str, fieldname: str, prop: str, value: Any) -> None:
        """Fix round 2 (Eldon 18, 25): before a `default` or `options` write, the field as the engine holds it now with
        that one value changed; refused before any write when the engine would refuse it (`illegal_default`)."""
        if prop not in ("default", "options") or not self._doctype_exists(f, doctype):
            return
        held = f.get_meta(doctype).get_field(fieldname)
        if held is None:
            return
        state = {k: getattr(held, k, None) for k in ("fieldtype", "options", "default")}
        state[prop] = value
        if illegal_default(state["fieldtype"], state["options"], state["default"]):
            raise self._refuse("unsupported_value_type")

    def _default_refusals(self, f: Any, steps: list[Any], inverse: list[Any] | None = None) -> set[int]:
        """Fix round 2 (Eldon 18, 25 on #938): the steps (by index) that would leave a field with a default the engine
        refuses (`illegal_default`), judged on the field as the earlier steps of the same list leave it: it starts as the
        engine holds it now (or as a `field.add` or `entity.add` of the list defines it), and every `/default` and
        `/options` set or unset (an unset leaves "") and every `option.add`, `option.quarantine` and `option.reorder`
        changes it in order. A `set_property` is also judged on its `before` (where its undo puts the field back), so
        compensation never meets a default that is no longer a choice. With `inverse`, its steps continue from where the
        list leaves the fields; a refusal there marks every step of the list that changes a default or choices (the
        rollback would lock). Read-only."""
        states: dict[tuple[str, str], dict[str, Any] | None] = {}

        def state_of(key: tuple[str, str]) -> dict[str, Any] | None:
            if key not in states:
                held = f.get_meta(key[0]).get_field(key[1]) if self._doctype_exists(f, key[0]) else None
                states[key] = None if held is None else {k: getattr(held, k, None) for k in ("fieldtype", "options", "default")}
            return states[key]

        def bad(st: dict[str, Any] | None) -> bool:
            return st is not None and illegal_default(st["fieldtype"], st["options"], st["default"])

        def engine_bad(st: dict[str, Any] | None) -> bool:
            return st is not None and engine_refuses_default(st["fieldtype"], st["options"], st["default"])

        refused: set[int] = set()
        touching: set[int] = set()
        forward = list(steps)
        for i, step in enumerate([*forward, *(inverse or [])]):
            if not isinstance(step, dict):
                continue
            kind = step.get("kind")
            params = step.get("params") if isinstance(step.get("params"), dict) else {}
            defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
            judged: list[dict[str, Any] | None] = []
            restored: list[dict[str, Any] | None] = []  # slice 3 (N2): a restore writes no default, the engine checks it
            if kind == "field.add":
                key = self._step_field(step)
                if state_of(key) is not None:
                    restored.append(states[key])
                elif _engine_field_type_known(defn or {"type": "string"}):
                    fdef = self._to_frappe_field_def(key[0], key[1], defn or {"type": "string"})
                    states[key] = {k: fdef.get(k) for k in ("fieldtype", "options", "default")}
                    judged.append(states[key])  # fix round 3 (Eldon A): only a field the step really makes
            elif kind == "entity.add":
                doctype = entity_to_doctype(_step_entity_id(step))
                for fld in [x for x in defn.get("fields") or [] if isinstance(x, dict)]:
                    key = (doctype, _sanitize_custom_fieldname(str(fld.get("id") or "field")))
                    # fix round 3 (Eldon A): only a field the step really makes is judged by our rule; a field held under
                    # the `custom_` name or natively under the bare id (`_add_entity`'s holders) is only put back, and is
                    # judged by the engine's rule (slice 3, N2)
                    held = state_of(key)
                    if held is None:
                        held = state_of((doctype, str(fld.get("id"))))
                    if held is not None:
                        restored.append(held)
                    elif _engine_field_type_known(fld):
                        fdef = self._to_frappe_field_def(doctype, key[1], fld)
                        states[key] = {k: fdef.get(k) for k in ("fieldtype", "options", "default")}
                        judged.append(states[key])
            elif kind == "field.set_property" and params.get("property") in ("/default", "/options"):
                key = self._step_field(step)
                st = state_of(key)
                if st is not None:
                    prop = "default" if params["property"] == "/default" else "options"
                    convert = options_text if prop == "options" else (lambda v: "" if v is None else v)
                    judged.append({**st, prop: convert(params.get("before"))})
                    states[key] = {**st, prop: convert(params.get("after"))}
                    judged.append(states[key])
            elif kind in ENGINE_OPTION_KINDS:
                segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
                if len(segs) >= 4:
                    key = (entity_to_doctype(segs[1]), _sanitize_custom_fieldname(segs[3]))
                    st = state_of(key)
                    if st is not None:
                        current = str(st["options"]).split("\n") if st["options"] else []
                        if kind == "option.reorder":
                            order = params.get("order")
                            new = [str(v) for v in order] if isinstance(order, list) else current
                        elif kind == "option.add":
                            new = current if segs[-1] in current else [*current, segs[-1]]
                        else:
                            new = [v for v in current if v != segs[-1]]
                        states[key] = {**st, "options": "\n".join(new)}
                        judged.append(states[key])
            if not judged and not restored:
                continue
            if i < len(forward) and judged:
                touching.add(i)
            if any(bad(st) for st in judged) or any(engine_bad(st) for st in restored):
                refused.add(i if i < len(forward) else -1)
        if -1 in refused:
            refused = (refused - {-1}) | touching
        return refused

    def default_refusals(self, tenant_id: str, steps: list[Any], inverse: list[Any] | None = None) -> set[int]:
        """The plan's read of `_default_refusals`, on the engine. Read-only. Also (BPL-033, Q-968 point 1) every
        `entity.quarantine` the plan left to the engine (`unbuilt_reason`) whose references the engine does not hold as
        this adapter placed them (`_held_references_only`): its undo would be refused, so a later failing step would lock
        the site. And one whose reference an earlier `relation.quarantine` of the list hides: execute reads the step's
        definition on the engine as that step leaves it and refuses it (`_refuse_unbuilt`), so the plan refuses it too
        rather than promise what apply refuses."""
        with self._site_session(tenant_id) as (f, _):
            refused = self._default_refusals(f, steps, inverse)
            hidden: set[tuple[str, str]] = set()
            for i, step in enumerate(steps):
                if not isinstance(step, dict):
                    continue
                if step.get("kind") == "relation.quarantine":
                    hidden.add(self._step_field(step))
                if step.get("kind") != "entity.quarantine" or not unbuilt_definition_reason(step):
                    continue
                doctype = entity_to_doctype(_step_entity_id(step))
                if not self._held_references_only(f, tenant_id, step) or any(
                        (doctype, _sanitize_custom_fieldname(rel["id"])) in hidden for rel in _split_references(step)[0]):
                    refused.add(i)
            return refused

    def check_ready(self, tenant_id: str, steps: list[dict[str, Any]]) -> None:
        """Read-only readiness check before the first step of an apply or rollback (BPL-033, contract 5.6.1).

        Refuses with a side-effect-free error when the engine site cannot take the artifact: its database does not
        answer, a location upsert or disable step has no kind the adapter knows, or a warehouse step has no resolvable company. The
        engine turns the refusal into ``failed_clean`` (nothing ran) instead of compensating committed steps."""
        self._check_step_shapes(steps)
        self._check_option_reorders(steps)
        with self._site_session(tenant_id) as (f, _site_name):
            try:
                f.db.sql("SELECT 1")
            except Exception as exc:
                raise FrappeBackendError("engine_unavailable", stage="prepare", side_effect_free=True) from exc
            if self._default_refusals(f, steps):  # fix round 2 (Eldon 18, 25): a default the engine would refuse
                raise self._refuse("unsupported_value_type")
            made: set[tuple[str, str]] = set()  # fields an earlier step of this run adds (BPL-033 slice 2)
            reports: set[str] = set()  # reports an earlier step of this run writes (slice B)
            for step in steps:
                if named_subject_conflict(step):
                    raise self._refuse("definition_conflict")  # fix round 1 (H1): one report, workflow or role
                if step.get("kind") in ("field.add", "relation.add"):
                    made.add(self._step_field(step))
                if step.get("kind") == "field.reorder":
                    self._field_order_plan(f, tenant_id, step, made)  # slice 5 B: a person's order, before step 1
                    continue
                if step.get("kind") not in ("entity.add", "field.add", "relation.add"):  # those: `_check_entity_refusals`
                    self._refuse_unbuilt(f, step, tenant_id)  # BPL-033: every other kind, read on the engine first
                    self._refuse_unheld_relation(f, step)
                    self._refuse_unplaced_field(f, tenant_id, step, made)  # slice 2: set_property on a field not ours
                    if self._step_field(step) not in made:
                        self._refuse_unheld_constraint(f, step)
                if step.get("kind") in ("report.upsert", "report.disable"):
                    rep_id = (self._step_report_id(step) if step["kind"] == "report.upsert"
                              else self._disabled_report_id(step))
                    # slice B: a person's change of our report since the plan, before step 1; the first step of the run
                    # on it only (a later one meets what an earlier step wrote). The other reasons stay with the plan and
                    # the step, as before this slice: a legacy fix in place, which may have no stamp, is judged at its
                    # step by `_legacy_refusal` (ours, as the old code wrote it, no Custom Role reader, the stamp if any).
                    reason = None if rep_id in reports else self._report_step_refusal(f, self._deployment_adapter(f), tenant_id,
                                                                                         step)
                    reports.add(rep_id)
                    if reason in ("report_changed", "report_unfinished"):
                        raise self._refuse_report(reason, rep_id)
                    # slice E (L1 of #1128): a hold on the type the step's write locks, before step 1, nothing written
                    try:
                        held = not reason and self._report_type_held(f, self._deployment_adapter(f), tenant_id, step)
                    except FrappeBackendError:
                        raise
                    except Exception as exc:
                        raise FrappeBackendError("engine_unavailable", stage="prepare", side_effect_free=True) from exc
                    if held:
                        raise FrappeBackendError("recovery_required", stage="prepare", side_effect_free=True)
                entity_id = _step_entity_id(step)
                if (step.get("kind") == "entity.quarantine" and is_contract_mapped_entity(entity_id)
                        and self._doctype_exists(f, entity_to_doctype(entity_id))):
                    self._entity_fields_to_hide(f, tenant_id, entity_to_doctype(entity_id))  # slice 4: before step 1
                if step.get("kind") not in ("location.upsert", "location.disable"):
                    continue
                params = step.get("params") or {}
                defn = params.get("definition") if isinstance(params.get("definition"), dict) else {}
                if self._location_kind(defn.get("kind")) != "warehouse" or step["kind"] == "location.disable":
                    continue
                explicit_company = defn.get("company") or params.get("company")
                self._find_warehouse(
                    f,
                    str(step.get("pointer") or "").split("/")[-1],  # slice 4: the pointer id, as on execute
                    company_name=explicit_company if isinstance(explicit_company, str) else None,
                    require_company=True,
                )
            self._check_entity_refusals(f, steps, tenant_id)

    @staticmethod
    def _check_step_shapes(steps: list[dict[str, Any]]) -> None:
        """A step whose shape the checks below cannot read is a side-effect-free invalid_request (the code `_location_kind`
        uses), never a generic engine_unavailable (BPL-041 review round 1)."""
        for i, step in enumerate(steps):
            bad = None if isinstance(step, dict) else f"/steps/{i}"
            if bad is None and step.get("kind") in ("entity.add", "field.add", "relation.add"):
                params, subject = step.get("params"), step.get("subject")
                defn = params.get("definition") if isinstance(params, dict) else None
                parents = subject.get("parents") if isinstance(subject, dict) else None
                fields = defn.get("fields") if isinstance(defn, dict) else None
                for ok, where in (
                    (params is None or isinstance(params, dict), "params"),
                    (subject is None or isinstance(subject, dict), "subject"),
                    (defn is None or isinstance(defn, dict), "params/definition"),
                    (fields is None or (isinstance(fields, list) and all(isinstance(x, dict) for x in fields)), "params/definition/fields"),
                    (parents is None or (isinstance(parents, list) and all(isinstance(x, dict) and "id" in x for x in parents)), "subject/parents"),
                ):
                    if not ok:
                        bad = f"/steps/{i}/{where}"
                        break
            if bad:
                raise FrappeBackendError("invalid_request", {"fields": [bad]}, stage="prepare", side_effect_free=True)

    def _check_entity_refusals(self, f: Any, steps: list[dict[str, Any]], tenant_id: str | None = None) -> None:
        """BPL-041: the BPL-031 refusals of entity.add, field.add and relation.add, found before the first step runs.

        Same checks, error type and reason codes as the execute path (``protected_subject``, ``subject_missing``,
        ``unique_or_index``), read-only, in step order. Each step is judged against the engine as it is now plus an
        in-memory projection of what the steps before it will create, as execute would see it: ``made`` maps (type, field)
        to the field an earlier step adds (types an earlier step creates appear in ``made_types``). The execute-time
        checks stay as a second line."""
        made_types: set[str] = set()
        made: dict[tuple[str, str], Any] = {}
        for step in steps:
            kind = step.get("kind")
            if kind not in ("entity.add", "field.add", "relation.add"):
                continue
            subject = step.get("subject") or {}
            params = step.get("params") or {}
            segs = [s.replace("~1", "/").replace("~0", "~") for s in str(step.get("pointer") or "").split("/")[1:]]
            if kind == "entity.add":
                entity_id = str(subject.get("id") or (segs[1] if len(segs) > 1 else "entity"))
                self._refuse_protected_entity(entity_id)
                self._refuse_unbuilt(f, step, tenant_id)
                self._check_entity_add(f, entity_id, entity_to_doctype(entity_id), params.get("definition") or {}, made_types, made)
                continue
            parents = subject.get("parents") or []
            entity_id = str(parents[0]["id"]) if parents else (segs[1] if len(segs) > 1 else "entity")
            self._refuse_protected_entity(entity_id)
            self._refuse_unbuilt(f, step)
            doctype = entity_to_doctype(entity_id)
            defn = params.get("definition") or {"id": subject.get("id") or "field", "type": "string"}
            fieldname = _sanitize_custom_fieldname(str(defn.get("id") or subject.get("id") or ("rel" if kind == "relation.add" else "field")))
            held = self._held_fields(f, doctype, [fieldname], made_types, made)
            if held:
                if (doctype, fieldname) not in made and doctype not in made_types:
                    self._refuse_unplaced_field(f, str(tenant_id), step, set())  # slice 2: a restore of a field not ours
                if any(self._lacks_constraint(x, defn.get("unique"), defn.get("indexed")) for x in held):
                    raise self._refuse("unique_or_index")
            else:  # execute creates the type if it is missing (`_ensure_doctype_exists`), then the field, never with a constraint
                if defn.get("unique") or defn.get("indexed"):  # no field holds it, so it would be added without it (Q-603)
                    raise self._refuse("unique_or_index")
                self._project_new_type(f, doctype, made_types, made, [])
                made[(doctype, fieldname)] = _NO_CONSTRAINT
            link = {**defn, "type": "link"} if kind == "relation.add" else defn  # as execute reads a relation
            self._refuse_missing_link_targets(f, doctype, [link], made_types)

    def _held_fields(self, f: Any, doctype: str, names: list[str], made_types: set[str], made: dict[tuple[str, str], Any]) -> list[Any]:
        """The fields of these names the type holds: on the engine now, or added by an earlier step of the plan."""
        held = []
        if doctype not in made_types and self._doctype_exists(f, doctype):
            # get_meta may fill the engine's own metadata cache on a miss; that is not a business-data write, and the
            # execute path reads the same way, so readiness stays as read-only as execute's own checks.
            meta = f.get_meta(doctype)
            held += [x for x in (meta.get_field(n) for n in names) if x is not None]
        return held + [made[(doctype, n)] for n in names if (doctype, n) in made]

    def _project_new_type(self, f: Any, doctype: str, made_types: set[str], made: dict[tuple[str, str], Any],
                          fields: list[dict[str, Any]]) -> None:
        """Record the type `_ensure_doctype_exists` would create. It never carries a unique or index constraint (BPL-043)."""
        if doctype in made_types or self._doctype_exists(f, doctype):
            return
        known = [fld for fld in fields if fld.get("type", "string") in BLUEPRINT_TO_FRAPPE_FIELDTYPE]
        self._refuse_missing_link_targets(f, doctype, known, made_types)
        made_types.add(doctype)
        for fld in known:
            made[(doctype, _sanitize_custom_fieldname(str(fld.get("id") or "field")))] = _NO_CONSTRAINT
        if not known:
            made[(doctype, "title")] = _NO_CONSTRAINT

    def _check_entity_add(self, f: Any, entity_id: str, doctype: str, defn: dict[str, Any], made_types: set[str],
                          made: dict[tuple[str, str], Any]) -> None:
        """The refusals `_add_entity` raises, without its writes, and the type and fields it would leave behind."""
        fields = [fld for fld in defn.get("fields") or [] if isinstance(fld, dict)]
        exists = doctype in made_types or self._doctype_exists(f, doctype)
        if not is_contract_mapped_entity(entity_id):
            if exists and doctype not in made_types and not self._adapter_owns_doctype(f, doctype):
                raise self._refuse("protected_subject")
            self._refuse_constrained_fields(fields)
            self._project_new_type(f, doctype, made_types, made, fields)
            return
        if not exists:
            raise self._refuse("subject_missing")
        if any(fld.get("type", "string") not in BLUEPRINT_TO_FRAPPE_FIELDTYPE for fld in fields):
            raise self._refuse("unsupported_value_type")
        added: dict[tuple[str, str], Any] = {}  # every field is judged against the state before this step, as execute does
        new_fields: list[dict[str, Any]] = []
        for fld in fields:
            names = [_sanitize_custom_fieldname(str(fld.get("id") or "field")), str(fld.get("id"))]
            holders = self._held_fields(f, doctype, names, made_types, made)
            if holders:
                if any(self._lacks_constraint(x, fld.get("unique"), fld.get("indexed")) for x in holders):
                    raise self._refuse("unique_or_index")
            elif fld.get("unique") or fld.get("indexed"):
                raise self._refuse("unique_or_index")
            else:
                added[(doctype, names[0])] = _NO_CONSTRAINT
                new_fields.append(fld)
        self._refuse_missing_link_targets(f, doctype, new_fields, made_types)
        made.update(added)

    def _find_warehouse(
        self,
        f: Any,
        wh_name: str,
        *,
        company_name: str | None = None,
        require_company: bool = True,
    ) -> tuple[str | None, str | None]:
        """Return (existing warehouse name, company) for a Blueprint warehouse id (BPL-027).

        The engine requires a company on a warehouse and names it "<warehouse_name> - <abbr>", so a lookup by the
        bare id misses it and an insert without a company fails.

        Company resolution is fail-closed:
        - If ``company_name`` is explicitly provided (in the Blueprint definition or step params), verify it exists
          on the site; otherwise raise ``site_not_ready``.
        - Otherwise, if more than one Company exists on the site, refuse to guess (never silently pick a global
          default or the oldest company) and raise ``site_not_ready``.
        - If exactly one Company exists, use it.
        - If no Company exists: raise ``site_not_ready`` when ``require_company=True`` (``location.upsert``), or
          return ``(None, None)`` when ``require_company=False`` (``location.disable`` is a documented no-op because
          zero companies means no company-scoped warehouse exists to disable).
        """
        meta = f.get_meta("Warehouse") if hasattr(f, "get_meta") else None
        company_field = meta.get_field("company") if meta is not None else None
        if company_field is None:
            if hasattr(f.db, "exists") and f.db.exists("Warehouse", wh_name):
                return wh_name, None
            return None, None
        companies = [str(c) for c in f.get_all("Company", pluck="name", order_by="creation asc") if c]
        explicit = company_name.strip() if isinstance(company_name, str) and company_name.strip() else None
        if explicit is not None:
            if explicit not in companies:
                raise FrappeBackendError("site_not_ready", stage="execute", side_effect_free=True)
            company = explicit
        elif len(companies) > 1:
            raise FrappeBackendError("site_not_ready", stage="execute", side_effect_free=True)
        elif len(companies) == 1:
            company = companies[0]
        else:
            if require_company:
                raise FrappeBackendError("site_not_ready", stage="execute", side_effect_free=True)
            return None, None
        existing = f.db.get_value("Warehouse", {"warehouse_name": wh_name, "company": company}, "name")
        return (str(existing) if existing else None), company

    def _refuse_protected_entity(self, entity_id: str) -> None:
        """No field or type is added to a protected or locked entity, or to a reserved internal name, whatever the plan
        said (SEC-022, ADR-0051; BPL-031 review). Raised before any write."""
        if is_protected_entity(entity_id):
            raise self._refuse("protected_subject")

    def _add_entity(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, entity_id: str, doctype: str,
                    defn: dict[str, Any]) -> None:
        """entity.add (BPL-031). The rule comes from the mapping contract and ADR-0051 item 3:
        - an entity the contract maps to a built-in type gets the Blueprint's fields as custom fields on that type,
          through the guarded field path; a missing built-in is refused, never created under its name;
        - an entity with no mapping becomes one adapter-owned custom type (custom=1 in the adapter's module); if the
          derived name is already an engine type the adapter did not make, it is refused instead of applying nothing.
        Every refusal is raised before any write."""
        exists = self._doctype_exists(f, doctype)
        meta_now = f.get_meta(doctype) if exists else None
        for fld in [x for x in defn.get("fields") or [] if isinstance(x, dict)]:  # fix round 2 (Eldon 18), before any write
            fieldname = _sanitize_custom_fieldname(str(fld.get("id") or "field"))
            held = meta_now is not None and any(meta_now.get_field(n) is not None for n in (fieldname, str(fld.get("id"))))
            if not held and self._definition_default_illegal(doctype, fieldname, fld):  # fix round 3: as its holders
                raise self._refuse("unsupported_value_type")
        if not is_contract_mapped_entity(entity_id):
            if exists and not self._adapter_owns_doctype(f, doctype):
                raise self._refuse("protected_subject")
            self._ensure_doctype_exists(f, doctype, defn)
            return
        if not exists:
            raise self._refuse("subject_missing")
        fields = [fld for fld in defn.get("fields") or [] if isinstance(fld, dict)]
        if any(fld.get("type", "string") not in BLUEPRINT_TO_FRAPPE_FIELDTYPE for fld in fields):
            raise self._refuse("unsupported_value_type")
        meta = f.get_meta(doctype)
        journaled = self._journaled_fields(f, doctype)
        add: list[tuple[str, dict[str, Any]]] = []
        restore: list[tuple[str, dict[str, Any]]] = []
        present: list[str] = []
        for fld in fields:
            fieldname = _sanitize_custom_fieldname(str(fld.get("id") or "field"))
            held = meta.get_field(fieldname)
            holders = [x for x in (held, meta.get_field(str(fld.get("id")))) if x is not None]
            if holders:
                # A field the type already holds (a native field of the same name, or one added earlier) is left alone, but
                # only if it already enforces what the definition asks for: skipping it must never apply the field without
                # its unique or index constraint (Q-603). The exception is a field this adapter added that a rollback hid:
                # re-applying the entity restores it.
                if any(self._lacks_constraint(x, fld.get("unique"), fld.get("indexed")) for x in holders):
                    raise self._refuse("unique_or_index")
                present.append(fieldname)
                if held is not None and fieldname in journaled and int(getattr(held, "hidden", 0) or 0):
                    restore.append((fieldname, fld))
                continue
            if fld.get("unique") or fld.get("indexed"):
                # The guarded field path cannot deploy unique or index DDL here (it queues it for a controlled admin
                # deployment and the gate approval is not passed to the backend), so the field is never added without
                # its constraint: refuse the entity before any write (Q-603).
                raise self._refuse("unique_or_index")
            add.append((fieldname, fld))
        self._refuse_missing_link_targets(f, doctype, [fld for _, fld in add], set())
        # Intent first, so a rollback finds every field this step may have created; a row becomes "created" only once this
        # call has created the field itself, and one whose field appeared without us is dropped, never adopted.
        if add or present:
            self._record_entity_fields(f, doctype, [name for name, _ in add], present)
        wrote = False
        try:
            for fieldname, fld in add:
                if self._apply_or_restore_custom_field(f, dep, tenant_id, doctype, fieldname, fld):
                    self._confirm_entity_field(f, doctype, fieldname)
                wrote = True
            for fieldname, fld in restore:
                self._apply_or_restore_custom_field(f, dep, tenant_id, doctype, fieldname, fld)
                wrote = True
        except FrappeBackendError as exc:
            # BPL-033: a clean refusal is side-effect free for the whole step only while no field of it was written; then
            # the pending intent rows this call recorded are dropped, so the step leaves nothing behind.
            if wrote or not exc.side_effect_free:
                raise self._with_effects(exc) from None
            self._drop_pending_entity_fields(f, doctype, [name for name, _ in add])
            raise

    @staticmethod
    def _has_constraint(field: Any, prop_ptr: str) -> bool:
        """Does the engine field carry unique (/unique) or an index (/indexed; a unique field is indexed)?"""
        is_unique = bool(int(getattr(field, "unique", 0) or 0))
        return is_unique if prop_ptr == "/unique" else is_unique or bool(int(getattr(field, "search_index", 0) or 0))

    @classmethod
    def _lacks_constraint(cls, field: Any, unique: Any, indexed: Any) -> bool:
        """True when a definition asks for unique or index and this engine field does not carry it."""
        return bool((unique and not cls._has_constraint(field, "/unique")) or (indexed and not cls._has_constraint(field, "/indexed")))

    _ENTITY_FIELD_TABLE = "Change Engine Entity Field"

    def _journaled_fields(self, f: Any, doctype: str) -> set[str]:
        """Custom fields this adapter created for an entity.add on this existing type (never native, earlier or pending)."""
        if not f.db.table_exists(self._ENTITY_FIELD_TABLE):
            return set()
        rows = f.db.sql(
            f"SELECT fieldname FROM `tab{self._ENTITY_FIELD_TABLE}` WHERE doctype = %s AND status = 'created'", (doctype,)
        )
        return {str(r[0]) for r in rows or []}

    def _record_entity_fields(self, f: Any, doctype: str, fieldnames: list[str], present: list[str]) -> None:
        """Journal the intent to create fieldnames as pending; drop a stale pending row of a field that now exists."""
        if fieldnames:
            f.db.sql(
                f"CREATE TABLE IF NOT EXISTS `tab{self._ENTITY_FIELD_TABLE}` ("
                "doctype VARCHAR(140) NOT NULL, fieldname VARCHAR(140) NOT NULL, "
                "status VARCHAR(16) NOT NULL DEFAULT 'pending', PRIMARY KEY (doctype, fieldname))"
            )
        if f.db.table_exists(self._ENTITY_FIELD_TABLE):
            for fieldname in present:
                f.db.sql(
                    f"DELETE FROM `tab{self._ENTITY_FIELD_TABLE}` WHERE doctype = %s AND fieldname = %s AND status = 'pending'",
                    (doctype, fieldname),
                )
        for fieldname in fieldnames:
            f.db.sql(
                f"INSERT IGNORE INTO `tab{self._ENTITY_FIELD_TABLE}` (doctype, fieldname, status) VALUES (%s, %s, 'pending')",
                (doctype, fieldname),
            )
        if hasattr(f.db, "commit"):
            f.db.commit()

    def _confirm_entity_field(self, f: Any, doctype: str, fieldname: str) -> None:
        f.db.sql(
            f"UPDATE `tab{self._ENTITY_FIELD_TABLE}` SET status = 'created' "
            "WHERE doctype = %s AND fieldname = %s AND status = 'pending'",
            (doctype, fieldname),
        )
        if hasattr(f.db, "commit"):
            f.db.commit()

    def _drop_pending_entity_fields(self, f: Any, doctype: str, fieldnames: list[str]) -> None:
        """Remove the pending intent rows of fields this call did not create (a failed delete raises, never clean)."""
        if not fieldnames or not f.db.table_exists(self._ENTITY_FIELD_TABLE):
            return
        for fieldname in fieldnames:
            f.db.sql(
                f"DELETE FROM `tab{self._ENTITY_FIELD_TABLE}` WHERE doctype = %s AND fieldname = %s AND status = 'pending'",
                (doctype, fieldname),
            )
        if hasattr(f.db, "commit"):
            f.db.commit()

    @staticmethod
    def _with_effects(exc: FrappeBackendError) -> FrappeBackendError:
        """The same error from a step that already wrote: compensation cannot assume it left nothing behind."""
        return FrappeBackendError(exc.code, exc.details, exc.stage, side_effect_free=False)

    def _refuse_missing_link_targets(self, f: Any, doctype: str, fields: list[dict[str, Any]], made_types: set[str]) -> None:
        """BPL-033: a Link field whose target type is neither on the engine, nor made by an earlier step, nor the type
        itself is refused before any write (the engine would raise on insert). `subject_missing` is the contract's code
        (5.4); the pointer names the missing entity."""
        for fld in fields:
            target = fld.get("target")
            if fld.get("type") != "link" or not isinstance(target, str) or not target:
                continue
            target_dt = entity_to_doctype(target)
            if target_dt == doctype or target_dt in made_types or self._doctype_exists(f, target_dt):
                continue
            pointer = "/entities/" + target.replace("~", "~0").replace("/", "~1")
            raise FrappeBackendError("plan_rejected", {"reasonCode": "subject_missing", "pointer": pointer},
                                     stage="execute", side_effect_free=True)

    def _quarantine_entity_fields(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, doctype: str) -> None:
        """entity.quarantine on a built-in type: hide exactly the custom fields its entity.add created; data stays."""
        for fieldname in self._entity_fields_to_hide(f, tenant_id, doctype):
            self._quarantine_field(dep, tenant_id, doctype, fieldname)

    def _entity_fields_to_hide(self, f: Any, tenant_id: str, doctype: str) -> list[str]:
        """The journaled custom fields an entity.quarantine hides. Slice 4 (Eldon's list on #938): the journal row alone
        proves nothing, so every one must be a field the adapter placed (`_adapter_placed`, read on the engine now),
        checked for all before the first is hidden (here and at readiness); else the step is refused. A failed read raises."""
        meta = f.get_meta(doctype)
        hide = [n for n in sorted(self._journaled_fields(f, doctype)) if n.startswith("custom_") and meta.get_field(n) is not None]
        if any(not self._adapter_placed(f, tenant_id, doctype, n) for n in hide):
            raise self._refuse("protected_subject")
        return hide

    @staticmethod
    def _doctype_exists(f: Any, doctype: str) -> bool:
        if f.db.exists("DocType", doctype):
            return True
        return bool(getattr(f.db, "table_exists", None) and f.db.table_exists(doctype))

    @staticmethod
    def _adapter_owns_doctype(f: Any, doctype: str) -> bool:
        row = f.db.get_value("DocType", doctype, ["name", "custom", "module"])  # a failed read raises
        return bool(row) and str(row[0]) == doctype and int(row[1] or 0) == 1 and row[2] == ADAPTER_DOCTYPE_MODULE

    def _refuse_constrained_fields(self, fields: list[Any]) -> None:
        """BPL-043 (Q-603): a type this adapter makes never carries `unique` or `indexed` fields, with or without a gate
        approval: creating one would deploy constraint DDL outside the guarded DDL gate. Refused before any write."""
        if any(isinstance(fld, dict) and (fld.get("unique") or fld.get("indexed")) for fld in fields):
            raise self._refuse("unique_or_index")

    def _ensure_doctype_exists(self, f: Any, doctype: str, defn: dict[str, Any]) -> None:
        self._refuse_constrained_fields(defn.get("fields") or [])
        if getattr(f.db, "table_exists", None) and f.db.table_exists(doctype):
            return
        known = [fld for fld in defn.get("fields") or [] if isinstance(fld, dict) and fld.get("type", "string") in BLUEPRINT_TO_FRAPPE_FIELDTYPE]
        self._refuse_missing_link_targets(f, doctype, known, set())
        fields = []
        for fld in defn.get("fields", []):
            if not isinstance(fld, dict):
                continue
            bp_t = fld.get("type", "string")
            if bp_t not in BLUEPRINT_TO_FRAPPE_FIELDTYPE:
                continue
            fname = _sanitize_custom_fieldname(str(fld.get("id") or "field"))
            fields.append(self._to_frappe_field_def(doctype, fname, fld))
        if not fields:
            fields = [{"fieldname": "title", "fieldtype": "Data", "label": "Title"}]
        doc = f.get_doc({"doctype": "DocType", "name": doctype, "module": ADAPTER_DOCTYPE_MODULE, "custom": 1, "fields": fields})
        try:
            doc.insert(ignore_permissions=True)
        except Exception as exc:
            raise self._type_refusal(f, doctype) from exc
        if hasattr(f.db, "commit"):
            f.db.commit()

    @staticmethod
    def _type_refusal(f: Any, doctype: str) -> FrappeBackendError:
        """Slice 4: the engine refused the new type. Side-effect free only when, after a rollback, neither its DocType row
        nor its table exists, read past the engine's table cache; a failed rollback, cache clear or read is not clean."""
        try:
            f.db.rollback()
            f.clear_cache(doctype=doctype)  # fix round 1 (L10): no cached meta of the refused type stays behind
            clean = not f.db.table_exists(doctype, cached=False) and not f.db.exists("DocType", doctype)
        except Exception:
            clean = False
        return FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=bool(clean))

    @staticmethod
    def _has_docfield(dep: FrappeDeploymentAdapter, doctype: str, fieldname: str) -> bool:
        """Does the type's own definition declare the field? Read on the snapshot's connection; a failed read raises,
        it is never "absent"."""
        return bool(dep._frappe.db.sql(
            "SELECT name FROM `tabDocField` WHERE parent = %s AND fieldname = %s", (doctype, fieldname)
        ))

    def _apply_or_restore_custom_field(
        self,
        f: Any,
        dep: FrappeDeploymentAdapter,
        tenant_id: str,
        doctype: str,
        fieldname: str,
        defn: dict[str, Any],
    ) -> bool:
        """Create the custom field, or restore a quarantined one; True only when this call created it."""
        dep_id = self._next_id("dep_cf")
        snap = dep.take_snapshot(doctype, fieldname, expected_deployment_id=dep_id)
        # BPL-044, BPL-048: the snapshot reads both the Custom Field and the DocField rows (the fields of a type this adapter
        # made are DocField rows), so `has_meta` covers both, and a name held by both comes back as an error. Fail closed on
        # that, and on a DocField of a type the adapter did not make, which is not a field it may restore. Any other errored
        # snapshot keeps its own refusal below.
        if snap.error_code == "ambiguous_field_metadata":
            raise FrappeBackendError("recovery_required", stage="execute")
        if (not snap.error_code and snap.has_meta and self._has_docfield(dep, doctype, fieldname)
                and not self._adapter_owns_doctype(f, doctype)):
            raise FrappeBackendError("recovery_required", stage="execute")
        has_meta = snap.has_meta
        if has_meta and snap.has_col and not self._adapter_placed(f, tenant_id, doctype, fieldname):
            raise self._refuse("protected_subject")  # BPL-033 slice 2 (D2 of #916): never restore a field not ours
        if has_meta and snap.has_col:
            # Non-destructive restore of a quarantined field (preserve column & existing rows!). The field exists, so a
            # unique or index request is only accepted if it already carries it (it is never added here, Q-603).
            if self._lacks_constraint(f.get_meta(doctype).get_field(fieldname), defn.get("unique"), defn.get("indexed")):
                raise self._refuse("unique_or_index")
            self._apply_property_setter(dep, tenant_id, doctype, fieldname, "hidden", 0, "Check")
            self._apply_property_setter(dep, tenant_id, doctype, fieldname, "reqd", 1 if defn.get("required") else 0, "Check")
            self._apply_property_setter(dep, tenant_id, doctype, fieldname, "read_only", 1 if defn.get("readOnly") else 0, "Check")
            dep.clear_doctype_cache(doctype)
            return False

        if has_meta != snap.has_col:
            raise FrappeBackendError("recovery_required", stage="execute")

        frappe_field_def = self._to_frappe_field_def(doctype, fieldname, defn)
        base_rev = dep.get_doctype_revision_hash(doctype)
        ddl_plan = dep.inspect_ddl_plan(doctype, frappe_field_def)
        is_decimal_additive = (
            ddl_plan.inspectable
            and not defn.get("unique")
            and not defn.get("indexed")
            and len(ddl_plan.statements) == 1
            and bool(_DECIMAL_ADD_RE.match(ddl_plan.statements[0]))
        )
        # The decimal phantom-MODIFY case supplies its own judged plan; everything else (both locks, the fresh read
        # view, the idempotency and recovery lookups, the timeout before the intent, the journal, finalization) is
        # the one guarded sequence.
        approved_plan = (
            DDLPlanInspection(inspectable=True, statements=list(ddl_plan.statements), is_approved_additive_only=True)
            if is_decimal_additive and not ddl_plan.is_approved_additive_only
            else None
        )
        try:
            outcome = execute_single_field_deployment(
                db=dep,
                deployment_id=dep_id,
                idempotency_key=f"idemp-{dep_id}",
                site_id=tenant_id,
                doctype=doctype,
                base_revision_hash=base_rev,
                field_def=frappe_field_def,
                approved_plan=approved_plan,
            )
        except SessionDiscardedError:
            raise FrappeBackendError("recovery_required", stage="execute") from None
        except (IdempotencyConflictError, DeploymentIntentConflictError, DurableEvidenceError, LockTimeoutError):
            # A clean refusal with no effect: the deployment id or key is already bound to something else, or
            # the durable evidence or the timeout could not be established. The details stay in the log.
            raise FrappeBackendError("engine_unavailable", stage="execute") from None
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        # BPL-033: two clean refusals leave no field, column or index, so compensation may undo the earlier steps: the DDL
        # gate refused the plan before any intent, or the engine refused the field and the reconciliation verified the
        # baseline (ADR-001 row 1). Every other refusal (a failed lock, lookup, read or plan inspection) stays fail closed.
        if (status == "REJECTED" and outcome.get("fallback_action") == "QUEUE_FOR_CONTROLLED_ADMIN_DEPLOYMENT"
                and ddl_plan.inspectable):
            raise FrappeBackendError("plan_rejected", {"reasonCode": "storage_not_additive"}, stage="execute", side_effect_free=True)
        if status == "FAILED_CLEAN" and outcome.get("disposition") == "ABSENT_ABSENT_BASELINE_VERIFIED":
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True)
        if status not in ("APPLIED", "ALREADY_APPLIED"):
            raise FrappeBackendError("engine_unavailable", stage="execute")
        dep.wrote = True  # type: ignore[attr-defined]
        return status == "APPLIED"

    def _quarantine_field(self, dep: FrappeDeploymentAdapter, tenant_id: str, doctype: str, fieldname: str) -> None:
        # BPL-033: not mandatory first; the engine refuses to hide a mandatory field without a default (bench, step 56).
        self._apply_property_setter(dep, tenant_id, doctype, fieldname, "reqd", 0, "Check")
        self._apply_property_setter(dep, tenant_id, doctype, fieldname, "hidden", 1, "Check")
        dep.clear_doctype_cache(doctype)

    def _delete_property_setter(
        self,
        dep: FrappeDeploymentAdapter,
        doctype: str,
        fieldname: str,
        property_name: str,
    ) -> None:
        if property_name not in PROPERTY_TYPE_MAP:
            return
        dep.wrote = True  # type: ignore[attr-defined]  # set first: a delete that raised may still have gone through
        dep.delete_property_setter(doctype, fieldname, property_name)
        dep.clear_doctype_cache(doctype)

    def _unset_property(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, doctype: str, fieldname: str,
                        property_name: str, property_type: str) -> None:
        """BPL-033 slice 2: a step with no `after`. Fix round 1: one write or one delete, never both, so no failure can
        leave the setter gone and another value showing. The value the field was created with is read from its own row
        (the Custom Field, or the DocField of a type this adapter made; the meta would show the setter instead):
        - it is the unset value (`UNSET_VALUES`): the property setter is removed, and the field shows that value again;
        - it is another one (a field created mandatory, or with a default): the unset value is written as the property
          setter, through the guarded writer, which reads it back;
        - it cannot be read: refused before any write."""
        found, base = self._created_value(f, doctype, fieldname, property_name)
        if not found:
            raise self._refuse("unsupported_value_type")
        unset = UNSET_VALUES[property_name]
        if (int(base or 0) if property_type == "Check" else (base or "")) == unset:
            self._delete_property_setter(dep, doctype, fieldname, property_name)
        else:
            self._apply_property_setter(dep, tenant_id, doctype, fieldname, property_name, unset, property_type)

    def _created_value(self, f: Any, doctype: str, fieldname: str, property_name: str) -> tuple[bool, Any]:
        """(found, value): the property as the field's own row holds it, without property setters. `property_name` is
        one of `UNSET_VALUES` (a fixed column name). A failed read raises."""
        if property_name not in UNSET_VALUES:
            return False, None
        filters = {"dt": doctype, "fieldname": fieldname}
        if f.db.exists("Custom Field", filters):
            return True, f.db.get_value("Custom Field", filters, property_name)
        if self._adapter_owns_doctype(f, doctype):
            rows = f.db.sql(f"SELECT `{property_name}` FROM `tabDocField` WHERE parent = %s AND fieldname = %s",
                            (doctype, fieldname))
            if rows:
                return True, rows[0][0]
        return False, None

    def _apply_property_setter(
        self,
        dep: FrappeDeploymentAdapter,
        tenant_id: str,
        doctype: str,
        fieldname: str,
        property_name: str,
        value: Any,
        property_type: str,
    ) -> None:
        if property_name not in PROPERTY_TYPE_MAP:
            return
        dep_id = self._next_id("dep_ps")
        if property_name == "options" and fieldname and hasattr(dep, "options_check") and not getattr(dep, "in_memory", True):
            try:
                return self._apply_options(dep, tenant_id, doctype, fieldname, value, property_type, dep_id)
            finally:
                dep.options_check, dep.option_base, dep.option_seq = None, None, None  # type: ignore[attr-defined]
                dep.option_creation, dep.option_own = None, None  # type: ignore[attr-defined]
        outcome = execute_property_setter_deployment(
            db=dep,
            deployment_id=dep_id,
            site_id=tenant_id,
            doctype=doctype,
            fieldname=fieldname,
            property_name=property_name,
            value=value,
            property_type=property_type,
            user_roles=self._actor_roles,
            idempotency_key=f"idemp-{dep_id}",
        )
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        if status not in ("APPLIED", "ALREADY_APPLIED"):
            raise self._clean_refusal(outcome, "PROPERTY_SETTER_APPLY_FAILED")
        dep.wrote = True  # type: ignore[attr-defined]

    def _apply_options(self, dep: Any, tenant_id: str, doctype: str, fieldname: str, value: Any, property_type: str,
                       dep_id: str) -> None:
        """BPL-050: an `options` write of a select field, with the witness of the options this adapter wrote last
        (`_options_touched`: the options the engine shows must be that witness and the field's own row one the adapter
        knows; no witness yet: not judged), read now, again under the writer's locks (where the stamp's place is taken)
        and once more as a locking read just before the write; else `definition_conflict` with nothing written. The
        `APPLIED` outcome stores its place (`OPTION_SEQ_KEY`), the own row it found (`OPTION_OWN_KEY`) and that row's
        `creation` (`FIELD_CREATION_KEY`)."""
        f = dep._frappe
        held = read_option_rows(f, doctype, fieldname)
        if self._options_touched(f, tenant_id, doctype, fieldname, held)[0]:
            raise self._refuse("definition_conflict")

        def check(_baseline: Any) -> None:
            now = read_option_rows(f, doctype, fieldname)
            touched, place, created = self._options_touched(f, tenant_id, doctype, fieldname, now)  # under the locks
            if now != held or touched:
                raise self._refuse("definition_conflict")
            dep.option_seq, dep.option_creation, dep.option_own = place, created, now[1]

        dep.options_check, dep.option_base, dep.option_seq = check, held, None
        outcome = execute_property_setter_deployment(
            db=dep, deployment_id=dep_id, site_id=tenant_id, doctype=doctype, fieldname=fieldname,
            property_name="options", value=value, property_type=property_type, user_roles=self._actor_roles,
            idempotency_key=f"idemp-{dep_id}")
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        if status == "FAILED_CLEAN" and read_option_rows(f, doctype, fieldname) != held:
            raise self._refuse("definition_conflict")  # a person's save stopped the write before it wrote: theirs stays
        if status not in ("APPLIED", "ALREADY_APPLIED"):
            raise self._clean_refusal(outcome, "PROPERTY_SETTER_APPLY_FAILED")
        dep.wrote = True

    def _options_touched(self, f: Any, tenant_id: str, doctype: str, fieldname: str,
                         rows: tuple[str, str]) -> tuple[bool, int, str | None]:
        """BPL-050: (someone other than this adapter changed the select field's options, the place of our next write, the
        own row's `creation`). `rows` is (shown, own row) as `read_option_rows` reads them. Changed: a witness exists
        (`_option_last`) and the options shown are not it, or the own row holds neither what our last write found there nor
        its value (fix round 1: the engine's form saves a custom field's options in its own row, where our setter hides them).
        Before the first write with a place nothing is judged: the options a field was created with are not stored."""
        last, place, known, created = self._option_last(f, tenant_id, doctype, fieldname)
        return last is not None and (last != rows[0] or rows[1] not in known), place, created

    def _option_last(self, f: Any, tenant_id: str, doctype: str,
                     fieldname: str) -> tuple[str | None, int, frozenset[str], str | None]:
        """BPL-050: (the options this adapter wrote LAST on the select field for this site, None when no write of ours has
        a place; the place of the next write; the own-row values it knows; the own row's `creation`). A row of ours with
        no place (written before this witness) is no witness, so an older site is not blocked; fix round 1: neither is
        a stamp whose stored `creation` is not the own row's now (the field was deleted and added again). Known: of the
        stamp at the top place, the own row it found (`OPTION_OWN_KEY`, untouched since) and its value (the engine's form
        copies the options shown into the own row on any save); nothing older. Two stamps at the top place with
        different values refuse. A failed read raises."""
        created = options_row_creation(f, doctype, fieldname)
        if not f.db.table_exists(self._AUDIT_TABLE):
            return None, 1, frozenset(), created
        read_ids = _read_site_ids(tenant_id, f, self.site_resolver)
        rows = f.db.sql(self._PLACED_AUDIT_SQL.format(table=self._AUDIT_TABLE, ids=", ".join(["%s"] * len(read_ids))),
                        (*read_ids, doctype, fieldname))
        stamps: list[tuple[int, str, Any]] = []
        for deployment_id, status, outcome_json, site_id, row_doctype, row_fieldname in rows or []:
            if not (isinstance(deployment_id, str) and deployment_id.startswith(PROPERTY_DEPLOYMENT_PREFIX)
                    and status == "APPLIED" and site_id in read_ids and row_doctype == doctype
                    and row_fieldname == fieldname):
                continue
            outcome = json.loads(outcome_json) if isinstance(outcome_json, str) else {}
            if not isinstance(outcome, dict) or outcome.get("property_name") != "options":
                continue
            value, place = outcome.get("value"), outcome.get(OPTION_SEQ_KEY)
            if (isinstance(place, int) and not isinstance(place, bool) and place > 0 and isinstance(value, str)
                    and outcome.get(FIELD_CREATION_KEY) == created):
                stamps.append((place, value, outcome.get(OPTION_OWN_KEY)))
        if not stamps:
            return None, 1, frozenset(), created
        top = max(p for p, _, _ in stamps)
        values = {v for p, v, _ in stamps if p == top}
        if len(values) != 1:
            raise self._refuse("definition_conflict")
        known = values | {o for p, _, o in stamps if p == top and isinstance(o, str)}
        return next(iter(values)), top + 1, frozenset(known), created

    @staticmethod
    def _clean_refusal(outcome: dict[str, Any], *dispositions: str) -> FrappeBackendError:
        """BPL-033 slice 4: the engine said no at the write and the guarded writer read the target back as it was before
        (`FAILED_CLEAN` with that writer's apply-failed disposition, never `AUDIT_PREPARE_FAILED` or another refusal that
        read nothing back): side-effect free, so compensation puts the earlier steps back and the site stays usable.
        `execute_step` takes the mark away when the same step wrote before. Every other outcome stays fail closed."""
        clean = outcome.get("status") == "FAILED_CLEAN" and outcome.get("disposition") in dispositions
        return FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=clean)

    def _deploy_workflow(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, defn: dict[str, Any]) -> None:
        wf_id = str(defn.get("id") or "workflow")
        entity_id = str(defn.get("entity") or "sales_order")
        doctype = entity_to_doctype(entity_id)
        transitions = defn.get("transitions") or []
        states_raw = defn.get("states") or []
        draft_sources = {t.get("from") for t in transitions if isinstance(t, dict)}

        # SEC-022 (ADR-0051): states and roles get adapter-owned names; refuse, before any write, a name that is not
        # a Blueprint id or that the engine already holds under another spelling (it matches names without case).
        state = self._managed_state_name
        state_names = {state(s.get("id")) for s in states_raw}
        state_names |= {state(t.get(k)) for t in transitions for k in ("from", "to")}
        for name in sorted(state_names):  # a failed read raises: no lookup error is taken as "no collision"
            stored = f.db.get_value("Workflow State", name, "name")
            if stored and str(stored) != name:
                raise self._refuse("protected_subject")
        # Every transition names its roles (the Blueprint requires at least one); none falls back to a default.
        if not all(isinstance(t, dict) and isinstance(t.get("allowedRoles"), list) and t["allowedRoles"] for t in transitions):
            raise self._refuse("unsupported_value_type")
        role = {r: self._managed_role(f, r)[0] for t in transitions for r in t["allowedRoles"]}

        self._ensure_doctype_exists(f, doctype, {})

        # Ensure initial state is first and map doc_status cleanly without direct 0->2 jumps
        ordered_states = sorted(
            states_raw,
            key=lambda s: 0 if s.get("kind") == "initial" else 1,
        )
        state_kind_map = {s["id"]: s.get("kind", "normal") for s in ordered_states}

        wf_states: list[dict[str, Any]] = []
        for s in ordered_states:
            sid = str(s["id"])
            skind = s.get("kind", "normal")
            is_reject = sid.strip().lower() in TERMINAL_REJECT_STATE_NAMES
            if skind == "final":
                # If reachable from a draft state or named cancel/reject, keep doc_status=0 terminal (Frappe 0->2 constraint)
                came_from_non_final = any(
                    t.get("to") == sid and state_kind_map.get(t.get("from")) != "final"
                    for t in transitions
                )
                doc_status = 0 if (is_reject and came_from_non_final) else 1
                is_terminal = True
                style = "Danger" if is_reject else "Success"
            else:
                doc_status = 0
                is_terminal = sid not in draft_sources and skind != "initial"
                style = "Warning" if skind == "normal" else "Primary"

            allow_edit = "System Manager"
            for t in transitions:
                if t.get("from") == sid:
                    allow_edit = role[t["allowedRoles"][0]]
                    break

            wf_states.append(
                {
                    "state": state(sid),
                    "doc_status": doc_status,
                    "allow_edit": allow_edit,
                    "style": style,
                    "is_terminal": is_terminal,
                }
            )

        wf_transitions: list[dict[str, Any]] = []
        for t in transitions:
            action_labels = t.get("actionLabels") if isinstance(t.get("actionLabels"), dict) else {}
            action = str(action_labels.get("en") or t.get("id") or "Proceed")
            # The Workflow Action Master is created by the engine, after the intent and under the locks.
            for r in t["allowedRoles"]:
                wf_transitions.append(
                    {
                        "state": state(t["from"]),
                        "action": action,
                        "next_state": state(t["to"]),
                        "allowed": role[r],
                        "allow_self_approval": False,
                    }
                )

        wf_payload = {
            "workflow_name": wf_id,
            "document_type": doctype,
            "is_active": True,
            "workflow_state_field": "workflow_state",
            "states": wf_states,
            "transitions": wf_transitions,
            "send_email_alert": False,
        }
        dep_id = self._next_id("dep_wf")
        outcome = execute_workflow_deployment(
            db=dep,
            deployment_id=dep_id,
            site_id=tenant_id,
            doctype=doctype,
            workflow_def=wf_payload,
            user_roles=self._actor_roles,
            idempotency_key=f"idemp-{dep_id}",
        )
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        if outcome.get("disposition") == "WORKFLOW_STATE_NAME_COLLISION":  # a state appeared since the check above
            raise FrappeBackendError("plan_rejected", {"reasonCode": "protected_subject"}, stage="execute")
        if status != "APPLIED":
            raise FrappeBackendError("engine_unavailable", stage="execute")

    def _deploy_report(self, f: Any, dep: FrappeDeploymentAdapter, tenant_id: str, defn: dict[str, Any],
                       legacy: dict[str, Any] | None = None) -> None:
        """`legacy`: the record's no-entity definition of a legacy report this deploy fixes in place (slice 3). The row is
        compared with what the old code wrote before any write here, and again under the report engine's locks in the
        session that writes it (`_FieldDeploymentAdapter.report_check`, fix round 1, M1): refused when it differs."""
        report_id = str(defn.get("id") or "report")
        entity_id = str(defn.get("entity") or "sales_order")
        doctype = entity_to_doctype(entity_id)

        def check(row: Any) -> None:
            if legacy is not None:  # #1115 M5: the same check as the legacy enable, Custom Role readers included
                reason = self._legacy_refusal(f, dep, tenant_id, report_id, row if isinstance(row, dict) else None, legacy)
            else:  # slice 4 (#953 residual 3) and slice B (Q-960): not ours, or ours changed by a person since our write
                reason = self._report_write_refusal(f, dep, tenant_id, report_id, row if isinstance(row, dict) else None)
                if reason:
                    raise self._refuse_report(reason, report_id)
            if reason:
                raise self._refuse(reason)

        check(self._read_report(f, report_id))
        # SEC-022 (ADR-0051): validate the roles before any write; no roles is refused, never "All" (fail closed).
        visible = defn.get("visibleToRoles")
        if not isinstance(visible, list) or not visible:
            raise self._refuse("unsupported_value_type")
        roles = [self._managed_role(f, r)[0] for r in visible]
        made_type = not (getattr(f.db, "table_exists", None) and f.db.table_exists(doctype))
        self._ensure_doctype_exists(f, doctype, {})
        if made_type:
            dep.wrote = True  # type: ignore[attr-defined]  # slice 4: a type made here is a write of this step
        columns = report_columns(defn)

        rep_payload = {
            "report_name": report_id,
            "ref_doctype": doctype,
            "columns": columns,
            "filters": [],
            "roles": roles,
        }
        dep_id = self._next_id("dep_rep")
        dep.report_check = check  # type: ignore[attr-defined]  # again under the report engine's locks
        try:
            outcome = execute_report_deployment(
                db=dep,
                deployment_id=dep_id,
                site_id=tenant_id,
                doctype=doctype,
                report_def=rep_payload,
                user_roles=self._actor_roles,
                idempotency_key=f"idemp-{dep_id}",
            )
        except FrappeBackendError as exc:
            raise (self._with_effects(exc) if made_type else exc) from None  # a type made above is a write
        finally:
            dep.report_check = None  # type: ignore[attr-defined]
        status = outcome.get("status")
        if status == "RECOVERY_REQUIRED":
            raise FrappeBackendError("recovery_required", stage="execute")
        if status == "FAILED_CLEAN" and outcome.get("disposition") == "REPORT_CHANGED":
            raise self._refuse("protected_subject")  # slice 4: changed since the locked read, nothing written
        if status != "APPLIED":
            # fix round 1 (M2): a re-read that failed, timed out or deadlocked saw no hand change: `engine_unavailable`,
            # clean (nothing written), unless this step made the type first (`dep.wrote`, `execute_step`)
            raise self._clean_refusal(outcome, "REPORT_APPLY_FAILED", "REPORT_REREAD_FAILED")
        dep.wrote = True  # type: ignore[attr-defined]

    def _resolve_country_defaults(self, f: Any, tenant_id: str) -> dict[str, str]:
        pack = "sa"
        try:
            rows = f.db.sql(
                "SELECT country_pack FROM `tabChange Engine Blueprint State` WHERE tenant_id = %s",
                (tenant_id,),
                as_dict=True,
            )
            if rows:
                first = rows[0]
                raw_pack = first.get("country_pack") if isinstance(first, dict) else first[0]
                if isinstance(raw_pack, str) and raw_pack:
                    pack = raw_pack.lower()
        except Exception:
            pass
        return COUNTRY_DEFAULTS.get(pack, COUNTRY_DEFAULTS["sa"])

    def _sync_settings(
        self,
        f: Any,
        tenant_id: str,
        section: str,
        prop: str,
        value: Any,
        *,
        unset: bool = False,
    ) -> None:
        if section == "i18n" and prop == "/defaultLocale":
            target_lang = self._resolve_country_defaults(f, tenant_id)["language"] if unset else value
            if isinstance(target_lang, str) and hasattr(f.db, "exists") and f.db.exists("System Settings"):
                f.db.set_value("System Settings", "System Settings", "language", target_lang)
        elif section == "compliance" and prop == "/country":
            if unset:
                defaults = self._resolve_country_defaults(f, tenant_id)
            else:
                defaults = COUNTRY_DEFAULTS.get(value.lower()) if isinstance(value, str) else None
            if defaults and hasattr(f.db, "exists") and f.db.exists("System Settings"):
                f.db.set_value("System Settings", "System Settings", "country", defaults["country"])
                f.db.set_value("System Settings", "System Settings", "time_zone", defaults["timezone"])
        if hasattr(f.db, "commit"):
            f.db.commit()

    def _refuse_unheld_flows(self, f: Any, doctype: Any, held: frozenset[str], lock: bool = False) -> None:
        """M1 of the first read of #1222: refuse, before any write, a workflow step on a type where the engine has a
        workflow on that the adapter's record does not hold live (made by hand or by another module): a switch would
        take it off and nothing could put it back. A failed read raises (fail closed)."""
        if not doctype:
            return
        try:
            on = active_workflows(f, doctype, lock=lock)
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        if set(on) - held:
            logger.warning("workflow step refused: the engine has a workflow on %s the record does not hold", doctype)
            raise self._refuse("protected_subject")

    @staticmethod
    def _own_flows_arg(own_flows: Any) -> dict[str, str] | None:
        """`own_flows` as the engine passes it (id -> engine type), or None when the caller passed none."""
        if own_flows is None:
            return None
        return {str(k): str(v) for k, v in dict(own_flows).items()}

    def _refuse_unheld_flow_name(self, f: Any, name: str, own: dict[str, str], lock: bool = False) -> None:
        """M1 of the second read of #1222: refuse, before any write, a workflow write when the engine holds a workflow of
        that name, on any type, on or off, that the adapter's record does not hold there (`flow_row_ours`). A failed
        read raises (fail closed)."""
        try:
            row = workflow_named(f, name, lock=lock)
        except Exception as exc:
            raise FrappeBackendError("engine_unavailable", stage="execute", side_effect_free=True) from exc
        if row is not None and not flow_row_ours(row, name, own):
            logger.warning("workflow step refused: the engine holds a workflow of this name the record does not hold")
            raise self._refuse("protected_subject")

    def workflow_named(self, tenant_id: str, name: str) -> tuple[str, str] | None:
        """M1 of the second read of #1222: for the plan, the engine's workflow found under `name` (`workflow_named`), read
        in the adapter's own engine session. A failed read raises."""
        with self._site_session(tenant_id) as (f, _site_name):
            return workflow_named(f, name)

    def active_workflows(self, tenant_id: str, doctype: str) -> list[str]:
        """M1 of the first read of #1222: for the plan, the workflows the engine has on for `doctype`, read in the
        caller's session (`active_workflows`). A failed read raises."""
        with self._site_session(tenant_id) as (f, _site_name):
            return active_workflows(f, doctype)

    # ------------------------------------------------------------------ roles and permission rules (SEC-022, BPL-032)
    @staticmethod
    def _refuse(reason: str) -> FrappeBackendError:
        """A step the adapter will not apply, raised before any write (plan reason code in details)."""
        return FrappeBackendError("plan_rejected", {"reasonCode": reason}, stage="execute", side_effect_free=True)

    def _managed_state_name(self, state_id: Any) -> str:
        try:
            return engine_state_name(state_id)
        except EngineNameError:
            raise self._refuse("unsupported_value_type") from None

    def _managed_role(self, f: Any, role_id: Any) -> tuple[str, int | None]:
        """(managed name, disabled flag or None when absent) for a Blueprint role id (ADR-0051).

        The engine matches names without case; when its lookup returns a record under another spelling, that
        record is not ours (a built-in or someone else's role) and the step is refused."""
        try:
            name = engine_role_name(role_id)
        except EngineNameError:
            raise self._refuse("unsupported_value_type") from None
        row = f.db.get_value("Role", name, ["name", "disabled"])
        if not row:
            return name, None
        if str(row[0]) != name:
            raise self._refuse("protected_subject")
        return name, int(row[1] or 0)

    def _upsert_role(self, f: Any, role_id: Any, defn: dict[str, Any]) -> None:
        """Create or re-enable the managed role and reconcile its rules; every check runs before the first write."""
        name, disabled = self._managed_role(f, role_id)
        grants = self._role_grants(f, defn)
        plans = [self._plan_rules(f, dt, name, grants.get(dt)) for dt in sorted(set(grants) | self._rule_doctypes(f, name))]
        # ERP-008 S4 fix round 1 (M1 of the RULES 42 read): a write that only takes rights away commits first, with a type
        # the role loses only cleared, and the layout of those types and the clean-up follow in their own transaction
        # (`_clean_after_revoke`), so a failing clean-up cannot hold a revoke back. Any other write keeps one transaction
        # with the clean-up inside it: nothing it gives takes effect before the automatic roles are clean.
        lost = [p["doctype"] for p in plans if not grants.get(p["doctype"])]
        narrowing = disabled == 0 and self._only_takes_away(f, plans, grants)
        if narrowing:
            plans = [self._clear_only_plan(f, p["doctype"], name) if p["doctype"] in lost else p for p in plans]
        stripped: set[str] = set()
        checked = False
        try:
            if disabled is None:
                f.get_doc({"doctype": "Role", "role_name": name, "desk_access": 0, "disabled": 0}).insert(ignore_permissions=True)
            elif disabled:
                f.db.set_value("Role", name, "disabled", 0)
            for plan in plans:
                self._write_rules(f, plan)
            if not narrowing:
                self._strip_automatic_roles(f, stripped)  # ERP-008 S4: the whole site, after any copy of standard rules
            self._verify_rules(f, name, plans)
            checked = True
            if hasattr(f.db, "commit"):
                f.db.commit()
            self._clear_rule_caches(f, plans)
            self._clear_doctype_caches(f, stripped)
        except Exception:
            self._roll_back_rules(f, plans, stripped)
            if checked:  # the commit or the clear after it raised: the engine may hold a wider rule than the store shows
                self._zero_role_rules(f, name, plans)
            raise
        if narrowing:  # outside the block above: a failing clean-up never reaches `_zero_role_rules`
            self._clean_after_revoke(f, name, lost, revoking=False)

    def _zero_role_rules(self, f: Any, name: str, plans: list[dict[str, Any]]) -> None:
        """ERP-008 S2 fix round 2: the commit of a role write, or the cache clear after it, raised. The engine runs
        queued after-commit jobs inside `commit()`, so the rows may be kept while the step fails and the store keeps
        the role's old version. So that no holder of the role keeps a right the store does not show, every rule row of
        this role is set to all zero by a plain UPDATE (no document hook, no cache step) and committed, then each
        touched type's cached rules are cleared. If the commit failed before keeping anything, this also takes the
        role's old rules away (fail safe). The apply ends `recovery_required` either way, so the role gives no right
        until a person resolves the block and the role is written again. Best effort: the caller raises the first
        error."""
        cols = ", ".join(f"`{k}` = 0" for k in (*RULE_FLAGS, "if_owner"))
        try:
            f.db.sql(f"UPDATE `tabCustom DocPerm` SET {cols} WHERE `role` = %s", (name,))
            if hasattr(f.db, "commit"):
                f.db.commit()
        except Exception:
            if hasattr(f.db, "rollback"):
                try:
                    f.db.rollback()
                except Exception:
                    pass
        for plan in plans:  # each type on its own: one failed clear leaves no other type cached
            try:
                self._clear_rule_caches(f, [plan])
            except Exception:
                pass

    def _disable_role(self, f: Any, role_id: Any) -> None:
        """A disabled role keeps its record and holds no rules (ADR-0039 RM-008)."""
        name, disabled = self._managed_role(f, role_id)
        if disabled is None:
            return
        # ERP-008 S4 fix round 1 (M1): first only take away (every rule row of the role to zero, the role disabled) and
        # commit; the field layout, which can move a field back to level 0, and the clean-up follow on their own.
        doctypes = sorted(self._rule_doctypes(f, name))
        plans = [self._clear_only_plan(f, dt, name) for dt in doctypes]
        try:
            for plan in plans:
                self._write_rules(f, plan)
            self._verify_rules(f, name, plans)
            f.db.set_value("Role", name, "disabled", 1)
            if hasattr(f.db, "commit"):
                f.db.commit()
        except Exception:
            self._roll_back_rules(f, plans)
            raise
        self._clear_doctype_caches(f, set(doctypes))  # every type tried, the first failure raised
        self._clean_after_revoke(f, name, doctypes, revoking=True)

    @staticmethod
    def _only_takes_away(f: Any, plans: list[dict[str, Any]], grants: dict[str, Any]) -> bool:
        """ERP-008 S4 fix round 1 (M1): True only when the planned write gives no managed role anything it does not hold
        now. A type the role loses is written clear-only first (its layout follows with the clean-up). On every other
        type: it already has custom rules; no field moves to level 0 (where a role the adapter does not own, an automatic
        one too, may read it); a planned level-0 rule asks for no right outside what that role holds on level 0 now; and
        a planned rule on a higher level asks, for every field that will sit there (moved or staying), for no right
        outside what that role holds now on the level the field sits on today (managed rules on higher levels that the
        plan does not name are cleared, and a level a rule of another role holds is never used, so nothing else changes
        there). An owner-only rule never becomes one on every record. Anything else counts as widening (fail closed)."""

        def held(rows: list[dict[str, Any]], owner_only: bool) -> set[str]:
            return {k for r in rows if owner_only or not int(r.get("if_owner") or 0) for k in RULE_FLAGS if int(r.get(k) or 0)}

        for plan in plans:
            if not grants.get(plan["doctype"]):
                continue
            moves = dict(plan["setters"])
            if not plan["custom"] or any(level == 0 for level in moves.values()):
                return False
            old = {d.fieldname: int(getattr(d, "permlevel", 0) or 0)
                   for d in f.get_meta(plan["doctype"]).fields if getattr(d, "fieldname", None)}
            new = {fn: moves.get(fn, lvl) for fn, lvl in old.items()}
            for (role, level), values in plan["target"].items():
                want = {k for k in RULE_FLAGS if int(values.get(k) or 0)}
                owner_only = bool(int(values.get("if_owner") or 0))
                if not want:
                    continue
                levels = {old[fn] for fn, lvl in new.items() if lvl == level} if level else {0}
                if not levels or any(not want <= held(plan["rows"].get((role, lvl), []), owner_only) for lvl in levels):
                    return False
        return True

    def _clear_only_plan(self, f: Any, doctype: str, role_name: str) -> dict[str, Any]:
        """A plan that sets every rule row of `role_name` on `doctype` to zero and changes nothing else (no field moves, no
        other role's row); the shape `_plan_rules` gives a revoke that finds no free level."""
        rows = self._rule_rows(f, doctype)
        managed = [r for r in rows if r["role"].startswith(ENGINE_NAME_PREFIX)]
        by_key: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for r in managed:
            by_key.setdefault((r["role"], r["permlevel"]), []).append(r)
        return {"doctype": doctype, "custom": bool(rows), "target": {}, "rows": by_key,
                "clear": [r for r in managed if r["role"] == role_name], "setters": []}

    def _clean_after_revoke(self, f: Any, name: str, doctypes: list[str], *, revoking: bool) -> None:
        """ERP-008 S4 fix round 1 (M1 of the RULES 42 read; ADR-0191 decision 4): the second transaction after a revoke
        that committed. It lays the fields of `doctypes` out again without the role (as the one-transaction write did),
        cleans the automatic roles, reads both back and commits. A failure rolls it back, clears the cached rules of
        every type it touched or began to touch, and is logged with a fixed marker; the revoke stands and the step goes
        on (the apply answers `applied`: the step's own change is complete, the clean-up is not a step of the artifact).
        Until a later role write or provisioning run cleans the automatic roles, they keep only what they held
        before; the fields of the lost types stay on their levels (hidden from more roles than needed, never from fewer)
        until a later write of a role that reads that type lays it out again. A rollback that itself fails raises: the
        clean-up's writes are never left open in a shared session behind a success."""
        plans: list[dict[str, Any]] = []
        stripped: set[str] = set()
        try:
            plans = [self._plan_rules(f, dt, name, None, revoking=revoking) for dt in doctypes]
            for plan in plans:
                self._write_rules(f, plan)
            self._strip_automatic_roles(f, stripped)
            self._verify_rules(f, name, plans)
            if hasattr(f.db, "commit"):
                f.db.commit()
        except Exception as exc:
            if hasattr(f.db, "rollback"):
                f.db.rollback()
            for dt in sorted({*doctypes, *stripped}):  # each type on its own, best effort
                try:
                    self._clear_doctype_caches(f, {dt})
                except Exception:
                    pass
            reason = exc.details.get("reasonCode") if isinstance(exc, FrappeBackendError) else None
            _LOGGER.error("automatic_role_cleanup_failed: tenant=%s site=%s role=%s reason=%s; the revoke stands, the "
                          "clean-up after it was rolled back and runs again at the next role write or provisioning run",
                          *self._log_site(f), name, reason or type(exc).__name__)
            return
        try:
            self._clear_doctype_caches(f, {*doctypes, *stripped})
        except Exception as exc:  # committed: a cached rule left is one the role or the automatic roles held before
            _LOGGER.error("automatic_role_cleanup_failed: tenant=%s site=%s role=%s reason=%s; the clean-up after the "
                          "revoke committed, a cache clear failed, and a later run finds nothing to clean and does not "
                          "clear it again", *self._log_site(f), name, type(exc).__name__)

    def _log_site(self, f: Any) -> tuple[Any, Any]:
        """(tenant id, site name) of the bound engine session, for an error line; None where it cannot be read."""
        site = self._safe_attr(f, "local", "site")
        try:
            return self.site_resolver.tenant_of(site), site
        except Exception:
            return None, site

    @staticmethod
    def _verify_rules(f: Any, name: str, plans: list[dict[str, Any]]) -> None:
        """ERP-008 S2 (ADR-0039 items 23 and 24): read back, before the commit, every managed rule row on every type the
        plans touch, row by row (never merged), and every field level they set. A planned (role, level) holds one row
        with exactly the planned flags and `if_owner`, and any other row of it is all zero (the writer zeroes, never
        deletes, a second row); a row the plan cleared, a row that was not there when it planned, and any other row of
        this role are all zero; a managed row the plan left alone (another role's own grant) is not judged. Each field
        the plan moves has its level setter at the planned level. A difference raises, and the caller rolls back.
        The columns are the pinned engine's (`RULE_FLAGS`; B1 of review 6567903311 on #1207)."""
        keys = (*RULE_FLAGS, "if_owner")
        bad = FrappeBackendError("postcondition_failed", {"reasonCode": "rule_readback"}, stage="execute")
        for plan in plans:
            known = {r["name"] for rows in plan["rows"].values() for r in rows}
            cleared = {r["name"] for r in plan["clear"]}
            found: dict[tuple[str, int], list[dict[str, int]]] = {}
            for row in f.get_all("Custom DocPerm", filters={"parent": plan["doctype"]},
                                 fields=["name", "role", "permlevel", *keys]):
                role = str(row.get("role") or "")
                if not role.startswith(ENGINE_NAME_PREFIX):
                    continue
                key, flags = (role, int(row.get("permlevel") or 0)), {k: int(row.get(k) or 0) for k in keys}
                if key in plan["target"]:
                    found.setdefault(key, []).append(flags)
                elif (role == name or row.get("name") in cleared or row.get("name") not in known) and any(flags.values()):
                    raise bad
            for key, values in plan["target"].items():
                want = {k: int(values.get(k, 0) or 0) for k in keys}
                rows = found.get(key, [])
                live = [r for r in rows if any(r.values())]
                if live != ([want] if any(want.values()) else []):
                    raise bad
            if plan["setters"]:
                held: dict[str, set[str]] = {}
                for r in f.get_all("Property Setter", filters={"doc_type": plan["doctype"], "property": "permlevel"},
                                   fields=["field_name", "value"]):
                    held.setdefault(str(r.get("field_name")), set()).add(str(r.get("value")))
                if any(held.get(fn) != {str(level)} for fn, level in plan["setters"]):
                    raise bad

    def _roll_back_rules(self, f: Any, plans: list[dict[str, Any]], stripped: set[str] | None = None) -> None:
        """ERP-008 S2 (L2 of review 6567858383): a failed role write rolls back, then clears the cached rules of every
        type it touched, so a rule read during the write is not kept. Best effort: the write's own error is raised.
        ERP-008 S4: the types the automatic-role clean-up wrote (or began to write) are cleared too, on their own."""
        if hasattr(f.db, "rollback"):
            try:
                f.db.rollback()
            except Exception:
                pass
        try:
            self._clear_rule_caches(f, plans)
        except Exception:
            pass
        try:
            self._clear_doctype_caches(f, stripped or set())
        except Exception:
            pass

    @staticmethod
    def _clear_rule_caches(f: Any, plans: list[dict[str, Any]]) -> None:
        """RM-010, DENY-26: after the commit the engine's cached rules of every touched type are cleared again, so a
        call that cached them during the write does not keep a wider rule. Each type on its own (#1207 review Low 1):
        one failed clear skips none of the others, and the first failure is raised at the end."""
        FrappeRuntimeBackend._clear_doctype_caches(f, {plan["doctype"] for plan in plans})

    @staticmethod
    def _clear_doctype_caches(f: Any, doctypes: set[str]) -> None:
        """Each type on its own: one failed clear skips none of the others; the first failure is raised at the end."""
        if not hasattr(f, "clear_cache"):
            return
        failed: Exception | None = None
        for doctype in sorted(doctypes):
            try:
                f.clear_cache(doctype=doctype)
            except Exception as exc:  # noqa: BLE001 - raised below
                failed = failed or exc
        if failed is not None:
            raise failed

    @staticmethod
    def _automatic_excess(f: Any) -> list[dict[str, Any]]:
        """ERP-008 S4 (ADR-0039 items 1 and 15): every rule a built-in or automatic role holds in force on the site with
        a right the reviewed list does not give it. In force: the custom rules of a type that has any, else its
        standard ones (the engine reads standard rules only while a type has no custom rule)."""
        out = []
        for role in AUTOMATIC_ROLES:
            for table in ("Custom DocPerm", "DocPerm"):
                for r in f.get_all(table, filters={"role": role}, fields=["name", "parent", "permlevel", *AUTOMATIC_FLAGS]):
                    parent, level = str(r.get("parent")), int(r.get("permlevel") or 0)
                    if table == "DocPerm" and f.db.exists("Custom DocPerm", {"parent": parent}):
                        continue
                    held = {k for k in AUTOMATIC_FLAGS if int(r.get(k) or 0)}
                    excess = held - allowed_rights(ALLOWLIST, parent, role, level)
                    if excess:
                        out.append({"table": table, "name": r.get("name"), "parent": parent, "excess": sorted(excess)})
        return out

    def _strip_automatic_roles(self, f: Any, written: set[str] | None = None) -> set[str]:
        """ERP-008 S4 (ADR-0191, amending ADR-0051 item 3): take away every right a built-in or automatic role holds
        outside the reviewed list, on every type of the site, then read the whole site back. It only takes away: a
        type with standard rules only gets them copied first (the engine's own `setup_custom_perms`, which keeps every
        other role's rules), then the extra flags of the automatic roles' custom rows go to 0 (rows are kept, so no type
        falls back to its standard rules and no level is freed). A list that does not pass its own checks, an unknown
        rule column, or a read-back that still finds a right off the list raises before the caller commits; any failure
        rolls back first (fix round 1, L5). A second run finds nothing and writes nothing. Returns the types it wrote;
        a caller's `written` set gets each type before its write starts, so a failure part way still names it."""
        written = set() if written is None else written
        try:
            if entry_refusals(ALLOWLIST, frozenset(AUTOMATIC_FLAGS)):
                raise FrappeBackendError("postcondition_failed", {"reasonCode": "automatic_role_allowlist"}, stage="execute")
            columns = getattr(f.db, "get_table_columns", None)
            if callable(columns) and any(set(columns(t)) - _RULE_COLUMNS for t in ("DocPerm", "Custom DocPerm")):
                raise FrappeBackendError("postcondition_failed", {"reasonCode": "automatic_role_readback"}, stage="execute")
            for parent in sorted({r["parent"] for r in self._automatic_excess(f) if r["table"] == "DocPerm"}):
                written.add(parent)
                self._copy_standard_rules(f, parent)
            for r in self._automatic_excess(f):
                if r["table"] != "Custom DocPerm":
                    break  # the copy did not happen: the read-back below refuses
                written.add(r["parent"])
                doc = f.get_doc("Custom DocPerm", r["name"])
                doc.update(dict.fromkeys(r["excess"], 0))
                doc.save(ignore_permissions=True)
            if self._automatic_excess(f):
                raise FrappeBackendError("postcondition_failed", {"reasonCode": "automatic_role_readback"}, stage="execute")
        except Exception:
            # Any failure rolls back here (fix round 1, L5), also on provisioning, which has no rollback of its own: a
            # half-made copy is never left in an open transaction that a shared session may commit later.
            if hasattr(f.db, "rollback"):
                f.db.rollback()
            raise
        return written

    def role_gives_first_read(self, tenant_id: str, role_id: Any, defn: Any, fields: set[tuple[str, str]]) -> bool:
        """Fix round 1 (M1 of the RULES 42 review on #1118), read only, at plan: True when writing the role `defn` would
        give the role a read of one of `fields` ((entity, field) pairs, none of a child entity) that its rules on the
        engine do not give today. What a role reads depends on the engine as well as on its definition: a hidden field
        that had no place on the type withholds the grant until the field is added, so an unchanged definition can open
        the field when written again. Planned as `_upsert_role` would write it (`_role_grants`, `_plan_rules`): read on
        the field's level after the write, and no read on its level now. It reads the engine as it is now: the engine
        adapter leaves out of `defn` what an earlier step of the same plan adds (fix round 2, `_gives_first_read`). A
        refusal the write would meet as well (a type that is protected or missing, a conflict, too many levels) is True:
        the step is refused at plan, fail closed. A retryable answer and any other error are raised, never False (fix
        round 2, Low 5): the engine adapter answers `engine_unavailable`."""
        try:
            with self._site_session(tenant_id) as (f, _):
                name = engine_role_name(role_id)
                grants = self._role_grants(f, defn if isinstance(defn, dict) else {})
                for entity, field in sorted(fields):
                    doctype = self._grant_doctype(f, entity)
                    if doctype not in grants:
                        continue  # withheld, or no grant on this type: nothing read after the write either
                    plan = self._plan_rules(f, doctype, name, grants[doctype])
                    meta = f.get_meta(doctype)
                    names = {d.fieldname for d in meta.fields if getattr(d, "fieldname", None)} & {
                        field, CONTRACT_NATIVE_FIELDS.get((entity, field)), _sanitize_custom_fieldname(field)}
                    setters = dict(plan["setters"])
                    for fn in names:
                        now = int(getattr(meta.get_field(fn), "permlevel", 0) or 0)
                        after = int(setters.get(fn, now))
                        reads_now = any(r["read"] for r in plan["rows"].get((name, now), []))
                        if plan["target"].get((name, after), {}).get("read") and not reads_now:
                            return True
                return False
        except FrappeBackendError as exc:
            if exc.code in _RETRY_CODES:
                raise
            return True

    def can_grant_own_doctype(self, tenant_id: str, entity: str) -> bool:
        """Plan-time check: True only when an unmapped entity's derived doctype is adapter-owned or not yet created."""
        if is_protected_entity(entity) or entity in ENTITY_TO_DOCTYPE:
            return False
        doctype = entity_to_doctype(entity)
        if not _SAFE_SQL_IDENT_RE.fullmatch(doctype):
            return False
        with self._site_session(tenant_id) as (f, _):
            row = f.db.get_value("DocType", doctype, ["name", "custom", "module"])
            if row:
                return str(row[0]) == doctype and int(row[1] or 0) == 1 and row[2] == ADAPTER_DOCTYPE_MODULE
            if getattr(f.db, "table_exists", None) and f.db.table_exists(doctype):
                return False
            return True

    def _role_grants(self, f: Any, defn: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """ADR-0051 grant table: {doctype: {"flags", "hidden"}} for one Blueprint role; refuses or withholds, never widens."""
        scope = defn.get("scope").get("type") if isinstance(defn.get("scope"), dict) else None
        if scope == "assigned_records":
            raise self._refuse("unsupported_value_type")
        perms = defn.get("permissions") or []
        if not isinstance(perms, list) or not all(isinstance(p, dict) for p in perms):
            raise self._refuse("unsupported_value_type")
        resolved: dict[str, dict[str, Any]] = {}
        for p in perms:
            entity, actions = p.get("entity"), p.get("actions")
            if not isinstance(entity, str):
                raise self._refuse("unsupported_value_type")
            # ERP-008 S2, DENY-08: an action outside the action table (a future enum value) refuses, never dropped
            if not isinstance(actions, list) or not all(isinstance(a, str) and a in BLUEPRINT_ACTIONS for a in actions):
                raise self._refuse("unsupported_value_type")
            doctype = self._grant_doctype(f, entity)
            if doctype in resolved:
                raise self._refuse("definition_conflict")
            resolved[doctype] = p
        if scope not in ("company", "own_records"):
            return {}  # branch, warehouse, department: withheld until record scoping on holders exists (ADR-0051)
        metas = {doctype: f.get_meta(doctype) for doctype in resolved}
        for doctype, p in list(resolved.items()):
            # N4 of #1118: a hide the engine adapter added for a quarantined field with a rule (`_quarantinedHides`,
            # `_engine_role_step`) is dropped when the type no longer holds the field in any form: there is nothing to read,
            # and an unplaced hide would withhold the whole grant for good. A hide the Blueprint wrote is never dropped.
            soft = p.get("_quarantinedHides")
            if isinstance(soft, list) and soft and isinstance(p.get("hiddenFields"), list):
                names = {getattr(d, "fieldname", None) for d in metas[doctype].fields}
                gone = {str(h) for h in soft if (p["entity"], str(h)) not in CONTRACT_NATIVE_FIELDS
                        and str(h) not in names and _sanitize_custom_fieldname(str(h)) not in names}
                if gone:
                    resolved[doctype] = {**p, "hiddenFields": [h for h in p["hiddenFields"] if str(h) not in gone]}
        # BPL-068: the engine judges a child row on its parent's rules, never the child type's own (frappe 15.126.0
        # Document.get_permissions and has_child_permission), so a child grant cannot be enforced as written and
        # nothing hidden on a child can be hidden from a role that reads the parent. Fail closed: a grant on a table
        # type, and a hidden field held in a parent's table field (with every type nested under the child it holds),
        # taint that child type; the role then gets no rules on it and no grant on any granted type that embeds it,
        # directly or nested (parent read included). Withheld like an unresolved hidden field (ADR-0051 item 3, child
        # entities bullet). An embedded child type the site does not hold cannot be judged: the step is refused.
        embedded: dict[str, dict[str, Any]] = {}
        for doctype in resolved:
            children = self._embedded_children(f, doctype, metas[doctype])
            if children is None:
                raise self._refuse("subject_missing")
            embedded[doctype] = children
        tainted: set[str] = set()
        for doctype, p in resolved.items():
            meta = metas[doctype]
            if int(getattr(meta, "istable", 0) or 0):
                tainted.add(doctype)
                continue
            for held in self._hidden_tables(meta, p["entity"], p.get("hiddenFields") or []):
                nested = self._embedded_children(f, held, f.get_meta(held))
                if nested is None:
                    raise self._refuse("subject_missing")
                tainted |= {held, *nested}
        grants: dict[str, dict[str, Any]] = {}
        for doctype, p in resolved.items():
            meta = metas[doctype]
            if doctype in tainted or embedded[doctype].keys() & tainted:
                continue  # a child type, or a parent of a child whose fields this role cannot be kept from: withhold
            fieldnames = {getattr(d, "fieldname", None) for d in meta.fields}
            hidden = self._hidden_fields(meta, fieldnames, p["entity"], p.get("hiddenFields") or [])
            if hidden is None:
                continue  # a hidden field that cannot be masked where its data lives: withhold the grant
            flags = rule_flags(
                p.get("actions"),
                masked=bool(p.get("hiddenFields") or p.get("readOnlyFields")),
                submittable=bool(int(getattr(meta, "is_submittable", 0) or 0)),
                scope=scope,
            )
            if flags:
                grants[doctype] = {"flags": {**flags, "if_owner": int(scope == "own_records")}, "hidden": hidden}
        return grants

    @staticmethod
    def _hidden_fields(meta: Any, fieldnames: set[Any], entity: str, hidden_fields: list[Any]) -> list[str] | None:
        """Engine fields the adapter lays out on permission levels for a grant's hiddenFields; None withholds the grant.

        Fail closed: a hidden Blueprint field is masked on EVERY engine field that can hold its data, or the grant is
        withheld. The representations are the contract's native field (CONTRACT_NATIVE_FIELDS: cost_price is
        valuation_rate), a native field of the Blueprint's own name (customer_name, the contract's same-name mapping),
        and the custom twin entity.add or field.add materialised (custom_<id>). The adapter never moves a native field,
        so each native one must already sit above level 0 (tenant provisioning puts valuation_rate on level 1); one the
        contract keeps on another record (None) or does not find on the type cannot be masked here. The custom twin, when
        it exists, is laid out on a protected level. A field with no representation at all cannot be masked either."""
        layout: set[str] = set()
        for h in hidden_fields:
            hid = str(h)
            natives = {hid} & fieldnames
            if (entity, hid) in CONTRACT_NATIVE_FIELDS:
                contract = CONTRACT_NATIVE_FIELDS[(entity, hid)]
                if contract is None or contract not in fieldnames:
                    return None
                natives.add(contract)
            if any(int(getattr(meta.get_field(n), "permlevel", 0) or 0) < 1 for n in natives):
                return None
            custom = _sanitize_custom_fieldname(hid)
            if custom in fieldnames:
                layout.add(custom)
            elif not natives:
                return None
        return sorted(layout)

    @staticmethod
    def _embedded_children(f: Any, doctype: str, meta: Any) -> dict[str, Any] | None:
        """{child type: meta} for every type `doctype` embeds through table fields, directly or nested (P -> C -> G).

        Each type is read once and never counts as its own child, so a cycle ends (BPL-068). Meta merges custom fields
        and setters. None when an embedded child type has no table on the site: its fields cannot be read, so the
        callers fail closed (the same existence probe as `_grant_doctype`)."""
        found: dict[str, Any] = {}
        todo = [meta]
        while todo:
            for d in todo.pop().fields:
                child = str(getattr(d, "options", None) or "") if getattr(d, "fieldtype", None) in _TABLE_FIELDTYPES else ""
                if not child or child == doctype or child in found:
                    continue
                exists = f.db.table_exists(child) if hasattr(f.db, "table_exists") else f.db.exists("DocType", child)
                if not exists:
                    return None
                found[child] = f.get_meta(child)
                todo.append(found[child])
        return found

    @staticmethod
    def _hidden_tables(meta: Any, entity: str, hidden_fields: list[Any]) -> set[str]:
        """Child types held by a table field that any representation of a hidden field resolves to (BPL-068)."""
        out: set[str] = set()
        for h in hidden_fields:
            hid = str(h)
            for name in {hid, CONTRACT_NATIVE_FIELDS.get((entity, hid)), _sanitize_custom_fieldname(hid)}:
                d = meta.get_field(name) if name else None
                if d is not None and getattr(d, "fieldtype", None) in _TABLE_FIELDTYPES and getattr(d, "options", None):
                    out.add(str(d.options))
        return out

    def _grant_doctype(self, f: Any, entity: str) -> str:
        """Allowlist (ADR-0051 item 3): the reviewed mapping minus protected entities, or a document type the adapter
        created for an unmapped entity (custom=1 in the adapter's module, stored under exactly that name)."""
        if is_protected_entity(entity):
            raise self._refuse("protected_subject")
        reviewed = reviewed_grant_doctype(entity)
        if reviewed is not None:
            exists = f.db.table_exists(reviewed) if hasattr(f.db, "table_exists") else f.db.exists("DocType", reviewed)
            if not exists:
                raise self._refuse("subject_missing")
            return reviewed
        doctype = entity_to_doctype(entity)
        if entity in ENTITY_TO_DOCTYPE or not _SAFE_SQL_IDENT_RE.fullmatch(doctype):
            raise self._refuse("protected_subject")
        row = f.db.get_value("DocType", doctype, ["name", "custom", "module"])  # a failed read raises
        if not row or str(row[0]) != doctype or int(row[1] or 0) != 1 or row[2] != ADAPTER_DOCTYPE_MODULE:
            raise self._refuse("protected_subject")
        return doctype

    @staticmethod
    def _rule_doctypes(f: Any, role_name: str) -> set[str]:
        return {str(r.get("parent")) for r in f.get_all("Custom DocPerm", filters={"role": role_name}, fields=["parent"])}

    @staticmethod
    def _rule_rows(f: Any, doctype: str) -> list[dict[str, Any]]:
        rows = []
        for r in f.get_all("Custom DocPerm", filters={"parent": doctype}, fields=["name"]):
            d = f.get_doc("Custom DocPerm", r.get("name"))
            rows.append({
                "name": r.get("name"),
                "role": str(getattr(d, "role", "") or ""),
                "permlevel": int(getattr(d, "permlevel", 0) or 0),
                **{k: int(getattr(d, k, 0) or 0) for k in (*RULE_FLAGS, "if_owner")},
            })
        return rows

    def _plan_rules(
        self,
        f: Any,
        doctype: str,
        role_name: str,
        grant: dict[str, Any] | None,
        *,
        revoking: bool = False,
    ) -> dict[str, Any]:
        """Target rules and field levels on one document type after this role's change (ADR-0039 item 3).

        Other managed roles' field visibility is read back from their rules, so the result does not depend on the
        order roles are applied in. Fields are grouped by the set of reading managed roles that hide them; each
        group keeps the level it holds or takes the lowest free one. A level holding a field the adapter did not
        place, or a rule of a role it does not own, is never used."""
        rows = self._rule_rows(f, doctype)
        foreign = [r["permlevel"] for r in rows if not r["role"].startswith(ENGINE_NAME_PREFIX)]
        if not rows:
            foreign = [int(r.get("permlevel") or 0) for r in f.get_all("DocPerm", filters={"parent": doctype}, fields=["permlevel"])]
        managed = [r for r in rows if r["role"].startswith(ENGINE_NAME_PREFIX)]
        meta = f.get_meta(doctype)
        level_of = {d.fieldname: int(getattr(d, "permlevel", 0) or 0) for d in meta.fields if getattr(d, "fieldname", None)}
        # BPL-068: the engine reads an embedded child's fields, nested ones included, on this type's levels, so a level
        # any of them sits on is never laid out or granted here (whoever reads it on this type would read that child
        # field). A missing embedded child type cannot be read: grant and upsert paths refuse; revocation reserves every
        # level, so it clears the role's own rules and lays nothing out (like drift, below).
        children = self._embedded_children(f, doctype, meta)
        if children is None and not revoking:
            raise self._refuse("subject_missing")
        child_levels = set(range(1, MAX_PERMLEVEL + 1)) if children is None else {
            lvl
            for child_meta in children.values()
            for d in child_meta.fields
            if (lvl := int(getattr(d, "permlevel", 0) or 0)) >= 1
        }
        ours = {r["permlevel"] for r in managed if r["permlevel"] >= 1}
        reading = {r["role"]: (r["write"], r["if_owner"]) for r in managed if r["permlevel"] == 0 and r["read"] and r["role"] != role_name}
        if grant:
            reading[role_name] = (grant["flags"]["write"], grant["flags"]["if_owner"])
        reads_at = {(r["role"], r["permlevel"]) for r in managed if r["read"]}
        hidden = set(grant["hidden"]) if grant else set()
        # Only fields the adapter placed may sit on a level it owns: a custom_ field it moved with a level setter.
        # Any other field (or foreign role rule) on an owned level is drift and is never adopted or moved: grant and
        # upsert paths refuse (fail closed), while revocation proceeds without touching the foreign field.
        placed = {
            (str(r.get("field_name")), int(str(r.get("value"))))
            for r in f.get_all(
                "Property Setter",
                filters={"doc_type": doctype, "property": "permlevel"},
                fields=["field_name", "value"],
            )
            if r.get("value") is not None and str(r.get("value")).isdigit()
        }
        adapter_placed = {fn for fn, lvl in level_of.items() if fn.startswith("custom_") and (fn, lvl) in placed}
        drifted = {lvl for lvl in foreign if lvl in ours} | {
            lvl for fn, lvl in level_of.items() if lvl in ours and fn not in adapter_placed
        }
        if drifted and not revoking:
            raise self._refuse("protected_subject")
        layout = {fn for fn, lvl in level_of.items() if lvl in ours and fn in adapter_placed} | {
            fn for fn in hidden if level_of[fn] in ours | {0}
        }
        reserved = (
            {lvl for fn, lvl in level_of.items() if lvl >= 1 and fn not in layout}
            | {lvl for lvl in foreign if lvl >= 1}
            | drifted
            | child_levels
        )
        sig = {}
        for fn in layout:
            lvl = level_of[fn]
            hiders = {y for y in reading if y != role_name and lvl >= 1 and (y, lvl) not in reads_at}
            sig[fn] = tuple(sorted(hiders | ({role_name} if fn in hidden else set())))
        level_for: dict[tuple[str, ...], int] = {}
        groups = sorted({s for s in sig.values() if s})
        for s in groups:
            held = sorted(
                {level_of[fn] for fn in layout if sig[fn] == s and level_of[fn] in ours}
                - set(level_for.values())
                - reserved
            )
            if held:
                level_for[s] = held[0]
        for s in groups:
            if s not in level_for:
                free = [lvl for lvl in range(1, MAX_PERMLEVEL + 1) if lvl not in reserved and lvl not in level_for.values()]
                if not free:
                    if revoking:
                        by_key_only: dict[tuple[str, int], list[dict[str, Any]]] = {}
                        for r in managed:
                            by_key_only.setdefault((r["role"], r["permlevel"]), []).append(r)
                        return {
                            "doctype": doctype,
                            "custom": bool(rows),
                            "target": {},
                            "rows": by_key_only,
                            "clear": [r for r in managed if r["role"] == role_name],
                            "setters": [],
                        }
                    raise FrappeBackendError("limit_exceeded", {"limit": "permission_levels"}, stage="execute", side_effect_free=True)
                level_for[s] = free[0]
        target: dict[tuple[str, int], dict[str, int]] = {}
        if grant:
            target[(role_name, 0)] = dict(grant["flags"])
        for s, lvl in level_for.items():
            for y, (write, if_owner) in reading.items():
                read = int(y not in s)
                target[(y, lvl)] = {**_ZERO_RULE, "read": read, "write": int(read and write), "if_owner": if_owner}
        by_key: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for r in managed:
            by_key.setdefault((r["role"], r["permlevel"]), []).append(r)
        clear = [r for key, rs in by_key.items() for i, r in enumerate(rs)
                 if key not in target and (key[0] == role_name or key[1] >= 1) or key in target and i > 0]
        setters = sorted((fn, level_for.get(sig[fn], 0)) for fn in layout if level_for.get(sig[fn], 0) != level_of[fn])
        return {"doctype": doctype, "custom": bool(rows), "target": target, "rows": by_key, "clear": clear, "setters": setters}

    @staticmethod
    def _set_rule(f: Any, row: dict[str, Any], values: dict[str, int]) -> None:
        if any(int(row.get(k) or 0) != v for k, v in values.items()):
            doc = f.get_doc("Custom DocPerm", row["name"])
            doc.update(values)
            doc.save(ignore_permissions=True)

    @staticmethod
    def _copy_standard_rules(f: Any, doctype: str) -> None:
        """The engine ignores standard rules once a custom rule exists, so copy them first, through its own API."""
        perms_api = getattr(f, "permissions", None)
        if perms_api is None and getattr(f, "__name__", None) == "frappe":
            import importlib

            perms_api = importlib.import_module("frappe.permissions")
        if perms_api is not None:
            perms_api.setup_custom_perms(doctype)
        else:  # a runtime without that API (the offline simulator): the same copy, row by row
            for r in f.get_all("DocPerm", filters={"parent": doctype}, fields=["name"]):
                d = f.get_doc("DocPerm", r.get("name"))
                f.get_doc({"doctype": "Custom DocPerm", "parent": doctype, "parenttype": "DocType", "parentfield": "permissions",
                           "role": getattr(d, "role", None), "permlevel": int(getattr(d, "permlevel", 0) or 0),
                           **{k: int(getattr(d, k, 0) or 0) for k in (*RULE_FLAGS, "if_owner")}}).insert(ignore_permissions=True)

    def _write_rules(self, f: Any, plan: dict[str, Any]) -> None:
        """Apply a _plan_rules result: narrow first, then move fields, then write the target rules."""
        doctype = plan["doctype"]
        if not (plan["target"] or plan["clear"] or plan["setters"]):
            return
        if not plan["custom"]:
            self._copy_standard_rules(f, doctype)
        for row in plan["clear"]:
            self._set_rule(f, row, _ZERO_RULE)
        for fieldname, level in plan["setters"]:
            f.make_property_setter({"doctype": doctype, "fieldname": fieldname, "property": "permlevel", "value": level, "property_type": "Int"})
        for (role_name, level), values in sorted(plan["target"].items()):
            existing = plan["rows"].get((role_name, level))
            if existing:
                self._set_rule(f, existing[0], values)
            else:
                f.get_doc({"doctype": "Custom DocPerm", "parent": doctype, "parenttype": "DocType", "parentfield": "permissions",
                           "role": role_name, "permlevel": level, **values}).insert(ignore_permissions=True)
        if hasattr(f, "clear_cache"):
            f.clear_cache(doctype=doctype)

    # ------------------------------------------------------------------ shadow users
    def check_role_grants(self, tenant_id: str, grants: dict[str, list[Any]]) -> None:
        """ERP-008 S2 (review 6567356399 on #1203): before a member sync writes anything, every entity a held role grants
        passes the allowlist a role write passes (`_grant_doctype`, ADR-0051 item 3). The scope planner says "no place
        limit" also for an applied id such as `company` or `employee`, which the allowlist refuses unless this adapter
        made that type. A refusal changes no member; a failed read fails closed."""
        with self._site_session(tenant_id) as (f, _):
            for role_id in sorted(grants):
                for entity in grants[role_id]:
                    try:
                        if not isinstance(entity, str):
                            raise self._refuse("unsupported_value_type")
                        self._grant_doctype(f, entity)
                    except FrappeBackendError as exc:
                        reason = exc.details.get("reasonCode", exc.code)
                        raise FrappeBackendError("invalid_request", {"fields": ["/members/roleIds"], "reasonCode": reason},
                                                 side_effect_free=True) from None

    def sync_members(
        self,
        tenant_id: str,
        members_input: list[dict[str, Any]],
        mode: str,
        listed_members: dict[str, dict[str, Any]],
    ) -> None:
        """Sync non-PII shadow Users in Frappe without passwords, API keys, or welcome emails."""
        with self._site_session(tenant_id) as (f, site_name):
            # Sync shadow Users for every listed member (and disabled ones in full mode)
            target_refs = set(m["memberRef"] for m in members_input)
            if mode == "full":
                target_refs |= set(listed_members.keys())

            # SEC-022 (ADR-0051): every role must be an enabled adapter-owned role held under exactly its managed
            # name; anything else changes no member (unknown_role). sync_members never creates a role.
            # ERP-008 S2 (RM-007, DENY-12): a user is enabled only while the member is active and holds a role; a user
            # left disabled holds no engine role at all, so a stale role of a removed or paused member is neither kept
            # nor resolved here (a member the call does not list can no longer block a full sync with `unknown_role`; a
            # listed member's roleIds are still held to the configuration before this, contract 5.9).
            def holds(rec: dict[str, Any]) -> bool:
                return rec.get("status") == "active" and bool(rec.get("roleIds"))

            engine_roles: dict[str, str] = {}
            for ref in sorted(target_refs):
                rec = listed_members.get(ref) or {}
                for r in rec.get("roleIds", []) if holds(rec) else []:
                    try:
                        name, disabled = self._managed_role(f, r)
                    except FrappeBackendError:
                        disabled = None
                    if disabled != 0:
                        raise FrappeBackendError("unknown_role", {"fields": ["/members/roleIds"]}, side_effect_free=True)
                    engine_roles[r] = name

            # BPL-033 (Eldon's change 4 on #917): one transaction for every User; an engine error on any of them rolls
            # back the ones written before it and re-raises, as `execute_step` does, so no member is left half synced.
            written: list[str] = []
            try:
                # ERP-008 S2 (#1207): a `full` call also reaches every shadow user the store does not know (contract 5.9:
                # "`full` mode disables every shadow user not listed"). Such a user is left when the engine kept a write
                # whose store write was lost (the store's own commit failed, or the worker stopped, after the engine
                # commit). It is read in one query, inside this site session and the store's transaction and site row
                # lock (`_op_sync_members`), before anything is written; a failed read fails the call with nothing
                # written. Each one that is enabled or holds a role is disabled with no role; every one is cleared from
                # the cache after the commit (so a retry after a failed clear clears it again), and is in `written`, so
                # the failure paths below treat it as any user this call wrote. A `delta` call touches none of them.
                left_out: list[tuple[str, bool]] = []
                able = 0  # left-out users that were enabled, so could act: counted in one log line once switched off
                if mode == "full":
                    known = {shadow_user_email(ref) for ref in target_refs if ref in listed_members}
                    found = [row for row in shadow_users_on_site(f.db) if row[0] not in known]
                    left_out = [(name, bool(enabled or roles)) for name, enabled, roles in found]
                    able = sum(1 for _name, enabled, _roles in found if enabled)
                for ref in sorted(target_refs):
                    rec = listed_members.get(ref)
                    if rec is None:
                        continue
                    email = shadow_user_email(ref)
                    label = shadow_user_label(ref)
                    enabled = int(holds(rec))
                    roles_payload = [{"role": engine_roles[r]} for r in rec.get("roleIds", [])] if enabled else []

                    if hasattr(f.db, "exists") and f.db.exists("User", email):
                        u_doc = f.get_doc("User", email)
                        u_doc.update(
                            {
                                "first_name": label,
                                "enabled": enabled,
                                "send_welcome_email": 0,
                                "user_type": "Website User",
                                "roles": roles_payload,
                            }
                        )
                        u_doc.save(ignore_permissions=True)
                    else:
                        u_doc = f.get_doc(
                            {
                                "doctype": "User",
                                "email": email,
                                "username": email.split("@", 1)[0],
                                "first_name": label,
                                "enabled": enabled,
                                "send_welcome_email": 0,
                                "user_type": "Website User",
                                "roles": roles_payload,
                            }
                        )
                        u_doc.insert(ignore_permissions=True)
                    written.append(email)
                for email, dirty in left_out:
                    if dirty:
                        u_doc = f.get_doc("User", email)
                        u_doc.update({"enabled": 0, "roles": []})
                        u_doc.save(ignore_permissions=True)
                    written.append(email)
            except Exception:
                if hasattr(f.db, "rollback"):
                    try:
                        f.db.rollback()
                    except Exception:
                        pass
                for email in written:  # L2 of review 6567858383: nothing read during the write is kept (best effort)
                    try:
                        f.clear_cache(email)
                    except Exception:
                        pass
                raise
            # Fix round 2 (the Medium of review round 2): the commit itself can raise after the database kept the rows
            # (the engine runs queued after-commit jobs inside `commit()`, and `User.on_update` queues one per saved
            # user). Any commit failure therefore takes the same path as a failed clear below. The rollback first drops
            # rows a commit that failed early did not keep, and the engine's rollback also drops the jobs still queued,
            # so the disabling commit does not meet them again.
            failed: Exception | None = None
            logged = False
            try:
                if hasattr(f.db, "commit"):
                    f.db.commit()
            except Exception as exc:  # noqa: BLE001 - raised below, after the disabling
                failed = exc
                if hasattr(f.db, "rollback"):
                    try:
                        f.db.rollback()
                    except Exception:
                        pass
            else:  # logged before the cache clears: a failed clear must not lose the line (a retry finds them off)
                logged = self._log_lost_switched_off(tenant_id, site_name, able)
            # RM-010, DENY-26: after the commit each written user's cached roles and rights are cleared (the engine's
            # `clear_cache(user)`, positional). Every user is tried; one failure skips none of the others.
            for email in written:
                try:
                    f.clear_cache(email)
                except Exception as exc:  # noqa: BLE001 - the first failure is raised below
                    failed = failed or exc
            if failed is not None:
                # M1 of review 6567858383 and of review 6567903311: a failed commit or clear fails the call, and the
                # caller's store then rolls back. So that no user this call wrote stays enabled without the store
                # knowing it (a new member would stay able to act until the next successful `full` call), every
                # written user is set disabled and committed before the error is raised. A plain UPDATE, because the engine's `set_value`
                # and a save both clear caches first (`clear_document_cache`, `User.on_update`), which is what just
                # failed. Act-as reads `enabled` from the database (`enabled_shadow_user`). The roles stay on these
                # disabled users until a later call writes them (the same call again brings every member back; a
                # `full` call that leaves one out takes its roles off). After a commit that failed before
                # keeping anything, this also switches off members who were right before (fail safe; the same call
                # brings them back). If this write or its commit fails as well (the database is gone), the users stay
                # as the database holds them: the first error is raised all the same.
                try:
                    for email in written:
                        f.db.sql("UPDATE `tabUser` SET `enabled` = 0 WHERE `name` = %s", (email,))
                    if hasattr(f.db, "commit"):
                        f.db.commit()
                    if not logged:  # the first commit raised: the switch-off is kept only now
                        self._log_lost_switched_off(tenant_id, site_name, able)
                except Exception:
                    if hasattr(f.db, "rollback"):
                        try:
                            f.db.rollback()
                        except Exception:
                            pass
                raise failed

    @staticmethod
    def _log_lost_switched_off(tenant_id: str, site_name: str, count: int) -> bool:
        """ERP-008 (#950 comment 8245445366, point 3): a `full` sync switched off `count` enabled shadow users the store
        does not hold (an engine write whose store write was lost). They are not counted under `disabled` in the answer,
        which counts only members the store knows; this line lets a person see afterwards that such accounts could act
        until now. Opaque ids only: the tenant id, the site and the number, never a user, member or e-mail. No line when
        there were none. Returns True once logged."""
        if count <= 0:
            return False
        _LOGGER.warning("lost_shadow_users_switched_off: tenant=%s site=%s count=%s; a full member sync switched off "
                        "enabled shadow users the member store does not hold", tenant_id, site_name, count)
        return True

    # ------------------------------------------------------------------ probes & T36 caller impersonation
    def data_probe(self, tenant_id: str, pointer: str, value: Any = None) -> Any:
        segs = [s.replace("~1", "/").replace("~0", "~") for s in pointer.split("/")[1:]]
        entity_id = segs[1] if segs[:1] == ["entities"] and len(segs) >= 2 else "entity"
        field_id = segs[3] if len(segs) >= 4 and segs[2] == "fields" else segs[-1]
        doctype = entity_to_doctype(entity_id)
        if not _SAFE_SQL_IDENT_RE.fullmatch(doctype):
            raise FrappeBackendError("invalid_request", stage="validate")
        col = _sanitize_custom_fieldname(field_id)
        table = f"tab{doctype}"

        with self._site_session(tenant_id) as (f, _):
            if value is not None:
                encoded = json.dumps(value)
                f.db.sql(
                    f"""
                    INSERT INTO `{table}` (`name`, `{col}`) VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE `{col}` = VALUES(`{col}`)
                    """,
                    ("default_row", encoded),
                )
                if hasattr(f.db, "commit"):
                    f.db.commit()
            rows = f.db.sql(f"SELECT `{col}` FROM `{table}` WHERE `name` = %s", ("default_row",))
            if not rows or rows[0][0] is None:
                return None
            raw = rows[0][0]
            try:
                return json.loads(raw)
            except Exception:
                return raw

    def auth_probe(self, tenant_id: str, member_ref: str) -> dict[str, Any]:
        email = shadow_user_email(member_ref)
        with self._site_session(tenant_id) as (f, _):
            if not (hasattr(f.db, "exists") and f.db.exists("User", email)):
                return {"exists": False, "canAuthenticate": False, "emailSent": False}

            has_password = False
            site_db = f.current_site_db() if hasattr(f, "current_site_db") else None
            if site_db is not None:
                has_password = email in site_db.auth_table
                email_sent = any(m.get("recipient") == email for m in site_db.email_queue)
            else:
                try:
                    pw_rows = f.db.sql(
                        "SELECT name FROM `__Auth` WHERE doctype = 'User' AND name = %s AND fieldname = 'password'",
                        (email,),
                    )
                    has_password = bool(pw_rows)
                except Exception:
                    has_password = False
                try:
                    eq_rows = f.db.sql("SELECT name FROM `tabEmail Queue` WHERE recipient = %s", (email,))
                    email_sent = bool(eq_rows)
                except Exception:
                    email_sent = False

            return {
                "exists": True,
                "canAuthenticate": bool(has_password),
                "emailSent": bool(email_sent),
            }

    def action_probe(self, tenant_id: str, member_ref: str) -> dict[str, Any]:
        email = shadow_user_email(member_ref)
        with self._site_session(tenant_id) as (f, _):
            if not (hasattr(f.db, "exists") and f.db.exists("User", email)):
                return {"allowed": False}
            enabled = f.db.get_value("User", email, "enabled")
            return {"allowed": bool(int(enabled or 0) == 1)}

    def resolve_frappe_user(self, tenant_id: str, caller: dict[str, Any] | None) -> str:
        """Validate T36 impersonation contract: resolve caller.onBehalfOf to an active tenant shadow User.

        Refuses missing callers, non-human agent principals on business actions, unknown users, or disabled
        users. Never falls back to Administrator or System Manager.
        """
        if not isinstance(caller, dict):
            raise FrappeBackendError("permission_denied", stage="authorize")
        who = caller.get("onBehalfOf")
        if not isinstance(who, dict) or who.get("kind") != "user" or not who.get("id"):
            raise FrappeBackendError("permission_denied", stage="authorize")

        member_ref = str(who["id"])
        shadow_user_email(member_ref)  # a malformed id fails here, before any site session, as before the helper
        with self._site_session(tenant_id) as (f, _):
            email = enabled_shadow_user(f.db, member_ref)
        if email is None:
            raise FrappeBackendError("permission_denied", stage="authorize")
        return email

    def _execute_as_caller(
        self,
        tenant_id: str,
        caller: dict[str, Any] | None,
        fn: Callable[[Any], Any],
    ) -> Any:
        """Run ``fn(frappe)`` inside tenant site with ``frappe.set_user`` bound to caller's real User (T36).

        Private: callers go through ChangeEngineAdapter.execute_action.
        """
        user_email = self.resolve_frappe_user(tenant_id, caller)
        with self._site_session(tenant_id) as (f, _):
            prev_user = getattr(getattr(f, "session", None), "user", None)
            try:
                f.set_user(user_email)
                return fn(f)
            except Exception as exc:
                perm_cls = getattr(f, "PermissionError", PermissionError)
                if isinstance(exc, (PermissionError, perm_cls)):
                    raise FrappeBackendError("permission_denied", stage="execute") from exc
                raise FrappeBackendError("engine_unavailable", stage="execute") from exc
            finally:
                if prev_user and hasattr(f, "set_user"):
                    try:
                        f.set_user(prev_user)
                    except Exception:
                        pass

    def reset_site(self, tenant_id: str | None = None) -> None:
        if self._frappe_factory is not None:
            f = self._frappe_factory()
            if hasattr(f, "sites"):
                if tenant_id is None:
                    f.sites.clear()
                    if hasattr(f, "destroy"):
                        f.destroy()
                else:
                    site_name = self.site_resolver.resolve(tenant_id)
                    f.sites.pop(site_name, None)


__all__ = [
    "COUNTRY_DEFAULTS",
    "FrappeBackendError",
    "FrappeRuntimeBackend",
    "FrappeSiteResolver",
    "enabled_shadow_user",
    "shadow_user_email",
    "shadow_user_label",
]
