"""Promotion of a factory draft to a candidate component by a human reviewer (BPL-017; ADR-0034, ADR-0065 item 7).

The drafter writes drafts to a sandbox; this module is the only step that turns one into a candidate. A candidate is
still `certification.level: draft` (its tests never ran: no OS sandbox before INF-014) and lives in a caller-given
candidates root outside the repo, never `components/` or the library. Fail closed, every outcome audited:
- the reviewer is the verified principal (platform staff, a human user, MFA satisfied, holding the
  `component_reviewer` role: `factory.review`, Q-470), never a call argument;
- the reviewer is not the requester, compared after NFKC, trimming and casefold; the requester comes from the trusted
  `drafted` audit record (looked up by the caller in the audit store), never from `draft.json`, which sits in the
  writable sandbox and must equal that record;
- the reviewer is a third person: neither of the two who approved the request (Q-420), read from the sealed record;
- the review names the manifest and file hashes the reviewer saw; the draft is copied once into a fresh folder with
  `scan.copy_component` (no symlinks, special files or traversal), hashed there, and that same copy is moved into
  place, so a change after review (an edited, added or removed file) is refused and nothing is copied blindly;
- the approval behind the draft is read again from the host's BPL-016 store just before the `pending` record, just before
  the move and right after it, and it must be the one the draft names (`PRM-009`); the copy of it in the audit record is never enough;
- order: a `pending` audit record before anything is placed, then the move, then the final `candidate` record; if the
  sink fails the candidate is removed; if the sink is down altogether, `promote()` raises.
A draft is promoted at most once per candidates root: an existing target is refused before the move, and the move
itself fails on a non-empty target (a racing empty folder may be replaced; it holds nothing). Once a candidate is moved
out of that root, only the host can stop a second promotion, by checking the audit store for an earlier `candidate`
record of the draft.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from component_request import ComponentRequests

from .approval import (CLOCK_RE, DELEGATION_KEYS, REPO, STAFF_REALM, Refused, _raise, _safe, approved_record, check_now,
                       person, record_version)
from .drafting import COMPONENT, TESTS, _sha
from .errors import FacError
from .labels import labels_for
from .scan import copy_component
from .vet import _no_duplicates

(NO_REVIEWER, SELF_REVIEW, CHANGED, NOT_FOUND, EXISTS, SANDBOX, INVALID, INTERNAL, NO_APPROVAL) = (
    f"PRM-{i:03d}" for i in range(1, 10))
DRAFT_RE, SHA_RE = re.compile(r"crq_[a-z0-9_]{1,40}-[0-9a-f]{8}"), re.compile(r"[0-9a-f]{64}")
REVIEW_KEYS = {"draft", "manifest_sha256", "files_sha256"}
REVIEWER_ROLE = "component_reviewer"                 # `factory.review` maps to this role only (Q-470)
MAX_DRAFT_JSON_BYTES = 256_000
# What must still be true of the approval. Not the seal or key id: a reseal under a new key changes both, not the approval.
APPROVAL_KEYS = ("id", "version", "draft_digest", "approved_by", "approved_at", "decided_by_event")
STALE_TMP_SECONDS = 3600


@dataclass
class Outcome:
    status: str                 # promoted | refused
    code: str | None
    reason: str | None
    record: dict
    candidate_dir: Path | None = None

    @property
    def labels(self) -> dict:
        """What to show: {"en": ..., "ar": ...}, the problem and the way out."""
        return labels_for(self.status, self.code, self.reason)


def manifest_sha(component: Path) -> str:
    """The drafter's manifest hash: canonical JSON of the parsed manifest; duplicate keys are refused."""
    return _sha(json.loads((component / "manifest.json").read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates))


def files_sha(component: Path) -> str:
    """The drafter's files hash over every file but manifest.json: an added or removed file changes it too, and a
    folder that holds no file (such as an empty `.git/hooks`) is refused, since the hash cannot see it."""
    out = []
    for root, dirs, names in os.walk(component, onerror=_raise, followlinks=False):
        dirs.sort()
        if not dirs and not names and Path(root) != component:
            raise ValueError("empty folder")
        for n in sorted(names):
            p = Path(root) / n
            rel = p.relative_to(component).as_posix()
            if rel != "manifest.json":
                out.append([rel, hashlib.sha256(p.read_bytes()).hexdigest()])
    return _sha(sorted(out))


