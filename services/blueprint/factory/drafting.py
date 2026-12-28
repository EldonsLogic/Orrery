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
named reviewer who is neither the requester nor an approver (ADR-0034, Q-420). Every outcome, including an internal
error, is one audit record.
AI drafts two parts: a component (`draft`), and the tests and translations of an approved one (`draft_tests`, `codegen/`).
Both take the one path `_run`: the same staff check, approval, call, checks, audit and second read (ADR-0065).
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
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from jsonschema import Draft202012Validator

from component_request import ComponentRequests, policy
from component_request.text import fold, injection, per_client, personal_data
from registry.admission import admit
from registry.store import RawManifest

from . import codegen, prompts
from .approval import (CHECK_FAILED, CID_RE, CLOCK_RE, DELEGATION_KEYS, ID_RE, INJECTION, INTERNAL, INVALID, MALFORMED,
                       MANIFEST, MODEL_REFUSED, NO_RECORD, NOT_APPROVED, NOT_STAFF, OUTSIDE, PER_CLIENT, PERSONAL, RECORD_RE, REF_RE,
                       REPO, RESERVED_ID, RIGID, SANDBOX, SEAL_INVALID, STAFF_REALM, SUPERSEDED, UNPROVEN, UNREADABLE, Refused,
                       _safe, approved_record, check_now, each, existing_names, person, record_version)  # noqa: F401
from .errors import FacError
from .labels import labels_for
from .runner import check
from .scan import check_relpath
from .vet import (ENGINE_NAMED, _deny, _layout, _no_duplicates, _no_engine, _no_hostile, _strings, rigid_hits,
                  unverified)  # noqa: F401

REQUEST_SCHEMA = Draft202012Validator(json.loads(Path(__file__).with_name("request.schema.json").read_text("utf-8")))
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
STALE_TMP_SECONDS = 3600
VERSION_RE = re.compile(r"(?<![\d.])\d{1,3}\.\d{1,3}\.\d{1,3}(?![\d.])")      # 15.126.0: a row of them reads like a phone number
PARAM_TYPES = {"string": "text", "enum": "select"}       # other manifest parameter types are never plain here


@dataclass
class Outcome:
    status: str                 # drafted | refused | model_refused
    code: str | None
    reason: str | None
    record: dict
    draft_dir: Path | None = None

    @property
    def requires_human_review(self) -> bool:
        """Always true (Eldon, PR #480): a draft is unread model output until a named third person promotes it."""
        return True

    @property
    def labels(self) -> dict:
        """What to show: {"en": ..., "ar": ...}, the problem and the way out."""
        return labels_for(self.status, self.code, self.reason)


def _sha(doc) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def request_of(r: dict) -> dict:
    """The drafting request, built only from what was approved (`approved_record` holds the decision to this need). No
    tenant reference or evidence is copied."""
    m, need = r["draft"]["manifest"], r["need"]
    return {"request_id": f"crq_{r['request_key']}", "component_id": m["id"], "need": {"kind": need["kind"], "ref": need["ref"]},
            "title": m["name"]["en"], "description": m["description"], "locale": "en"}


def request_problems(req):
    """Every reason to refuse the request, in order. `check_request` stops at the first; a person who is asked to approve
    sees them all (`foresee.py`)."""
    if not isinstance(req, dict) or next(REQUEST_SCHEMA.iter_errors(req), None) is not None:
        yield Refused(INVALID, "schema")
        return                                                    # nothing below can read it
    cid, ref = req["component_id"], req["need"]["ref"]
    if not (ID_RE.fullmatch(req["request_id"]) and CID_RE.fullmatch(cid) and REF_RE.fullmatch(ref)):
        yield Refused(INVALID, "schema")                          # the schema's `$` lets a line break at the end through
    text = [req["title"], req["description"]]
    if any(injection(t) or injection(fold(t)) for t in text):
        yield Refused(INJECTION, "instruction_like_text")
    if any(per_client(t) for t in text):
        yield Refused(PER_CLIENT, "per_client_wording")
    if any(personal_data(t) for t in text):
        yield Refused(PERSONAL, "personal_data_or_secret")
    yield from each(lambda: _no_engine(*text, cid, ref), lambda: _deny(RIGID, *text, cid, ref))
    if policy.identifier_hits(cid) or policy.identifier_hits(ref):
        yield Refused(RIGID, "route_to_human", hits=policy.identifier_hits(cid) + policy.identifier_hits(ref))
    if policy.classify(req["need"]["kind"], ref)[0] != "plain":
        yield Refused(UNPROVEN, "route_to_human")
    try:
        names = existing_names()
    except Refused as exc:
        yield exc
        return
    if cid.split(".")[0] in RESERVED_NAMESPACES | {n.split(".")[0] for n in names} or cid in names:
        yield Refused(RESERVED_ID, "reserved_or_existing_component_id")


def check_request(req) -> None:
    for problem in request_problems(req):
        raise problem


def expected_provides(req: dict) -> list:
    art = {"type": req["need"]["kind"], "ref": req["need"]["ref"]}
    if art["type"] == "entity":
        art["riskClass"] = "plain"       # proven by policy.classify on the request, not taken from the model
    return [{"capability": req["component_id"], "artifacts": [art]}]


