"""AI drafting of a candidate component into the factory sandbox (BPL-017; ADR-0065 Proposed). See README.md here.

The model only drafts; this module decides. It starts only from a sealed, human-approved BPL-016 record, named by id and
read from the host's `ComponentRequests` store (Q-424): the caller gives no content and no approval. Deterministic around
one model call made through the model-call port (contracts/model-call.md, PLT-026). The request built from the record is
untrusted data: it travels only as an `untrusted` block, the instructions are a platform block by reference. The draft is
never trusted either: `provides` must be exactly the approved need (proven plain by `policy.classify`, never by the
model), fixed fields are set here, word lists are a secondary deny, the manifest must pass admission, files go to a temp
folder under the caller's sandbox root (never components/ or the library). Order at the end: a `pending` audit record
first, then the approved record is read again, then the rename, then the final `drafted` record; a crash never leaves a
draft without an audit record.
Candidate code is never run in this slice (no OS sandbox before INF-014). Nothing is promoted: promotion needs a
named reviewer who is not the requester (ADR-0034). Every outcome, including an internal error, is one audit record.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator

from component_request import ComponentRequests, RequestError, policy
from component_request import codes as C
from component_request.pipeline import APPROVERS
from component_request.text import ar_forms, fold, injection, per_client, personal_data, scope_hits, stems, tokens
from registry.admission import admit
from registry.store import RawManifest

from .errors import FacError
from .runner import check
from .scan import check_relpath

REPO = Path(__file__).resolve().parents[3]
REQUEST_SCHEMA = Draft202012Validator(json.loads(Path(__file__).with_name("request.schema.json").read_text("utf-8")))
PROMPT_VERSION, PROMPT_BLOCK = "factory.drafter.v1", "p_factory_drafter"
TIER, PURPOSE, MAX_OUT, MIN_OUT = "mid", "build", 8000, 2000
MAX_FILES, MAX_BYTES = 20, 200_000
MODEL_KEYS = {"version", "name", "description", "provides", "parameters", "tests", "engineCompatibility", "i18n"}
RESERVED_NAMESPACES = {"core", "country", "compliance", "platform", "system", "library", "engine", "registry", "factory",
                       "components"}            # plus the first segment of every id and capability in components/
SCRIPT_KEYS = {"formula", "expression", "script", "server_script", "python", "code", "condition", "eval", "depends_on",
               "query", "sql", "calc", "template", "default"}
TYPE_KEYS = ("fieldtype", "type", "kind")          # any object with one of these is a field
NAME_KEYS = ("fieldname", "name", "id", "label")
# Closed schema for JSON artifacts (L1): any other key is refused, so `field_type`, `datatype`, a name-to-type map,
# `compute`, `on_change` and `value` cannot carry a field the type check never sees. Values are strings, numbers,
# booleans, null, lists or objects of these keys. Python files stay free-form (human review at promotion).
JSON_KEYS = {"fields", "fieldname", "name", "id", "label", "title", "description", "type", "fieldtype", "kind", "options",
             "target", "required", "columns", "sections", "items", "ar", "en", "text", "version", "layout", "order",
             "hidden", "read_only", "width", "help"}
FILE_TYPES = {".py", ".json"}
TEMPLATE_MARKS = ("eval:", "{{", "{%")
STALE_TMP_SECONDS = 3600
# Common words the shared lists catch but that are not rigid-zone words on their own (L4): "due date", "total",
# "session". Compounds (overdue, unpaid, session token, total amount) still hit through the other word.
_COMMON = re.compile(r"(?i)(?<![a-z0-9])(totals?|due|sessions?)(?![a-z0-9])")
_FORMAT_CHARS = re.compile(r"[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
PARAM_TYPES = {"string": "text", "enum": "select"}       # other manifest parameter types are never plain here
# Secondary deny lists (a hit refuses, a miss proves nothing): auth and tenancy words, plus money words the shared
# BPL-016 scope list leaves out on purpose (it allows a link to a sales invoice).
AUTH_TOKENS = {"auth", "authentication", "authorization", "authorisation", "login", "logon", "logout", "signin",
               "password", "passcode", "permission", "privilege", "role", "rbac", "acl", "accesscontrol", "admin",
               "administrator", "superuser", "sudo", "tenant", "tenancy", "session", "sso", "mfa", "otp", "oauth", "jwt",
               "credential", "token", "authenticate", "authenticated", "authenticating", "passwd", "2fa", "apikey",
               "user"}
MONEY_TOKENS = policy.RESTRICTED_TOKENS | policy.FINANCIAL_TOKENS | {
    "invoice", "debit", "credit", "posting", "levy", "billing", "pricing", "margin", "bank", "treasury", "fiscal", "postto"}
# Arabic stems, matched per word (and adjacent word pair) after prefix removal, never across word boundaries.
AUTH_AR = tuple(fold(x) for x in ("صلاحي", "مستاجر", "دخول", "كلمهالمرور", "كلمهالسر", "اذون", "اذن", "مصادق",
                                  "مستخدم", "ادوار", "جلسه", "جلسات", "تفويض", "تسجيلالدخول"))
MONEY_AR = tuple(fold(x) for x in ("رصيد", "خصم", "سعر", "اسعار", "مبلغ", "عموله", "دائن", "قبض", "ارباح", "ربح",
                                   "ميزانيه", "بدل", "رسوم", "بنك", "مصروف", "ايراد", "دفع", "سداد", "تسويه"))
# Short stems that are also ordinary words (مدينة city, نقدم we offer) match as whole words only (L4).
MONEY_AR_EXACT = {fold(x) for x in ("مدين", "مدينون", "مدينين", "مدينا", "نقد", "نقدي", "نقديه", "نقدا", "نقود")}

(INVALID, INJECTION, RIGID, UNPROVEN, MODEL_REFUSED, MALFORMED, OUTSIDE, MANIFEST, SANDBOX, INTERNAL, PER_CLIENT,
 PERSONAL, CHECK_FAILED, RESERVED_ID, NOT_STAFF, NO_RECORD, NOT_APPROVED, SEAL_INVALID, SUPERSEDED,
 UNREADABLE) = (f"FDR-{i:03d}" for i in range(1, 21))
# What a BPL-016 read raises -> the named cause. A wrong key and a later change look the same to a keyed seal.
READ_ERRORS = {C.NOT_FOUND: (NO_RECORD, "record_not_found"),
               C.INTEGRITY: (SEAL_INVALID, "wrong_key_or_changed_after_sealing"),
               C.DRAFT_TAMPERED: (SEAL_INVALID, "draft_changed_after_sealing"),
               C.RECORD_INVALID: (UNREADABLE, "record_malformed")}
STAFF_REALM = "staff"     # identity Realm.STAFF (services/control-plane/identity/models.py); Q-600: staff only for now
DELEGATION_KEYS = ("agent_id", "on_behalf_of")      # an agent run or a delegated session: neither drafts nor promotes
ENGINE_NAMES = ("frappe", "erpnext")                # ADR-0016
ENGINE_NAMED = "the text names the underlying engine, which customers must never see"


class Refused(Exception):
    def __init__(self, code: str, reason: str, status: str = "refused", hits=()):
        super().__init__(f"{code}:{reason}")
        self.code, self.reason, self.status, self.hits = code, reason, status, sorted(hits)


@dataclass
class Outcome:
    status: str                 # drafted | refused | model_refused
    code: str | None
    reason: str | None
    record: dict
    draft_dir: Path | None = None


ID_RE, CID_RE = re.compile(r"crq_[a-z0-9_]{1,40}"), re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}")
REF_RE, RECORD_RE = re.compile(r"[a-z][a-z0-9_]{1,63}"), re.compile(r"CR-[0-9a-f]{16}")
CLOCK_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _safe(v, pattern):
    """An unvalidated request field reaches the audit record only if it already matches the schema pattern (L7)."""
    return v if isinstance(v, str) and pattern.fullmatch(v) else None


def _raise(exc: OSError) -> None:
    raise exc


def person(actor) -> str:
    """One spelling for one id: NFKC, invisible (Cf) characters dropped, trimmed, casefolded, then NFKC again (dropping a
    character can leave a sequence that composes). "" for anything that is not text."""
    if not isinstance(actor, str):
        return ""
    s = unicodedata.normalize("NFKC", actor)
    s = "".join(c for c in s if unicodedata.category(c) != "Cf").strip().casefold()
    return unicodedata.normalize("NFKC", s)


def check_now(now, not_before: str, code: str) -> None:
    """The host's time is a real UTC time and not earlier than what it follows, so no record is dated before its approval."""
    try:
        ok = _safe(now, CLOCK_RE) is not None and bool(datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")) and now >= not_before
    except ValueError:
        ok = False
    if not ok:
        raise Refused(code, "now")


def _sha(doc) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def rigid_hits(*texts: str) -> list[str]:
    """Ledger, tax, e-invoicing, payroll, audit, money, auth or tenancy words (with "ta x" and "log in" pairs)."""
    hits = set(scope_hits(*texts))
    for t in texts:
        t = _COMMON.sub(" ", t)
        toks = tokens(t)
        words = {s for w in toks + [a + b for a, b in zip(toks, toks[1:])] for s in stems(w)}
        hits.update(words & (AUTH_TOKENS | MONEY_TOKENS))
        forms = {f for w in toks + [a + b for a, b in zip(toks, toks[1:])] for f in ar_forms(w)}
        hits.update(a for a in AUTH_AR + MONEY_AR if any(f.startswith(a) for f in forms))
        hits.update(f for f in forms if f in MONEY_AR_EXACT)
        if policy.financial_hit(t):
            hits.add("financial")
        hits.update(m for m in TEMPLATE_MARKS if m in t)
    return sorted(hits)


def _deny(code: str, *texts: str) -> None:
    hits = rigid_hits(*texts)
    if hits:
        raise Refused(code, "route_to_human", hits=hits)


def _no_engine(*texts: str) -> None:
    """The engine is invisible (ADR-0016): its name may not reach a component's text, code or paths. Accents and other
    combining marks are dropped. The name matches inside one word, or across words from the start of a word, so a
    separator inside it still matches. The reason and `hits` do not repeat the name; `component_id` in the audit can."""
    for t in texts:
        plain = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.category(c).startswith("M"))
        w = tokens(plain)
        if any(x in a for x in ENGINE_NAMES for a in w + tokens(plain.casefold())) or any(
                "".join(w[i:i + len(x)]).startswith(x) for x in ENGINE_NAMES for i in range(len(w))):
            raise Refused(RIGID, ENGINE_NAMED)