def _read_record(path: Path) -> dict:
    """`draft.json` sits in the writable sandbox: open it without following a symlink or blocking on a FIFO, require a
    regular file and cap the size, so a planted file cannot hang promotion before its audit record."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        with os.fdopen(fd, "rb") as fh:
            fd = None
            data = fh.read(MAX_DRAFT_JSON_BYTES + 1)
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_DRAFT_JSON_BYTES:
        raise ValueError("too big")
    return json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicates)


def _dir(path: Path, code: str, reason: str) -> Path:
    """A real folder (not a symlink) outside the repo."""
    p = Path(path)
    if p.is_symlink() or not p.is_dir():
        raise Refused(code, reason)
    r = p.resolve()
    if r == REPO or REPO in r.parents:
        raise Refused(SANDBOX, "root_in_repo")
    return r


def _sweep(root: Path) -> None:
    """Remove temp folders of a crashed run, as the drafter does."""
    for d in root.glob(".tmp-*"):
        st = os.lstat(d)
        if stat.S_ISDIR(st.st_mode) and time.time() - st.st_mtime > STALE_TMP_SECONDS:
            shutil.rmtree(d, ignore_errors=True)


@dataclass
class Promoter:
    """`principal` is the verified reviewer identity the host builds from live claims. `drafted(name)` returns the final
    `drafted` audit record of that draft from the audit store (None if unknown, or if a later record of the same
    `call_id` refused it). `audit` receives one record per
    outcome. `source` is the host's BPL-016 store, as for the drafter. The host builds one Promoter per request from live
    claims, so staff and MFA status are current.
    A consumer trusts a candidate only when the latest `factory.promotion` record of the draft is `candidate`: a sink
    that stores the `candidate` record and then raises leaves `candidate` followed by `refused` (the candidate removed).
    `promotion.json` is a copy."""
    principal: dict | None
    sandbox_root: Path
    candidates_root: Path
    drafted: Callable[[str], dict | None]
    audit: Callable[[dict], object]
    source: ComponentRequests

    def _check_approval(self, d: dict, name: str) -> None:
        """Read the BPL-016 record again (seal, digest, human decision, library) and require the approval the draft names."""
        try:
            live = approved_record(self.source, d["record_id"])
        except Refused as exc:
            raise Refused(NO_APPROVAL, exc.reason, hits=exc.hits)
        want = record_version(live)
        if any(d["approved_record"].get(k) != want[k] for k in APPROVAL_KEYS) \
                or name.rsplit("-", 1)[0] != f"crq_{live['request_key']}":
            raise Refused(NO_APPROVAL, "approval_not_for_this_draft")
        if person(self.principal["actor_id"]) in {person(a) for a in want["approved_by"]}:
            raise Refused(SELF_REVIEW, "reviewer_is_approver")

    def promote(self, review, now: str) -> Outcome:
        p = self.principal if isinstance(self.principal, dict) else {}
        rec = {"type": "factory.promotion", "at": _safe(now, CLOCK_RE), "draft": None, "part": None, "record_id": None, "approved_record": None,
               "request_id": None, "component_id": None,
               "requester": None, "reviewer": None, "reviewer_role": None, "reviewer_tenant_id": None, "manifest_sha256": None,
               "files_sha256": None, "candidate_dir": None, "promoted": False, "level": "draft", "hits": []}
        tmp = placed = None
        try:
            rec.update(reviewer=p.get("actor_id") if isinstance(p.get("actor_id"), str) else None,
                       reviewer_tenant_id=p.get("tenant_id") if isinstance(p.get("tenant_id"), str) else None)
            if not person(p.get("actor_id")) or p.get("realm") != STAFF_REALM or p.get("actor_kind") != "user" \
                    or p.get("mfa_satisfied") is not True or any(p.get(k) is not None for k in DELEGATION_KEYS):
                raise Refused(NO_REVIEWER, "verified_staff_reviewer_required")
            roles = p.get("role_ids")
            if not isinstance(roles, list) or not all(type(r) is str for r in roles) or REVIEWER_ROLE not in roles:
                raise Refused(NO_REVIEWER, "component_reviewer_role_required")
            rec["reviewer_role"] = REVIEWER_ROLE
            if not isinstance(review, dict) or set(review) != REVIEW_KEYS or not isinstance(review["draft"], str) \
                    or not DRAFT_RE.fullmatch(review["draft"]) \
                    or not all(isinstance(review[k], str) and SHA_RE.fullmatch(review[k])
                               for k in ("manifest_sha256", "files_sha256")):
                raise Refused(INVALID, "review_shape")
            name = review["draft"]
            rec["draft"] = name
            d = self.drafted(name)
            if not isinstance(d, dict) or d.get("type") != "factory.draft" or d.get("status") != "draft" \
                    or d.get("outcome") != "drafted" or not isinstance(d.get("draft_dir"), str) \
                    or d.get("part") not in (COMPONENT.name, TESTS.name) \
                    or Path(d["draft_dir"]).name != name or not person(d.get("requester")) \
                    or not all(isinstance(d.get(k), str) for k in ("manifest_sha256", "files_sha256", "record_id")) \
                    or not isinstance(d.get("approved_record"), dict) or d["approved_record"].get("id") != d["record_id"]:
                raise Refused(NOT_FOUND, "no_drafted_record")
            rec.update(part=d["part"], record_id=d.get("record_id"), approved_record=d.get("approved_record"),   # the approval behind the draft
                       request_id=d.get("request_id"), component_id=d.get("component_id"), requester=d["requester"],
                       manifest_sha256=d["manifest_sha256"], files_sha256=d["files_sha256"])
            check_now(now, d["at"], INVALID)
            if person(p["actor_id"]) == person(d["requester"]):
                raise Refused(SELF_REVIEW, "reviewer_is_requester")
            if (review["manifest_sha256"], review["files_sha256"]) != (d["manifest_sha256"], d["files_sha256"]):
                raise Refused(CHANGED, "review_not_for_this_draft")
            src = _dir(self.sandbox_root, SANDBOX, "sandbox_root_missing") / name
            dst_root = _dir(self.candidates_root, SANDBOX, "candidates_root_missing")
            if dst_root == src.parent or src.parent in dst_root.parents or dst_root in src.parent.parents:
                raise Refused(SANDBOX, "candidates_root_overlaps_sandbox")
            _sweep(dst_root)
            if os.path.islink(src) or not src.is_dir():
                raise Refused(NOT_FOUND, "draft_missing")
            try:
                on_disk = _read_record(src / "draft.json")
            except (OSError, ValueError, RecursionError):
                raise Refused(CHANGED, "draft_record_changed")
            if on_disk != d:
                raise Refused(CHANGED, "draft_record_changed")
            final = dst_root / name
            if os.path.lexists(final):
                raise Refused(EXISTS, "already_promoted")
            tmp = dst_root / f".tmp-{name}-{secrets.token_hex(6)}"
            (tmp / "component").mkdir(parents=True)
            try:
                copy_component(src / "component", tmp / "component")
                seen = (manifest_sha(tmp / "component"), files_sha(tmp / "component"))
            except (FacError, OSError, ValueError, RecursionError):
                raise Refused(CHANGED, "draft_content_unreadable_or_special")
            if seen != (d["manifest_sha256"], d["files_sha256"]):
                raise Refused(CHANGED, "draft_changed_after_review")
            self._check_approval(d, name)               # at the point of use: the approval itself, not the audit's copy
            rec.update(outcome="promoted", status="candidate", code=None, reason=None, promoted=True,
                       candidate_dir=str(final))
            self.audit(copy.deepcopy(dict(rec, outcome="pending", status="pending", promoted=False)))
            (tmp / "promotion.json").write_text(json.dumps(rec, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
            if (manifest_sha(tmp / "component"), files_sha(tmp / "component")) != seen:     # the copy, after that write
                raise Refused(CHANGED, "draft_changed_after_review")
            self._check_approval(d, name)               # again: the audit write above can take long
            try:
                os.rename(tmp, final)                   # one atomic move; fails on a non-empty target (POSIX)
            except OSError:
                raise Refused(EXISTS, "already_promoted")
            tmp, placed = None, final
            self._check_approval(d, name)               # once it is in place: a change just before the move takes it back
            self.audit(copy.deepcopy(rec))              # a failing sink removes the candidate (finally below)
            placed = None
            return Outcome("promoted", None, None, rec, final)
        except Refused as exc:
            rec.update(outcome="refused", status="refused", code=exc.code, reason=exc.reason, hits=exc.hits,
                       promoted=False, candidate_dir=None)
        except Exception as exc:                        # fail closed: any crash is a refusal with an audit record
            rec.update(outcome="refused", status="refused", code=INTERNAL, reason=type(exc).__name__, promoted=False,
                       candidate_dir=None)
        finally:
            for x in (tmp, placed):
                try:
                    if x is not None and os.path.lexists(x) and not stat.S_ISLNK(os.lstat(x).st_mode):
                        shutil.rmtree(x, ignore_errors=True)
                except OSError:
                    pass
                if x is not None and os.path.lexists(x) and rec.get("code") is not None:
                    rec["leftover"] = str(x)        # removal failed: the record says so
        self.audit(copy.deepcopy(rec))
        return Outcome("refused", rec["code"], rec["reason"], rec)
