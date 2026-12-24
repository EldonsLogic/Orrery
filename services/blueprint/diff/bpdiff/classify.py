"""Code-computed classification of one operation: stable code, impact, subject. No prose, no model.

Rules are documented in services/blueprint/diff/README.md and tested in tests/diff.
"""
from __future__ import annotations

import copy
from typing import Any

from .model import NOUN, ORDER_SIGNIFICANT, SPath, node_at, path_info, pointer, spath

IMPACTS = ("cosmetic", "config", "data_shape", "destructive", "compliance", "access", "branding")
_SEVERITY = ("destructive", "data_shape", "compliance", "access", "branding", "config", "cosmetic")

LABEL_KEYS = {"labels", "pluralLabels", "actionLabels", "city", "note", "reason", "description"}
ACCESS_KEYS = {"visibleToRoles", "allowedRoles", "hiddenFields", "readOnlyFields"}
COMPLIANCE_COMPANY = [("company", "country"), ("company", "vatNumber"), ("company", "crNumber"),
                      ("company", "locale", "currency"), ("company", "locale", "fiscalYear")]
# Module settings that move stock or ledger value, or decide who may be messaged (ADR-0079, DSC-022): reviewed as compliance, the strictest
# non-structural class. Ancestors match too, so replacing a whole module is compliance as well.
MODULE_COMPLIANCE = ([("modules", "manufacturing", k) for k in  # stock value and which materials move (#397 review)
                      ("warehouses", "bom", "operations", "materialTransfer", "batchFromWorkOrder", "subcontracting")]
                     + [("modules", "marketing", "consent"), ("modules", "marketing", "channels")])
# A segment decides who is messaged (#398 re-review): any change to it, other than its labels, is compliance.
SEGMENTS = ("modules", "marketing", "segments")
# Which external party receives data, in which direction, and which fields leave (#398 review M6, line-by-line
# item 43): an integration added or removed, its connector or direction changed, or any change to its mappings is
# reviewed as compliance (PDPL).
INTEGRATION_ROUTE = {spath("integrations"), spath("integrations/*"), spath("integrations/*/connector"),
                     spath("integrations/*/direction")}
INTEGRATION_MAPPINGS = spath("integrations/*/mappings")
META_COSMETIC = [("meta", "revision"), ("meta", "createdAt"), ("meta", "updatedAt")]
DESTRUCTIVE_NODES = {spath(p) for p in (
    "locations", "components", "entities", "workflows", "entities/*/relations", "entities/*/components",  # whole lists
    "locations/*", "components/*", "entities/*", "entities/*/fields/*", "entities/*/fields/*/options/*",
    "entities/*/relations/*", "entities/*/components/*", "workflows/*", "workflows/*/states/*",
    "modules/crm/pipeline/stages/*", "modules/crm/leadSources/*", "modules/crm/lostReasons/*",
    "modules/projects/taskStatuses/*", "modules/projects/views/*", "modules/projects/views/*/board/columns/*",
    "modules/projects/timesheets")}
# ADR-0079 (#395 review M2, #396 review H2): repointing what a module record is or which stage outcome it has, or
# switching timesheets off, orphans records.
# A task status remapped to another engine status moves every task in it (#396 round-2 review M2).
DESTRUCTIVE_CHANGES = {spath("modules/crm/pipeline/stages/*/kind"), spath("modules/projects/timesheets/enabled"),
                       spath("modules/projects/taskStatuses/*/engineStatus")}
# Billing hours through a sales invoice reaches the ledger (#396 review H2): any change is compliance.
BILLING_PATHS = [spath("modules/projects/timesheets/billable"), spath("modules/projects/timesheets/invoicingComponent")]
# Marketing email (BPL-066): the unsubscribe and footer blocks of a template variant, and whether a human approves
# the A/B winner send, are compliance; other template content is config. Only the op at or inside them matches.
EMAIL_COMPLIANCE = [spath("modules/marketing/emailTemplates/*/variants/*/unsubscribe"),
                    spath("modules/marketing/emailTemplates/*/variants/*/footer"),
                    spath("modules/marketing/abTests/*/winnerRule/release")]
# Adding or removing a whole template or variant brings or drops its unsubscribe and footer blocks (one op without
# values), and a whole new A/B test or winnerRule may carry release: preapproved_rule (BPL-066 review items 1 and 7):
# add, remove or replace of these nodes is compliance. Removing an A/B test stays config. The whole emailTemplates
# array (added, removed or replaced) and the first abTests array are covered too (#412 line-by-line item 32).
EMAIL_COMPLIANCE_NODES = {spath("modules/marketing/emailTemplates"), spath("modules/marketing/emailTemplates/*"),
                          spath("modules/marketing/emailTemplates/*/variants/*")}
EMAIL_COMPLIANCE_ADD = {spath("modules/marketing/emailTemplates"), spath("modules/marketing/abTests"),
                        spath("modules/marketing/abTests/*"), spath("modules/marketing/abTests/*/winnerRule")}
