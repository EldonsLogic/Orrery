"""Classification rules shared by the generator and the checker. Pure; data comes from policy.py.

Every rule here fails closed: an unknown entity is refused, a name token only adds restriction, a registry only raises
classes and effects. `default_entity_class` is the reviewed built-in table; `Policy` merges the L0 registry and
manifest-declared classes (ADR-0037), each of which may only raise it. The one registry input that can lower a risk is
`draft_discard_evidence` (OPR-028): reviewed evidence that a draft discard posts nothing keeps that one transition kind
at P.DRAFT_DISCARD_EVIDENCE_RISK instead of the R3 floor; it is validated strictly and a malformed entry refuses the set.
"""
from __future__ import annotations

import hashlib
import re

from . import policy as P
from .result import Issue, canonical

_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_SPLIT = re.compile(r"[^a-z0-9]+")
_SOURCE = re.compile(r"[a-z0-9][a-z0-9_.:/-]{0,127}")  # use with fullmatch: `$` with match lets a trailing newline in
_ENTITY_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")  # the generator's entity id rule (generate._ID); fullmatch only
_RANK = {r: i for i, r in enumerate(P.RISK_ORDER)}


def tokens(name) -> list[str]:
    """`approvedBy`, `approved_by` and `approved-by` all give ["approved", "by"]."""
    return [t for t in _SPLIT.split(_CAMEL.sub(r"\1_\2", str(name)).lower()) if t]


def _has_phrase(toks: list[str], phrases) -> bool:
    return any((a, b) in phrases for a, b in zip(toks, toks[1:]))


def class_max(a: str | None, b: str | None) -> str | None:
    if a is None or b is None:
        return a or b
    return a if P.CLASS_RANK[a] >= P.CLASS_RANK[b] else b


# ---- entities --------------------------------------------------------------------------------------------------------
def default_entity_class(eid: str) -> tuple[str | None, str | None]:
    """-> (class, basis). basis is "table" or "name_token"; (None, None) means no reviewed class: refuse."""
    if eid in P.ENTITY_CLASS_DEFAULTS:
        return P.ENTITY_CLASS_DEFAULTS[eid], "table"
    if set(tokens(eid)) & P.LEDGER_NAME_TOKENS:
        return "ledger", "name_token"
    return None, None


def identity_entity(eid: str) -> bool:
    return str(eid).startswith(P.IDENTITY_ENTITY_PREFIXES) or bool(set(tokens(eid)) & P.IDENTITY_ENTITY_TOKENS)


# ---- arguments and fields --------------------------------------------------------------------------------------------
def forbidden_arg(name) -> bool:
    if name in P.ARG_NAME_ALLOW:
        return False
    toks = tokens(name)
    flat = str(name).lower().replace("_", "").replace("-", "")
    return (bool(set(toks) & P.FORBIDDEN_ARG_TOKENS) or flat in P.FORBIDDEN_ARG_NAMES
            or _has_phrase(toks, P.FORBIDDEN_ARG_PHRASES))


def sensitivity(name, field_type=None, target=None) -> str | None:
    """Sensitivity class of a field or relation from its id, its type and its link target, or None."""
    hits = set()
    for n in (name, target):
        if n is None:
            continue
        toks = tokens(n)
        for cls in P.SENSITIVE_CLASSES:
            if set(toks) & P.SENSITIVE_TOKENS[cls] or _has_phrase(toks, P.SENSITIVE_PHRASES[cls]):
                hits.add(cls)
    if field_type in P.SENSITIVE_FIELD_TYPES:
        hits.add(P.SENSITIVE_FIELD_TYPES[field_type])
    return next((c for c in P.SENSITIVE_CLASSES if c in hits), None)


PHONE_PATTERN = "^\\+?[0-9 ()-]{5,20}$"  # schema.py emits this for phone fields


def schema_sensitivity(name, schema) -> str | None:
    """Checker side: the same rule, read from a generated property schema."""
    s = schema if isinstance(schema, dict) else {}
    ftype = "email" if s.get("format") == "email" else "phone" if s.get("pattern") == PHONE_PATTERN else None
    hit = sensitivity(name, ftype, s.get("x-entity-ref"))
    if hit is None and isinstance(s.get("items"), dict):
        hit = sensitivity(name, None, s["items"].get("x-entity-ref"))
    return hit or (s.get("x-sensitive") if s.get("x-sensitive") in P.SENSITIVE_CLASSES else None)


def status_like(fid: str, has_workflow: bool) -> bool:
    return fid in P.ENGINE_STATUS_FIELDS or (has_workflow and bool(set(tokens(fid)) & P.WORKFLOW_STATUS_TOKENS))