def _json_fields(rel: str, content: str) -> None:
    """A JSON artifact is closed (JSON_KEYS), has no duplicate keys, every string passes the word lists once decoded,
    and every declared field must be plain (policy.field_verdict), whichever type key it carries."""
    try:
        doc = json.loads(content, object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError):
        raise Refused(MALFORMED, "json_file")
    _no_engine(*_strings(doc))          # decoded, and before any hit that would quote a name from the file
    _no_hostile(MALFORMED, _strings(doc))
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
    # the manifest's `engineCompatibility` names the engine adapter by contract, with version numbers; everything else may not
    texts, code = [*_strings({k: v for k, v in m.items() if k != "engineCompatibility"}), *(r for r, _ in out)], [c for _, c in out]
    _no_engine(*texts, *code)
    _no_hostile(MALFORMED, [*texts, *(VERSION_RE.sub("v", t) for t in _strings(m.get("engineCompatibility")))], code)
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
    _deny(RIGID, *_strings(m), *(c for _, c in out), *paths)
    manifest = dict(unverified(m), id=req["component_id"], kind="configurable", requires=[], owner={"github": owner},
                    licence={"spdx": "LicenseRef-Proprietary"},
                    origin={"source": "component_factory", "requestId": req["request_id"]},
                    certification={"level": "draft", "touchesLedgerOrTax": False, "reviewedBy": []})
    _, issues = admit([RawManifest("manifest.json", manifest)])
    if any(i.is_error for i in issues):
        raise Refused(MANIFEST, "admission:" + ",".join(sorted({i.code for i in issues if i.is_error})))
    return manifest, out


def _request_block(record: dict, req: dict) -> dict:
    return {"content_id": "request", "trust": "untrusted", "role": "user", "turn": 0, "data_class": "C1",
            "source": f"factory_request:{req['request_id']}", "text": json.dumps(req, sort_keys=True, ensure_ascii=False)}


@dataclass(frozen=True)
class Part:
    """What differs between the parts of a component AI drafts. Everything else is one path (`Drafter._run`)."""
    name: str                   # in the audit record, the folder and the call key: two parts never share one
    prompt: tuple               # a key of `prompts.PLATFORM`
    block: Callable             # (record, request) -> the one untrusted block, or Refused before the model is asked
    problems: Callable          # (record) -> every reason `block` would refuse, for a person who is asked to approve
    vet: Callable               # (record, request, reply text, owner) -> (manifest, files), or Refused


COMPONENT = Part("component", prompts.DRAFTER, _request_block, lambda record: (),
                 lambda record, req, text, owner: check_draft(req, text, owner))
TESTS = Part("tests", prompts.CODEGEN, lambda record, req: codegen.block(record), lambda record: codegen.problems(record),
             lambda record, req, text, owner: codegen.vet(record, text))