# bpdiff emits one op for a whole new block, with no values: adding or replacing `timesheets` may switch billing on
# (#396 round-2 review M1), so it takes the compliance path by path. Its removal stays destructive. The same holds
# for adding or replacing the whole projects module (#396 round-2 fix-check Low 3) and the whole `modules` object,
# which may carry projects with billing on (#396 line-by-line review item 39). Removing `modules` stays destructive.
COMPLIANCE_BLOCKS = {spath("modules/projects/timesheets"), spath("modules/projects"), spath("modules")}
DATA_FIELD_PROPS = {"type", "required", "unique", "precision", "min", "max", "maxLength", "target", "computed"}
SECTIONS = {"meta", "company", "compliance", "i18n", "branding"}
STEPS = spath("approvals/*/steps")
LABEL_FIELD = {"branding": "displayName", "company": "legalName", "glossary_term": "translations",
               "transition": "actionLabels"}


def _starts(sp: SPath, prefix: tuple) -> bool:
    return sp[:len(prefix)] == prefix


def _related(sp: SPath, prefix: tuple) -> bool:
    """sp is inside prefix, or is an ancestor of it (an op that replaces a whole parent)."""
    n = min(len(sp), len(prefix))
    return sp[:n] == prefix[:n]


def impact_of(kind: str, sp: SPath) -> str:
    if kind == "reorder":
        if sp == STEPS:
            return "access"
        return "config" if sp in ORDER_SIGNIFICANT else "cosmetic"
    if kind == "remove" and sp[:1] == ("modules",) and len(sp) <= 2:
        return "destructive"  # a module switched off (Q-700): stricter than access, checked first
    head = sp[0] if sp else ""
    if kind in ("add", "replace") and sp in COMPLIANCE_BLOCKS:
        return "compliance"
    if sp in EMAIL_COMPLIANCE_NODES and kind in ("add", "remove") or sp in EMAIL_COMPLIANCE_ADD and kind in ("add", "replace"):
        return "compliance"
    if (head == "compliance" or any(_related(sp, p) for p in COMPLIANCE_COMPANY + MODULE_COMPLIANCE)
            or any(_starts(sp, p) for p in BILLING_PATHS + EMAIL_COMPLIANCE)
            or sp in INTEGRATION_ROUTE or _starts(sp, INTEGRATION_MAPPINGS)):
        return "compliance"
    if head == "branding":
        return "branding"
    if (head == "i18n" and len(sp) >= 3 and sp[1] == "labelOverrides"
            and isinstance(sp[2], str) and sp[2].startswith("assistants.")):
        return "access"  # assistant instruction text (ADR-0043): reviewed like the assistant itself
    if ("provenance" in sp or LABEL_KEYS & set(sp) or (head == "i18n" and not _starts(sp, ("i18n", "defaultLocale")))
            or any(_starts(sp, p) for p in META_COSMETIC)):
        return "cosmetic"
    if _related(sp, SEGMENTS):
        return "compliance"
    if (head in ("roles", "approvals", "assistants") or ACCESS_KEYS & set(sp) or _module_roles(sp)
            or (head == "workflows" and len(sp) >= 4 and sp[2] == "transitions"
                and (len(sp) == 4 or sp[4] == "approval"))):
        return "access"
    if (kind == "remove" and sp in DESTRUCTIVE_NODES) or (kind != "add" and _module_rebind(sp)):
        return "destructive"
    if _data_shape(sp):
        return "data_shape"
    return "config"


def _module_roles(sp: SPath) -> bool:
    """modules/<key>/roles, or a whole module replaced (it carries role lists). Rule 2 is checked first, so a whole
    projects or manufacturing module and the whole modules object are compliance (#397 line-by-line item 48)."""
    return sp[:1] == ("modules",) and (len(sp) <= 2 or sp[2] == "roles")


def _module_rebind(sp: SPath) -> bool:
    """A module's component swapped, a concept binding (or the whole binding map) rebound or removed, or a CRM stage's
    kind changed. Adding a binding is not destructive."""
    if sp[:1] != ("modules",) or len(sp) < 3:
        return False
    return ((len(sp) == 3 and sp[2] in ("component", "entities"))
            or (len(sp) == 4 and sp[2] == "entities") or sp in DESTRUCTIVE_CHANGES)


def _data_shape(sp: SPath) -> bool:
    if sp[:1] != ("entities",):
        return False
    if len(sp) <= 2:  # an entity itself, or the whole list
        return True
    if sp[2] == "kind":
        return True
    if sp[2] == "fields" and len(sp) >= 4:
        return len(sp) == 4 or sp[4] in DATA_FIELD_PROPS
    return sp[2] in ("relations", "components")


def _noun_code(kind: str) -> str:
    return kind.upper().replace("_", "-")