# ---- transitions -----------------------------------------------------------------------------------------------------
def transition_kind(tid: str, cls: str, from_kind: str | None, to_id: str, to_kind: str | None,
                    approval_step: bool, declared: str | None = None) -> tuple[str, bool]:
    """-> (kind, agent_forbidden). Candidates are collected and the riskiest wins; tokens only ever add a candidate.

    `declared` is an explicit kind; it replaces only the structural rule for stock and ledger entities.
    """
    toks = tokens(tid)
    ts = set(toks)
    from_initial = from_kind == "initial"
    to_cancel = bool(set(tokens(to_id)) & P.CANCEL_STATE_TOKENS) or _arabic_reversal(to_id)
    cands: set[str] = set()
    if ts & P.APPROVE_TOKENS or _has_phrase(toks, P.APPROVE_PHRASES):
        cands.add("approve")
    if ts & P.REJECT_TOKENS:
        cands.add("reject")
    rev = bool(ts & P.REVERSAL_TOKENS) or _has_phrase(toks, P.REVERSAL_PHRASES) or _arabic_reversal(tid)
    if ts & P.CANCEL_TOKENS or rev or to_cancel:
        if from_initial and to_cancel:
            cands.add("cancel_draft")
        elif from_initial:  # named like a cancel but it does not go to a cancel state: at least an advance
            cands |= {"cancel_draft", "advance"}
        else:
            cands.add("reversal" if rev else "cancel")
    if declared is not None:
        cands.add("cancel_draft" if declared == "cancel" and from_initial and to_cancel else declared)
    elif cls in ("stock", "ledger"):
        if approval_step:
            cands.add("approve")
        if not from_initial:
            cands.add("reversal")
        if to_kind == "final" and not (from_initial and to_cancel):
            cands.add("reversal")
    if not cands:
        cands.add("advance")
    order = {k: i for i, k in enumerate(P.KIND_PRECEDENCE)}
    kind = max(cands, key=lambda k: (_RANK[P.RISK[cls][k]], -order[k]))
    return kind, bool(cands & P.AGENT_FORBIDDEN_KINDS)


_WORDS = re.compile(r"[\W_]+")


def name_words(name) -> list[str]:
    """Unicode-aware word parts of an id: lowercase, split on non-alphanumerics and camelCase (Arabic is kept)."""
    return [w for w in _WORDS.split(_CAMEL.sub(r"\1_\2", str(name)).lower()) if w]


def _arabic_reversal(name) -> bool:
    return any(a in w for w in name_words(name) for a in P.REVERSAL_ARABIC)


def _stemmed(word: str, stems) -> bool:
    w = word.rstrip("0123456789")
    return bool(w) and w.startswith(stems)


def _names(names) -> tuple[bool, bool]:
    """-> (named, action) over a transition id and its target state. `named`: some word is a posting or reversal
    word (by stem), a reversal phrase or an Arabic stem. `action`: the same, not counting document nouns, so
    cancel_invoice_draft is named but carries no action."""
    named = action = False
    for n in names:
        words = name_words(n)
        if _has_phrase(words, P.REVERSAL_PHRASES) or any(
                a in w for w in words for a in P.POSTING_TRANSITION_ARABIC + P.REVERSAL_ARABIC):
            return True, True
        for w in words:
            if _stemmed(w, P.POSTING_STEMS + P.REVERSAL_STEMS):
                named = True
                action = action or w not in P.DOCUMENT_NOUNS
    return named, action


def transition_risk(cls: str, kind: str, ledger: bool, tid: str = "", to_id: str = "",
                    discard_evidence: bool = False) -> str:
    """Risk of one workflow transition: the class table, floored to R3 when it can post (Q-107).

    `ledger` is the effective ledger effect (class stock or ledger, or declared by the registry). One name test serves
    every kind: a posting or reversal word in the id or the target state (by stem, phrases and Arabic included), or a
    reversal kind, floors the move too. A draft discard (cancel_draft) whose names carry a posting or reversal action is
    rated as a reversal (a refund, a write-off or a payment out of draft is not a discard). A pure draft discard (the
    document's own noun is allowed) is floored to R3 when it can post, unless `discard_evidence` is true: the L0
    registry states, with a reviewed basis, that discarding this entity's draft posts nothing (OPR-028); then it is
    P.DRAFT_DISCARD_EVIDENCE_RISK. Evidence defaults to false (fail closed). Shared by generator and checker.
    """
    named, action = _names((tid, to_id))
    if kind == "cancel_draft":
        if not action:
            if discard_evidence:
                return P.DRAFT_DISCARD_EVIDENCE_RISK
            risk = P.RISK[cls][kind]
            return P.RISK_FLOOR if ledger and _RANK[risk] < _RANK[P.RISK_FLOOR] else risk
        kind = "reversal"
    risk = P.RISK[cls][kind]
    if (ledger or named or kind == "reversal") and _RANK[risk] < _RANK[P.RISK_FLOOR]:
        return P.RISK_FLOOR
    return risk