def existing_names() -> set[str]:
    """Every component id and capability already in components/ (a manifest that cannot be read fails closed)."""
    out = set()
    for p in (REPO / "components").rglob("manifest.json"):
        m = json.loads(p.read_text(encoding="utf-8"))
        out.add(m["id"])
        out.update(x["capability"] for x in m.get("provides", []))
    return out


def covered_by(need: dict, cid: str) -> list[str]:
    """Library components, whatever their level, that already provide this need: they supersede the request, and nobody
    edits its record when that happens (Q-424). A library folder that is missing, empty or cannot be read in full, one
    that holds any link, or a broken manifest, fails closed: a skipped file would make the need look uncovered. One for
    another need that already uses the component id `cid` refuses too."""
    found, taken = set(), set()
    try:
        for root, pattern in ((REPO / "components", "manifest.json"), (REPO / "services/blueprint/library", "*.json")):
            paths = []
            for d, dirs, names in os.walk(root, onerror=_raise):
                if any(os.path.islink(os.path.join(d, x)) for x in dirs + names):   # a dead link is in names
                    raise ValueError("link")
                paths += [Path(d) / n for n in names if Path(n).match(pattern)]
            if not paths:
                raise ValueError("no manifests")
            for m in (json.loads(p.read_text(encoding="utf-8")) for p in paths):
                if any(a["type"] == need["kind"] and a["ref"].split("/")[-1] == need["ref"]
                       for x in m.get("provides", []) for a in x["artifacts"]):
                    found.add(m["id"])
                elif cid in [n.strip().casefold() for n in (m["id"], *(x["capability"] for x in m.get("provides", [])))]:
                    taken.add(m["id"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Refused(UNREADABLE, "library_unreadable")
    if taken and not found:
        raise Refused(RESERVED_ID, "reserved_or_existing_component_id", hits=taken)
    return sorted(found)


def approved_record(source, record_id) -> dict:
    """A copy of the sealed BPL-016 record a human approved, or Refused with the cause. The store checks the seal and the
    draft digest on every read; the status and the human decision are checked here. Fails closed on anything else."""
    if not isinstance(record_id, str) or not RECORD_RE.fullmatch(record_id):
        raise Refused(INVALID, "record_id")
    if type(source) is not ComponentRequests:                # a look-alike or a subclass could skip the seal check
        raise Refused(UNREADABLE, "not_the_request_store")
    try:
        r = ComponentRequests.get(source, record_id)
    except Exception as exc:
        code = exc.code if isinstance(exc, RequestError) else None
        raise Refused(*READ_ERRORS.get(code, (UNREADABLE, "record_unreadable")))
    if r["status"] != C.APPROVED:
        raise Refused(NOT_APPROVED, f"status_{r['status']}")
    dec, last = r["decision"] or {}, r["history"][-1]
    if dec.get("outcome") != "approved" or not dec.get("by") or (
            last["event"], last["actor_kind"], last["actor"], last["at"]) != ("approved", "human", dec["by"], dec["at"]):
        raise Refused(NOT_APPROVED, "no_human_decision")
    given = r["approvals"]
    if any(x.get("draft_digest") != r["draft_digest"] or x.get("need") != r["need"] for x in (dec, *given)):
        raise Refused(NOT_APPROVED, "decision_not_for_this_draft")
    # Q-420: two different people, each approval an event of a human in the history, and one of the two a founder
    human = {(h["event"], h["actor"], h["at"]) for h in r["history"] if h["actor_kind"] == "human"}
    if len(given) != APPROVERS or len({person(a.get("by")) for a in given} - {""}) != APPROVERS \
            or (given[-1]["by"], given[-1]["at"]) != (dec["by"], dec["at"]) \
            or not all(("approval_recorded", a["by"], a["at"]) in human for a in given[:-1]):
        raise Refused(NOT_APPROVED, "two_approvers_needed")
    try:
        founders = ComponentRequests.founder_ids(source)          # today's list: a founder who left no longer counts
    except RequestError:
        raise Refused(NOT_APPROVED, "founder_list_unreadable")
    if not founders & {a["by"].lower() for a in given}:
        raise Refused(NOT_APPROVED, "founder_approval_needed")
    covering = covered_by(r["need"], r["draft"]["manifest"]["id"])
    if covering:
        raise Refused(SUPERSEDED, "library_covers_the_need", hits=covering)
    return r


def record_version(r: dict) -> dict:
    """Which record, and which version of it, a draft came from. The seal covers the whole record."""
    return {"id": r["id"], "version": r["draft"]["manifest"]["version"], "draft_digest": r["draft_digest"],
            "seal": r["seal"], "key_id": r["key_id"], "approved_by": [a["by"] for a in r["approvals"]], "approved_at": r["decision"]["at"]}


def request_of(r: dict) -> dict:
    """The drafting request, built only from what was approved. No tenant reference or evidence is copied."""
    m, need = r["draft"]["manifest"], r["decision"]["need"]
    return {"request_id": f"crq_{r['request_key']}", "component_id": m["id"], "need": {"kind": need["kind"], "ref": need["ref"]},
            "title": m["name"]["en"], "description": m["description"], "locale": "en"}


def check_request(req) -> None:
    if not isinstance(req, dict) or next(REQUEST_SCHEMA.iter_errors(req), None) is not None:
        raise Refused(INVALID, "schema")
    cid, ref = req["component_id"], req["need"]["ref"]
    if not (ID_RE.fullmatch(req["request_id"]) and CID_RE.fullmatch(cid) and REF_RE.fullmatch(ref)):
        raise Refused(INVALID, "schema")                          # the schema's `$` lets a line break at the end through
    text = [req["title"], req["description"]]
    if any(injection(t) or injection(fold(t)) for t in text):
        raise Refused(INJECTION, "instruction_like_text")
    if any(per_client(t) for t in text):
        raise Refused(PER_CLIENT, "per_client_wording")
    if any(personal_data(t) for t in text):
        raise Refused(PERSONAL, "personal_data_or_secret")
    _no_engine(*text, cid, ref)
    _deny(RIGID, *text, cid, ref)
    if policy.identifier_hits(cid) or policy.identifier_hits(ref):
        raise Refused(RIGID, "route_to_human", hits=policy.identifier_hits(cid) + policy.identifier_hits(ref))
    if policy.classify(req["need"]["kind"], ref)[0] != "plain":
        raise Refused(UNPROVEN, "route_to_human")
    names = existing_names()
    if cid.split(".")[0] in RESERVED_NAMESPACES | {n.split(".")[0] for n in names} or cid in names:
        raise Refused(RESERVED_ID, "reserved_or_existing_component_id")


def expected_provides(req: dict) -> list:
    art = {"type": req["need"]["kind"], "ref": req["need"]["ref"]}
    if art["type"] == "entity":
        art["riskClass"] = "plain"       # proven by policy.classify on the request, not taken from the model
    return [{"capability": req["component_id"], "artifacts": [art]}]


def _layout(files: list) -> None:
    """Paths compared after normpath, NFC and casefold; no '.', twins or file-versus-folder clashes."""
    seen, dirs = {"manifest.json", "draft.json"}, set()
    for rel, _ in files:
        if rel != posixpath.normpath(rel) or "." in rel.split("/") or rel != unicodedata.normalize("NFC", rel):
            raise Refused(OUTSIDE, "unnormalised_path")
        key = rel.casefold()
        if key in seen:
            raise Refused(MALFORMED, "reserved_or_duplicate_path")
        seen.add(key)
        parts = key.split("/")
        dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
    if seen & dirs:
        raise Refused(MALFORMED, "file_folder_clash")


def _no_duplicates(pairs):
    keys = [str(k).casefold() for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def _json_fields(rel: str, content: str) -> None:
    """A JSON artifact is closed (JSON_KEYS), has no duplicate keys, every string passes the word lists once decoded,
    and every declared field must be plain (policy.field_verdict), whichever type key it carries."""
    try:
        doc = json.loads(content, object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError):
        raise Refused(MALFORMED, "json_file")
    _no_engine(*_strings(doc))          # decoded, and before any hit that would quote a name from the file
    _deny(RIGID, *_strings(doc))        # decoded: escapes (\\u007b, Arabic as \\u0636...) cannot hide a word or a mark
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            low = {str(k).casefold(): v for k, v in node.items()}
            if SCRIPT_KEYS & set(low):
                raise Refused(RIGID, "route_to_human", hits=[f"{rel}:script"])
            if set(low) - JSON_KEYS:
                raise Refused(RIGID, "route_to_human", hits=[f"{rel}:key"])
            if any(k in low for k in TYPE_KEYS):
                name = next((low[k] for k in NAME_KEYS if isinstance(low.get(k), str)), "")
                for k in (k for k in TYPE_KEYS if k in low):         # every type key, not only the first
                    typ = low[k]
                    f = {"name": name, "type": typ.casefold() if isinstance(typ, str) else "?",
                         "options": low.get("options"), "target": low.get("target")}
                    if policy.field_verdict(set(), f)[0] != "plain":
                        raise Refused(RIGID, "route_to_human", hits=[f"{rel}:{name}"])
            stack.extend(node.values())


def check_draft(req: dict, text: str, owner: str) -> tuple[dict, list]:
    """-> (manifest with fixed fields, [(relpath, content)]). Raises Refused; never repairs a draft."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        raise Refused(MALFORMED, "not_json")
    if not isinstance(d, dict) or set(d) != {"manifest", "files"} or not isinstance(d["manifest"], dict):
        raise Refused(MALFORMED, "shape")
    m, files = d["manifest"], d["files"]
    if not set(m) <= MODEL_KEYS or not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise Refused(MALFORMED, "shape")
    out, size = [], 0
    for f in files:
        if not isinstance(f, dict) or set(f) != {"path", "content"} or not isinstance(f["content"], str):
            raise Refused(MALFORMED, "file_shape")
        try:
            rel = check_relpath(f["path"])
        except FacError:
            raise Refused(OUTSIDE, "path_outside_sandbox")
        try:
            size += len(f["content"].encode("utf-8"))
        except UnicodeError:
            raise Refused(MALFORMED, "not_utf8")
        out.append((rel, f["content"]))
    if size > MAX_BYTES:
        raise Refused(MALFORMED, "too_big")
    _layout(out)
    # the manifest's `engineCompatibility` names the engine adapter by contract; everything else may not
    _no_engine(*_strings({k: v for k, v in m.items() if k != "engineCompatibility"}), *(c for _, c in out),
               *(r for r, _ in out))
    if any(posixpath.splitext(r)[1].casefold() not in FILE_TYPES for r, _ in out):   # .py and .json only here
        raise Refused(MALFORMED, "file_type")
    if m.get("provides") != expected_provides(req):    # exactly the requested need: no extra artifact or capability
        raise Refused(RIGID, "provides_not_the_request")
    for a in m["provides"][0]["artifacts"]:
        if policy.classify(a["type"], a["ref"])[0] != "plain":
            raise Refused(UNPROVEN, "route_to_human")
    for p in m.get("parameters") or []:
        if not isinstance(p, dict) or p.get("type") in policy.MONEY_FIELD_TYPES or p.get("affectsLedgerOrTax"):
            raise Refused(RIGID, "route_to_human", hits=["parameter"])
        f = {"name": p.get("id", ""), "type": PARAM_TYPES.get(p.get("type"), str(p.get("type"))),
             "options": p.get("enumValues")}
        if policy.field_verdict(set(), f)[0] != "plain":
            raise Refused(RIGID, "route_to_human", hits=[f"parameter:{f['name']}"])
    paths = {r for r, _ in out}
    tests = m.get("tests")
    if not isinstance(tests, list) or not tests or any(
            not isinstance(t, dict) or t.get("path") not in paths or not str(t.get("path")).startswith("tests/")
            for t in tests):
        raise Refused(MALFORMED, "tests")
    for rel, content in out:
        if rel.casefold().endswith(".json"):
            _json_fields(rel, content)
        elif _FORMAT_CHARS.search(content) or any(unicodedata.category(c) == "Cf" for c in content):
            raise Refused(MALFORMED, "format_characters")       # bidi and other invisible characters (L3)
    _deny(RIGID, *_strings(m), *(c for _, c in out), *paths)
    manifest = dict(m, id=req["component_id"], kind="configurable", requires=[], owner={"github": owner},
                    tests=[dict(t, blocking=True) for t in tests],
                    **({"i18n": dict(m["i18n"], rtlVerified=False)} if isinstance(m.get("i18n"), dict) else {}), licence={"spdx": "LicenseRef-Proprietary"},
                    origin={"source": "component_factory", "requestId": req["request_id"]},
                    dataHandling={"storesPersonalData": False, "sendsDataToModels": False,
                                  "promotableToLibrary": False},
                    certification={"level": "draft", "touchesLedgerOrTax": False, "reviewedBy": []})
    _, issues = admit([RawManifest("manifest.json", manifest)])
    if any(i.is_error for i in issues):
        raise Refused(MANIFEST, "admission:" + ",".join(sorted({i.code for i in issues if i.is_error})))
    return manifest, out


@dataclass
class Drafter:
    """`port` implements contracts/model-call.md (`complete(request) -> reply`, raises on refusal). `principal` is the
    verified identity the port also holds; the body `caller` only mirrors it. Q-600: only a human platform-staff
    principal may draft (`realm` from the verified identity claims, Realm.STAFF, `mfa_satisfied` True from the same
    claims, and `actor_kind` user); anything else,
    a tenant admin or a principal with no realm included, is refused before any model call. `audit` receives one record per outcome;
    if it raises, no draft is kept. Candidate tests are never run here (no OS sandbox before INF-014). `source` is the
    host's BPL-016 store, which holds the seal key: like the port and the principal it is wired by the host, never named
    in a call."""
    port: object
    principal: dict
    sandbox_root: Path
    owner: str
    audit: object
    source: ComponentRequests

    def draft(self, record_id: str, now: str, attempt: int = 1) -> Outcome:
        """Draft from the approved record `record_id`. A higher `attempt` asks the model again after a refused reply (the
        port replays a stored one for 24 h); one sandbox root never holds two drafts of one approved version."""
        rec = {"type": "factory.draft", "at": _safe(now, CLOCK_RE), "record_id": None, "approved_record": None, "attempt": None,
               "request_sha256": None, "request_id": None, "component_id": None,
               "tenant_id": None, "requester": None, "owner": self.owner, "call_id": None, "model": None,
               "manifest_sha256": None, "files_sha256": None, "sandbox": None, "hits": [], "draft_dir": None,
               "replayed": False, "reviewed": False, "promotable": False,
               "promotion": "manual only: a named reviewer who is not the requester (ADR-0034)"}
        tmp = placed = None
        try:
            rec["record_id"] = _safe(record_id, RECORD_RE)      # first: every refusal names the record that was asked for
            who = self.principal["actor_id"]
            rec.update(tenant_id=self.principal["tenant_id"], requester=who)
            # as the flag and review-queue staff gates, a named person, and no agent run or delegated session
            if not isinstance(who, str) or not who.strip() or self.principal.get("realm") != STAFF_REALM \
                    or self.principal.get("actor_kind") != "user" \
                    or self.principal.get("mfa_satisfied") is not True \
                    or any(self.principal.get(k) is not None for k in DELEGATION_KEYS):
                raise Refused(NOT_STAFF, "platform_staff_only")
            if type(attempt) is not int or attempt < 1:
                raise Refused(INVALID, "attempt")
            rec["attempt"] = attempt
            record = approved_record(self.source, record_id)
            version, req = record_version(record), request_of(record)
            rec.update(approved_record=version, request_sha256=_sha([req, version["draft_digest"]]),
                       request_id=_safe(req["request_id"], ID_RE), component_id=_safe(req["component_id"], CID_RE))
            check_now(now, version["approved_at"], INVALID)
            check_request(req)
            root = self._root()
            final = root / f"{req['request_id']}-{rec['request_sha256'][:8]}"
            if os.path.lexists(final):                 # before the model call: no spend on a duplicate
                raise Refused(SANDBOX, "draft_exists")
            reply = self._call(req, rec)
            manifest, files = check_draft(req, reply["text"], self.owner)
            rec.update(manifest_sha256=_sha(manifest), files_sha256=_sha(sorted(
                [r, hashlib.sha256(c.encode("utf-8")).hexdigest()] for r, c in files)))
            tmp = self._write(root, final.name, manifest, files)
            rep = check(tmp / "component", run_tests=True, trusted_source=False)   # static only: FAC-012 expected
            errors = sorted({f.code for f in rep.findings if f.is_error})
            rec["sandbox"] = {"levelReached": rep.level_reached, "testsRun": rep.tests_run,
                              "findings": sorted({f.code for f in rep.findings})}
            if rep.level_reached != "draft" or errors != ["FAC-012"]:
                raise Refused(CHECK_FAILED, "sandbox_check:" + ",".join(errors))
            rec.update(outcome="drafted", status="draft", code=None, reason=None, draft_dir=str(final))
            self.audit(copy.deepcopy(dict(rec, outcome="pending", status="pending")))   # before anything is in place
            (tmp / "draft.json").write_text(json.dumps(rec, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
            if record_version(approved_record(self.source, record_id)) != version:      # read again at the point of use
                raise Refused(SEAL_INVALID, "record_changed_while_drafting")
            try:
                os.mkdir(final)                        # atomic reservation: refused if anything is already there
            except FileExistsError:
                raise Refused(SANDBOX, "draft_exists")
            placed = final
            os.rename(tmp / "component", final / "component")
            os.rename(tmp / "draft.json", final / "draft.json")
            os.rmdir(tmp)
            tmp = None
            self.audit(copy.deepcopy(rec))             # final `drafted` record after the rename; a failing sink removes it
            placed = None
            return Outcome("drafted", None, None, rec, final)
        except Refused as exc:
            rec.update(outcome=exc.status, status=exc.status, code=exc.code, reason=exc.reason, hits=exc.hits,
                       draft_dir=None)
        except Exception as exc:                       # fail closed: any crash is a refusal with an audit record
            rec.update(outcome="refused", status="refused", code=INTERNAL, reason=type(exc).__name__, draft_dir=None)
        finally:
            for d in (tmp, placed):
                if d is not None:
                    shutil.rmtree(d, ignore_errors=True)
        self.audit(copy.deepcopy(rec))
        return Outcome(rec["outcome"], rec["code"], rec["reason"], rec)

    def _root(self) -> Path:
        root = Path(self.sandbox_root)
        if root.is_symlink() or not root.is_dir():
            raise Refused(SANDBOX, "sandbox_root_missing")
        r = root.resolve()
        if r == REPO or REPO in r.parents:          # never components/, the library or anywhere in the repo
            raise Refused(SANDBOX, "sandbox_root_in_repo")
        for d in r.glob(".tmp-*"):                  # leftovers of a crashed run
            st = os.lstat(d)
            if stat.S_ISDIR(st.st_mode) and time.time() - st.st_mtime > STALE_TMP_SECONDS:
                shutil.rmtree(d, ignore_errors=True)
        return r

    def _call(self, req: dict, rec: dict) -> dict:
        p, key = self.principal, f"factory:{req['request_id']}:{rec['request_sha256'][:16]}:{rec['attempt']}"
        rec["call_id"] = key
        caller = {k: p[k] for k in ("tenant_id", "actor_kind", "actor_id", "session_id", "on_behalf_of", "agent_id",
                                    "run_id", "thread_id", "token_id") if p.get(k) is not None}
        body = {"kind": "request", "contract_version": "0.3.0", "call_id": key, "idempotency_key": key,
                "caller": dict(caller, correlation_id=req["request_id"], role_ids=list(p.get("role_ids", []))),
                "tier": TIER, "purpose": PURPOSE, "prompt_version": PROMPT_VERSION,
                "blocks": [{"content_id": PROMPT_BLOCK, "trust": "platform", "data_class": "C0"},
                           {"content_id": "request", "trust": "untrusted", "role": "user", "turn": 0, "data_class": "C1",
                            "source": f"factory_request:{req['request_id']}", "text": json.dumps(req, sort_keys=True, ensure_ascii=False)}],
                "max_output_tokens": MAX_OUT, "min_output_tokens": MIN_OUT, "accepts_untrusted": True,
                "thread_tainted": True, "locale": req["locale"], "metadata": {"feature": "factory.draft"}}
        try:
            reply = self.port.complete(body)
        except Exception as exc:                    # any port failure is a refusal: fail closed
            raise Refused(MODEL_REFUSED, f"{getattr(exc, 'code', 'port_error')}:{getattr(exc, 'reason', '')}",
                          "model_refused")
        if not isinstance(reply, dict):
            raise Refused(MALFORMED, "incomplete_reply")
        rec["replayed"] = reply.get("replayed") is True    # a stored reply (24 h) is replayed, not a new call (L2)
        rec["model"] = {"tier": reply.get("tier"), "prompt_version": PROMPT_VERSION, "call_id": key,
                        "meter_event_id": reply.get("meter_event_id")}   # model id: in the meter event, by design
        if reply.get("kind") != "reply" or reply.get("stop_reason") != "end" or not isinstance(reply.get("text"), str):
            raise Refused(MALFORMED, "incomplete_reply")
        if reply.get("tier") != TIER or not isinstance(reply.get("meter_event_id"), str) or not reply["meter_event_id"]:
            raise Refused(MALFORMED, "untraceable_reply")
        return reply

    def _write(self, root: Path, name: str, manifest: dict, files: list) -> Path:
        tmp = root / f".tmp-{name}-{secrets.token_hex(6)}"
        comp = tmp / "component"
        comp.mkdir(parents=True, exist_ok=False)
        try:
            comp = comp.resolve()
            for rel, content in [("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"), *files]:
                target = (comp / rel).resolve()
                if comp not in target.parents:      # belt and braces after check_relpath and _layout
                    raise Refused(OUTSIDE, "path_outside_sandbox")
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target, "x", encoding="utf-8") as fh:
                    fh.write(content)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        return tmp