def _subject(path: tuple, elems: list, reorder: bool) -> tuple[dict, str, int | None]:
    """(subject, property, position of the subject node in path or None)."""
    if elems:
        i, noun, key = elems[-1]
        parents = [{"kind": n, "id": k} for _, n, k in elems[:-1]]
        return ({"kind": noun, "id": key, "parents": parents},
                "/".join(str(s) for s in path[i + 1:]), i)
    if path and path[0] in SECTIONS:
        return ({"kind": path[0], "id": None, "parents": []},
                "/".join(str(s) for s in path[1:]), 0)
    return {"kind": "blueprint", "id": None, "parents": []}, "/".join(str(s) for s in path), None


def _code(kind: str, sp: SPath, subj: dict, path: tuple, elems: list) -> str:
    noun = _noun_code(subj["kind"])
    if kind == "reorder":
        return f"BPD-{_noun_code(NOUN[sp + ('*',)])}-REORDERED"
    at_element = bool(elems) and elems[-1][0] == len(path) - 1
    if kind in ("add", "remove") and at_element:
        return f"BPD-{noun}-{'ADDED' if kind == 'add' else 'REMOVED'}"
    if sp[:1] == ("entities",) and len(sp) == 5 and sp[2] == "fields" and sp[4] in ("type", "required"):
        return f"BPD-FIELD-{sp[4].upper()}-CHANGED"
    if sp[:1] == ("branding",) and len(sp) == 2 and sp[1] in ("primaryColour", "accentColour"):
        return "BPD-BRANDING-COLOUR-CHANGED"
    if sp[:1] == ("roles",) and len(sp) >= 3 and sp[2] == "scope":
        return "BPD-ROLE-SCOPE-CHANGED"
    if LABEL_KEYS & set(sp) and elems:
        return f"BPD-{noun}-LABEL-CHANGED"
    return f"BPD-{noun}-CHANGED"


def labels_of(subject_path: tuple, kind: str, doc: Any) -> Any:
    node = node_at(doc, subject_path)
    if not isinstance(node, dict):
        return None
    lt = node.get(LABEL_FIELD.get(kind, "labels"))
    if isinstance(lt, dict) and lt and all(type(v) is str for v in lt.values()):
        return dict(lt)
    return None


def build_op(kind: str, path: tuple, before: Any = None, after: Any = None, index: int | None = None,
             labels: dict | None = None) -> dict:
    """Assemble one operation dict. `labels` is {"before": ..., "after": ...} or None."""
    sp, elems = path_info(path)
    subj, prop, _ = _subject(path, elems, kind == "reorder")
    op: dict[str, Any] = {
        "op": kind,
        "code": _code(kind, sp, subj, path, elems),
        "impact": impact_of(kind, sp),
        "pointer": pointer(path),
        "path": list(path),
        "schemaPath": "/" + "/".join(sp),
        "subject": subj,
        "property": prop,
    }
    if index is not None:
        op["index"] = index
    if kind in ("remove", "replace", "reorder"):
        op["before"] = copy.deepcopy(before)
    if kind in ("add", "replace", "reorder"):
        op["after"] = copy.deepcopy(after)
    if kind == "reorder":
        op["orderSignificant"] = sp in ORDER_SIGNIFICANT
    op["labels"] = labels
    return op


def subject_path(path: tuple) -> tuple[tuple, str]:
    """Path of the node whose labels describe the op, and its kind."""
    _, elems = path_info(path)
    if elems:
        return tuple(path[:elems[-1][0] + 1]), elems[-1][1]
    if path and path[0] in SECTIONS:
        return (path[0],), path[0]
    return (), "blueprint"


def make_labels(path: tuple, a: Any, b: Any) -> dict | None:
    sp_path, kind = subject_path(path)
    if not sp_path:
        return None
    before, after = labels_of(sp_path, kind, a), labels_of(sp_path, kind, b)
    if before is None and after is None:
        return None
    return {"before": before, "after": after}


def risk_of(ops: list[dict]) -> dict:
    counts = {i: 0 for i in IMPACTS}
    for op in ops:
        counts[op["impact"]] += 1
    top = next((i for i in _SEVERITY if counts[i]), None)
    return {
        "counts": counts,
        "total": len(ops),
        "maxImpact": top,
        "needsDdlPlanGate": bool(counts["data_shape"] or counts["destructive"]),
        "touchesCompliance": bool(counts["compliance"]),
        # A whole module or `modules` object added or replaced is compliance by path but carries role lists too
        # (#396 round-3 review Low 1), so it keeps the access signal.
        "touchesAccess": bool(counts["access"]) or any(
            o["op"] in ("add", "replace") and _module_roles(tuple(o["path"])) for o in ops),
    }


def summary_of(ops: list[dict]) -> dict:
    s = {"add": 0, "remove": 0, "replace": 0, "reorder": 0}
    for op in ops:
        s[op["op"]] += 1
    return s