# ---- policy with an optional L0 registry -----------------------------------------------------------------------------
class Policy:
    """Built-in classes and effects merged with an optional L0 registry, which may only raise them, plus the registry's
    draft-discard evidence (OPR-028)."""

    def __init__(self, registry, manifests=None):
        self.errors: list[Issue] = []
        self.reg_classes: dict[str, str] = {}
        self.reg_effects: dict[str, dict] = {}
        self.discard_evidence_ids: set[str] = set()
        self.meta = None
        self.man_decl: dict[str, str] = {}  # entity id -> declared riskClass (the highest across manifests)
        self.man_reviewed: set[str] = set()  # entity ids declared by a manifest at a reviewed certification level
        self.manifest_meta = None
        self._load_registry(registry)
        self._load_manifests(manifests)

    def _load_registry(self, registry):
        reg = registry if registry is not None else {}
        if not isinstance(reg, dict) or set(reg) - {"source", "entity_classes", "entity_effects", "draft_discard_evidence"}:
            self._err("TAPI-REGISTRY-001", "/registry", "registry must be a mapping with only source, entity_classes, "
                      "entity_effects and draft_discard_evidence")
            return
        if not reg:
            return
        src = reg.get("source")
        if not isinstance(src, str) or not _SOURCE.fullmatch(src):
            self._err("TAPI-REGISTRY-001", "/registry/source", "registry must name its L0 configuration source")
        # Only a missing section reads as empty; any other non-mapping ([], 0, null, "") refuses the set (fail closed).
        classes, effects = reg.get("entity_classes", {}), reg.get("entity_effects", {})
        if not isinstance(classes, dict) or not isinstance(effects, dict):
            self._err("TAPI-REGISTRY-001", "/registry", "entity_classes and entity_effects must be mappings")
            return
        for k, c in sorted(classes.items()):
            base, _ = default_entity_class(k)
            if c not in P.ENTITY_CLASSES:
                self._err("TAPI-REGISTRY-001", f"/registry/entity_classes/{k}", f"unknown entity class {c!r}")
            elif base is not None and P.CLASS_RANK[c] < P.CLASS_RANK[base]:
                self._err("TAPI-REGISTRY-002", f"/registry/entity_classes/{k}", f"registry may not lower {k!r} from {base} to {c}")
            else:
                self.reg_classes[k] = c
        for k, v in sorted(effects.items()):
            if not isinstance(v, dict) or set(v) - set(P.EFFECT_KEYS) or any(not isinstance(x, bool) for x in v.values()):
                self._err("TAPI-REGISTRY-001", f"/registry/entity_effects/{k}", "effects must be booleans for ledger, tax, external_send")
                continue
            base = P.ENTITY_EFFECT_DEFAULTS.get(k, {})
            if any(base.get(x) and v.get(x) is False for x in P.EFFECT_KEYS):
                self._err("TAPI-REGISTRY-002", f"/registry/entity_effects/{k}", f"registry may not remove a built-in effect of {k!r}")
                continue
            self.reg_effects[k] = dict(v)
        self._load_discard_evidence(reg.get("draft_discard_evidence"))
        try:
            digest = hashlib.sha256(canonical(reg).encode("utf-8")).hexdigest()
        except (ValueError, UnicodeError, TypeError, RecursionError):  # NaN, Infinity, unencodable text: not JSON
            self._err("TAPI-REGISTRY-001", "/registry", "registry is not canonical JSON")
            return
        self.meta = {"source": src, "sha256": "sha256:" + digest}

    def _load_discard_evidence(self, ev):
        """{entity_id: {"posts_nothing": true, "basis": "<reviewed reference>"}}. Anything else refuses the set."""
        if ev is None:
            return
        if not isinstance(ev, dict):
            self._err("TAPI-REGISTRY-001", "/registry/draft_discard_evidence", "draft_discard_evidence must be a mapping")
            return
        for k, v in sorted(ev.items(), key=lambda kv: str(kv[0])):
            ptr = f"/registry/draft_discard_evidence/{k}"
            if (not isinstance(k, str) or not _ENTITY_ID.fullmatch(k) or not isinstance(v, dict)
                    or set(v) != P.DRAFT_DISCARD_EVIDENCE_KEYS or v.get("posts_nothing") is not True
                    or not isinstance(v.get("basis"), str) or not _SOURCE.fullmatch(v["basis"])):
                self._err("TAPI-REGISTRY-001", ptr, "evidence needs an entity id, exactly posts_nothing true and a "
                          "reviewed basis reference")
                continue
            self.discard_evidence_ids.add(k)

    def discard_evidence(self, eid: str) -> bool:
        """The registry states, with a reviewed basis, that discarding a draft of `eid` posts nothing (OPR-028)."""
        return eid in self.discard_evidence_ids

    def _err(self, code, ptr, fact):
        self.errors.append(Issue(code, ptr, fact))

    def _load_manifests(self, manifests):
        """Read `riskClass` from entity artifacts of resolved component manifests (ADR-0037). Raise only."""
        if manifests is None:
            return
        if not isinstance(manifests, list) or not all(isinstance(m, dict) for m in manifests):
            self._err("TAPI-MANIFEST-001", "/manifests", "manifests must be a list of component manifest objects")
            return
        rank = {c: i for i, c in enumerate(P.MANIFEST_RISK_CLASSES)}
        used, decls = set(), []
        for i, m in enumerate(manifests):
            mid, ver = m.get("id"), m.get("version")
            if not isinstance(mid, str) or not isinstance(ver, str):
                self._err("TAPI-MANIFEST-001", f"/manifests/{i}", "manifest needs a string id and version")
                continue
            reviewed = (m.get("certification") or {}).get("level") in P.MANIFEST_REVIEWED_LEVELS
            for j, prov in enumerate(m.get("provides") or []):
                for k, a in enumerate((prov or {}).get("artifacts") or []):
                    if not isinstance(a, dict) or "riskClass" not in a:
                        continue
                    ptr, decl, ref = f"/manifests/{mid}/provides/{j}/artifacts/{k}", a["riskClass"], a.get("ref")
                    if a.get("type") != "entity" or not isinstance(ref, str) or decl not in rank:
                        self._err("TAPI-MANIFEST-001", ptr, f"riskClass {decl!r} must be one of "
                                  f"{list(P.MANIFEST_RISK_CLASSES)} on an entity artifact with a string ref")
                        continue
                    base = default_entity_class(ref)[0]
                    mapped = P.MANIFEST_CLASS_MAP.get(decl)
                    if mapped is not None and base is not None and P.CLASS_RANK[mapped] < P.CLASS_RANK[base]:
                        self._err("TAPI-MANIFEST-002", ptr, f"manifest may not lower {ref!r} from {base} to {decl}")
                        continue
                    old = self.man_decl.get(ref)
                    self.man_decl[ref] = decl if old is None or rank[decl] > rank[old] else old
                    if reviewed:
                        self.man_reviewed.add(ref)
                    used.add(f"{mid}@{ver}")
                    decls.append([mid, ver, ref, decl, reviewed])
        if decls:
            try:
                digest = hashlib.sha256(canonical(sorted(decls)).encode("utf-8")).hexdigest()
            except (ValueError, UnicodeError, TypeError, RecursionError):
                self._err("TAPI-MANIFEST-001", "/manifests", "manifest declarations are not canonical JSON")
                return
            self.manifest_meta = {"components": sorted(used), "sha256": "sha256:" + digest}

    def permission_entity(self, eid: str) -> bool:
        """A manifest declared the entity in the permission domain: refused like an identity entity."""
        return self.man_decl.get(eid) == "permission"

    def entity_class(self, eid: str) -> str | None:
        known = class_max(default_entity_class(eid)[0], self.reg_classes.get(eid))
        mapped = P.MANIFEST_CLASS_MAP.get(self.man_decl.get(eid))
        if mapped is None or (known is None and eid not in self.man_reviewed):
            return known  # an unreviewed manifest never makes an unknown entity generatable
        return class_max(known, mapped)

    def effects(self, eid: str, cls: str, write: bool) -> dict:
        eff = {k: False for k in P.EFFECT_KEYS}
        if write:
            eff["ledger"] = cls in ("stock", "ledger")
            eff["tax"] = self.man_decl.get(eid) == "tax"
            for src in (P.ENTITY_EFFECT_DEFAULTS.get(eid, {}), self.reg_effects.get(eid, {})):
                for k, v in src.items():
                    eff[k] = eff[k] or v
        return eff