@dataclass
class Drafter:
    """`port` implements contracts/model-call.md (`complete(request) -> reply`, raises on refusal). `principal` is the
    verified identity the port also holds; the body `caller` only mirrors it. Q-600: only a human platform-staff
    principal may draft (`realm` from the verified identity claims, Realm.STAFF, `mfa_satisfied` True from the same
    claims, and `actor_kind` user); anything else,
    a tenant admin or a principal with no realm included, is refused before any model call. `audit` receives one record per outcome;
    if it raises, no draft is kept. Candidate tests are never run here (no OS sandbox before INF-014). `source` is the
    host's BPL-016 store, which holds the seal key: like the port and the principal it is wired by the host, never named
    in a call.
    A consumer trusts a draft only when the latest `factory.draft` record with its `call_id` is `drafted`: a sink that
    stores the `drafted` record and then raises leaves `drafted` followed by `refused` (the draft removed). `draft.json`
    is a copy. A folder that could not be removed is named in the `refused` record (`leftover`); one left by a process
    that stopped after the move has only its `pending` record. In place, either stops every later call for that
    approval with `draft_exists` until a person deletes it; a `.tmp-` folder is removed by a call an hour later."""
    port: object
    principal: dict
    sandbox_root: Path
    owner: str
    audit: object
    source: ComponentRequests

    def draft(self, record_id: str, now: str, attempt: int = 1) -> Outcome:
        """Draft the component of the approved record `record_id`. A higher `attempt` asks the model again after a refused
        reply (the port replays a stored one for 24 h); one sandbox root never holds two drafts of one approval."""
        return self._run(COMPONENT, record_id, now, attempt)

    def draft_tests(self, record_id: str, now: str, attempt: int = 1) -> Outcome:
        """Draft the tests and translations of the approved draft in `record_id`; its manifest is kept as approved. Same
        gate, same rules for `attempt`, and a folder of its own."""
        return self._run(TESTS, record_id, now, attempt)

    def _run(self, part: Part, record_id: str, now: str, attempt: int) -> Outcome:
        rec = {"type": "factory.draft", "part": part.name, "at": _safe(now, CLOCK_RE), "record_id": None, "approved_record": None, "attempt": None,
               "request_sha256": None, "request_id": None, "component_id": None,
               "tenant_id": None, "requester": None, "owner": self.owner, "call_id": None, "model": None,
               "manifest_sha256": None, "files_sha256": None, "sandbox": None, "hits": [], "draft_dir": None,
               "replayed": False, "reviewed": False, "promotable": False,
               "promotion": "manual only: a named reviewer, not the requester or an approver (ADR-0034, Q-420)"}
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
            rec.update(approved_record=version, request_sha256=_sha([part.name, req, version["draft_digest"], version["decided_by_event"]]),
                       request_id=_safe(req["request_id"], ID_RE), component_id=_safe(req["component_id"], CID_RE))
            check_now(now, version["approved_at"], INVALID)
            check_request(req)
            block = part.block(record, req)
            root = self._root()
            final = root / f"{req['request_id']}-{rec['request_sha256'][:8]}"
            if os.path.lexists(final):                 # before the model call: no spend on a duplicate
                raise Refused(SANDBOX, "draft_exists")
            reply = self._call(part, block, req, rec)
            manifest, files = part.vet(record, req, reply["text"], self.owner)
            rec.update(manifest_sha256=_sha(manifest), files_sha256=_sha(sorted(
                [r, hashlib.sha256(c.encode("utf-8")).hexdigest()] for r, c in files)))
            tmp = root / f".tmp-{final.name}-{secrets.token_hex(6)}"
            self._write(tmp, manifest, files)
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
            self._unchanged(record_id, version)        # read again at the point of use
            try:
                os.mkdir(final)                        # atomic reservation: refused if anything is already there
            except FileExistsError:
                raise Refused(SANDBOX, "draft_exists")
            placed = final
            os.rename(tmp / "component", final / "component")
            os.rename(tmp / "draft.json", final / "draft.json")
            os.rmdir(tmp)
            tmp = None
            self._unchanged(record_id, version)        # and once it is in place: a change just before the move takes it back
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
                    if os.path.lexists(d):
                        rec["leftover"] = str(d)       # removal failed: the record says so
        self.audit(copy.deepcopy(rec))
        return Outcome(rec["outcome"], rec["code"], rec["reason"], rec)

    def _unchanged(self, record_id: str, version: dict) -> None:
        if record_version(approved_record(self.source, record_id)) != version:
            raise Refused(SEAL_INVALID, "record_changed_while_drafting")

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

    def _call(self, part: Part, block: dict, req: dict, rec: dict) -> dict:
        p, key = self.principal, f"factory:{req['request_id']}:{rec['request_sha256'][:16]}:{rec['attempt']}"
        rec["call_id"] = key
        caller = {k: p[k] for k in ("tenant_id", "actor_kind", "actor_id", "session_id", "on_behalf_of", "agent_id",
                                    "run_id", "thread_id", "token_id") if p.get(k) is not None}
        body = {"kind": "request", "contract_version": "0.3.0", "call_id": key, "idempotency_key": key,
                "caller": dict(caller, correlation_id=req["request_id"], role_ids=list(p.get("role_ids", []))),
                "tier": TIER, "purpose": PURPOSE, "prompt_version": part.prompt[0],
                "blocks": [prompts.reference(part.prompt), block],
                "max_output_tokens": MAX_OUT, "min_output_tokens": MIN_OUT, "accepts_untrusted": True,
                "thread_tainted": True, "locale": req["locale"], "metadata": {"feature": "factory.draft", "step": part.name}}
        try:
            reply = self.port.complete(body)
        except Exception as exc:                    # any port failure is a refusal: fail closed
            raise Refused(MODEL_REFUSED, f"{getattr(exc, 'code', 'port_error')}:{getattr(exc, 'reason', '')}",
                          "model_refused")
        if not isinstance(reply, dict):
            raise Refused(MALFORMED, "incomplete_reply")
        rec["replayed"] = reply.get("replayed") is True    # a stored reply (24 h) is replayed, not a new call (L2)
        rec["model"] = {"tier": reply.get("tier"), "prompt_version": part.prompt[0], "call_id": key,
                        "meter_event_id": reply.get("meter_event_id")}   # model id: in the meter event, by design
        if reply.get("kind") != "reply" or reply.get("stop_reason") != "end" or not isinstance(reply.get("text"), str) \
                or reply.get("call_id") != key or reply.get("tool_calls"):       # an answer to this call, and only text
            raise Refused(MALFORMED, "incomplete_reply")
        if reply.get("tier") != TIER or not isinstance(reply.get("meter_event_id"), str) or not reply["meter_event_id"]:
            raise Refused(MALFORMED, "untraceable_reply")
        return reply

    def _write(self, tmp: Path, manifest: dict, files: list) -> None:
        (tmp / "component").mkdir(parents=True, exist_ok=False)
        comp = (tmp / "component").resolve()
        for rel, content in [("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"), *files]:
            target = (comp / rel).resolve()
            if comp not in target.parents:          # belt and braces after check_relpath and _layout
                raise Refused(OUTSIDE, "path_outside_sandbox")
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "x", encoding="utf-8") as fh:
                fh.write(content)
