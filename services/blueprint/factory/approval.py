"""The one gate every AI draft passes (BPL-017, ADR-0065): who asks, which approved record, is it still approved.

`drafting.py` runs it before the model is asked and reads the record again before a draft is kept; `promotion.py` runs it
again before a draft becomes a candidate. Every part of drafting goes through it, `codegen` too. Fails closed: anything
that cannot be read or trusted is `Refused` with a stable code (texts in `labels.json`)."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from component_request import ComponentRequests, RequestError
from component_request import codes as C
from component_request.pipeline import APPROVERS
from component_request.text import hidden

REPO = Path(__file__).resolve().parents[3]

(INVALID, INJECTION, RIGID, UNPROVEN, MODEL_REFUSED, MALFORMED, OUTSIDE, MANIFEST, SANDBOX, INTERNAL, PER_CLIENT,
 PERSONAL, CHECK_FAILED, RESERVED_ID, NOT_STAFF, NO_RECORD, NOT_APPROVED, SEAL_INVALID, SUPERSEDED,
 UNREADABLE) = (f"FDR-{i:03d}" for i in range(1, 21))
# What a BPL-016 read raises -> the named cause. A wrong key and a later change look the same to a keyed seal.
READ_ERRORS = {C.NOT_FOUND: (NO_RECORD, "record_not_found"),
               C.INTEGRITY: (SEAL_INVALID, "wrong_key_or_changed_after_sealing"),
               C.DRAFT_TAMPERED: (SEAL_INVALID, "draft_changed_after_sealing"),
               C.NOT_LATEST: (SEAL_INVALID, "older_copy_put_back"),
               C.RECORD_INVALID: (UNREADABLE, "record_malformed")}
LIBRARY_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError)     # a manifest nobody can read
STAFF_REALM = "staff"     # identity Realm.STAFF (services/control-plane/identity/models.py); Q-600: staff only for now
DELEGATION_KEYS = ("agent_id", "on_behalf_of")      # an agent run or a delegated session: neither drafts nor promotes
ID_RE, CID_RE = re.compile(r"crq_[a-z0-9_]{1,40}"), re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}")
REF_RE, RECORD_RE = re.compile(r"[a-z][a-z0-9_]{1,63}"), re.compile(r"CR-[0-9a-f]{16}")
CLOCK_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class Refused(Exception):
    def __init__(self, code: str, reason: str, status: str = "refused", hits=()):
        super().__init__(f"{code}:{reason}")
        self.code, self.reason, self.status, self.hits = code, reason, status, sorted(hits)


def _safe(v, pattern):
    """An unvalidated request field reaches the audit record only if it already matches the schema pattern (L7)."""
    return v if isinstance(v, str) and pattern.fullmatch(v) else None


def each(*checks):
    """The refusals of these checks, all of them: each check returns nothing or raises `Refused`."""
    for check in checks:
        try:
            check()
        except Refused as exc:
            yield exc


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


def existing_names() -> set[str]:
    """Every component id and capability already in components/. A manifest that cannot be read is `Refused`, as in
    `covered_by`: a raw error would leave the approver without any list of warnings (`foresee.py`)."""
    out = set()
    try:
        for p in (REPO / "components").rglob("manifest.json"):
            m = json.loads(p.read_text(encoding="utf-8"))
            out.update(n.strip() for n in (m["id"], *(x["capability"] for x in m.get("provides", []))))
    except LIBRARY_ERRORS:
        raise Refused(UNREADABLE, "library_unreadable")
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
    except LIBRARY_ERRORS:
        raise Refused(UNREADABLE, "library_unreadable")
    if taken and not found:
        raise Refused(RESERVED_ID, "reserved_or_existing_component_id", hits=taken)
    return sorted(found)


def library_problems(need: dict, cid: str):
    """Why the library as it is now stands in the way of this need and component id, or nothing."""
    def uncovered():
        covering = covered_by(need, cid)
        if covering:
            raise Refused(SUPERSEDED, "library_covers_the_need", hits=covering)
    yield from each(uncovered)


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
    # the store bars them at each approval; judged again here from the record and its history, by the same rule
    if {person(a["by"]) for a in given} & {person(x) for x in ComponentRequests._involved(r, approving=True)}:
        raise Refused(NOT_APPROVED, "approver_took_part")
    try:
        founders = ComponentRequests.founder_ids(source)          # today's list: a founder who left no longer counts
    except RequestError:
        raise Refused(NOT_APPROVED, "founder_list_unreadable")
    if not founders & {a["by"].lower() for a in given}:
        raise Refused(NOT_APPROVED, "founder_approval_needed")
    # every text of the record: the model reads only what the approvers could see. The store lets none in; this one is older
    if hidden(r):
        raise Refused(NOT_APPROVED, "hidden_text")
    for problem in library_problems(r["need"], r["draft"]["manifest"]["id"]):
        raise problem
    return r


def record_version(r: dict) -> dict:
    """Which record, and which version of it, a draft came from. The seal covers the whole record. `decided_by_event` is the
    number of the history event that approved it (`approved_record` checks that it is the last one): an approval given after
    a withdrawal is another approval, also with the same draft, people and time."""
    return {"id": r["id"], "version": r["draft"]["manifest"]["version"], "draft_digest": r["draft_digest"],
            "seal": r["seal"], "key_id": r["key_id"], "approved_by": [a["by"] for a in r["approvals"]], "approved_at": r["decision"]["at"],
            "decided_by_event": r["history"][-1]["seq"]}
