"""PLT-028, Q-1028 option A (both founders, 2026-12-28): the one narrow release of a file the drain read but could not
prove whole, or a damaged file set aside (gateway-audit-spool.md 7.4 step 3a). Without it, `destroy` refuses such a
file as #1145 built it, and the main file's `-wal` with no commit too; nothing else gets easier to destroy.

A gap is one thing that keeps the file from being proven whole, by name: `corrupt` (a `.corrupt` marker, 7.3),
`not_drained` (only beside `corrupt` and with no drain report: the drain refuses such a file), `wal_absent`,
`late_file_not_read:not_drained`, `late_wal_absent` and `late_main_absent` (only beside `not_drained`),
`log_tail:<tail>` (the main `-wal` read to `unread_bytes`, `not_walked` or `no_commit`), `late_file_not_read:<why>`,
`late_log_tail:<tail>` and `late_rows_limit:<limit>` (the late file, from the drain's report), and `owner_unread`
(only beside `not_drained`: the owner row of the main file cannot be read, so the instance is the caller's claim and
the release names the folder). `destroy` finds them in the same order and with the same reasons as before;
`release_facts` hands the same list, the files' digests and the joined digest to the people who sign, under the same
locks, changing nothing.

A release is two `FounderSignoff`s, one per founder of `RELEASE_SIGNERS`, each with its own written reference and
time, both naming the same instance, stream, file name, joined digest (`file_guard.joined_digest`, the drain's
`files`), gaps, folder (with `owner_unread` only) and what is kept: `sealed_copy` (the reference and SHA-256 of a
sealed copy that already exists, which must be the released digest) or `note` (the gaps are the note; it goes to the
platform stream and into the `.destroying` marker and the tombstone). A note is enough only for the gaps in
`NOTE_COVERS`; every other gap, and any name it does not know, needs a sealed copy. Who signed, that the two writings
are genuine and distinct, the times, and that the sealed copy exists are facts the caller (the ADR-0040 workflow)
proves; the spool checks their shape and match only (references compared case-folded). It is a second requirement
beside the deprovisioning approval, never instead of it, and covers the gaps it names only: other gaps, other files,
or the same file changed are refused by name.

Our readings, provisional (P), the strict side where the founders' answer is silent: the signers are a fixed list in
code; one writing signed by both is refused; a release is good for `RELEASE_MAX_AGE` from its older signature for a
run that still finds the main file (a run after the main file is gone is bound by the marker instead); a note covers
`log_tail:no_commit` and `late_log_tail:no_commit` (every entry still there was read, a copy keeps nothing more); a
resumed run of a release kept as a sealed copy is refused while the storage is missing. Both founders' answer (7.4
step 3a): a file never drained, and any file with entries that may be unread, may only be released with a
sealed copy, since it may hold undelivered rows of tenants that have not left; until the storage for such a copy
exists (`SEALED_COPY_STORAGE`), every release kept as a sealed copy is refused (`release_no_sealed_copy_storage`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import hashlib
import json
import os
import re
from typing import Any

from .constants import FILE_NAMES

RELEASE_SIGNERS = ("founder:eldon", "founder:partner")  # (P) who may release; a change is a reviewed code change
RELEASE_MAX_AGE = timedelta(days=7)  # (P)
KEPT = ("sealed_copy", "note")
GAP_MAX_CHARS, GAPS_MAX = 96, 8  # the marker stays small (`file_guard.MARKER_MAX_BYTES`)
_TIME = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z"  # `spool._utc_ms`, ASCII digits only
_HEX = r"[0-9a-f]{64}"
_AGREED = ("instance_id", "stream", "file_name", "sha256", "gaps", "kept", "copy_reference", "copy_sha256", "folder")
FOLDER_MAX_CHARS = 4096
# The one table of what a note covers (7.4 step 3a; both founders: a note only when every entry was read): `corrupt`
# beside a finished drain that read every entry (never drained, it comes with `not_drained`), and, our reading (P),
# nothing after the last commit to keep (`no_commit`). Every other gap, and a name not here, needs a sealed copy.
NOTE_COVERS = frozenset({"log_tail:no_commit", "late_log_tail:no_commit", "corrupt"})
# Both founders: until the protected storage for a sealed copy exists, the software refuses a release kept as one. No
# market has it yet. No argument, setting or caller opens this; a change is a reviewed code change (as RELEASE_SIGNERS).
# One switch for all markets: true only once every market where a spool runs has it; else make the gate per market.
SEALED_COPY_STORAGE = False


class ReleaseRefused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class FounderSignoff:
    """One founder's writing, as the workflow verified it: never a person's name, a staff-subject-like reference."""

    founder: str  # one of RELEASE_SIGNERS
    reference: str  # the writing's id (a comment, a signed record)
    issued: str  # when it was written, UTC text as the spool's clock
    instance_id: str
    stream: str
    file_name: str
    sha256: str  # `file_guard.joined_digest` of the files, as `release_facts` gives it
    gaps: tuple[str, ...]
    kept: str  # sealed_copy or note
    copy_reference: str = ""  # sealed_copy: where the sealed copy is recorded
    copy_sha256: str = ""  # sealed_copy: its digest, the same joined digest
    folder: str = ""  # with `owner_unread` only: the folder as the inventory names it (the directory given to destroy)


@dataclass(frozen=True)
class FileRelease:
    signoffs: tuple[FounderSignoff, ...]


@dataclass(frozen=True)
class ReleaseFacts:
    """What the founders sign: the stream's file, each digested file's digest, their joined digest and the gaps."""

    file_name: str
    parts: dict[str, str]
    sha256: str
    gaps: tuple[str, ...]
    folder: str = ""  # with `owner_unread` only: compare it with the inventory's folder of the instance


def release_id(release: FileRelease) -> str:
    rows = sorted(({**asdict(s), "gaps": sorted(s.gaps)} for s in release.signoffs), key=lambda r: r["founder"])
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def check_shape(release: Any, instance_id: str, stream: str, subject: Any) -> None:
    """Everything a release says about itself and the file it names, before any file is read. `subject` is
    `reconcile._staff_subject`."""
    if not isinstance(release, FileRelease) or not isinstance(release.signoffs, tuple) \
            or not all(isinstance(s, FounderSignoff) and _whole(s, subject) for s in release.signoffs):
        raise ReleaseRefused("release_malformed")
    founders = [s.founder for s in release.signoffs]
    if any(f not in RELEASE_SIGNERS for f in founders):
        raise ReleaseRefused("release_founder_unknown")
    if len(set(founders)) != len(founders):
        raise ReleaseRefused("release_founder_twice")
    if sorted(founders) != sorted(RELEASE_SIGNERS):
        raise ReleaseRefused("release_needs_both_founders")
    if len({s.reference.casefold() for s in release.signoffs}) != len(founders):
        raise ReleaseRefused("release_same_reference")
    first = release.signoffs[0]
    if any(_agreed(s) != _agreed(first) for s in release.signoffs):
        raise ReleaseRefused("release_signoffs_differ")
    if (first.instance_id, first.stream, first.file_name) != (instance_id, stream, FILE_NAMES.get(stream)):
        raise ReleaseRefused("release_for_another_file")
    if first.kept == "sealed_copy":
        if not subject(first.copy_reference) or first.copy_sha256 != first.sha256:
            raise ReleaseRefused("release_copy_differs")
    elif first.copy_reference or first.copy_sha256:
        raise ReleaseRefused("release_copy_differs")
    if ("owner_unread" in first.gaps) != bool(first.folder):
        raise ReleaseRefused("release_folder_differs")
    if first.kept != "sealed_copy" and any(g not in NOTE_COVERS for g in first.gaps):
        raise ReleaseRefused("release_needs_sealed_copy")
    if first.kept == "sealed_copy" and SEALED_COPY_STORAGE is not True:
        raise ReleaseRefused("release_no_sealed_copy_storage")  # every run, a resumed one too


def check_match(release: FileRelease, *, sha256: str, gaps: list[str], now: str, folder: str) -> None:
    """The release against the files, gaps and folder found now, under the locks."""
    first = release.signoffs[0]
    if first.folder and first.folder != folder:
        raise ReleaseRefused("release_folder_differs")
    if first.sha256 != sha256:
        raise ReleaseRefused("release_files_changed")  # also every release of an older state of the file
    if sorted(first.gaps) != sorted(gaps):
        raise ReleaseRefused("release_gaps_differ")
    try:
        at = _parse(now)
    except ValueError:
        raise ReleaseRefused("release_clock_unknown") from None
    times = [_parse(s.issued) for s in release.signoffs]
    if max(times) > at:
        raise ReleaseRefused("release_from_the_future")
    if min(times) < at - RELEASE_MAX_AGE:
        raise ReleaseRefused("release_too_old")


def note(release: FileRelease) -> dict[str, Any]:
    """What `.destroying` and the tombstone keep: the release's id, gaps, kept form and copy."""
    first = release.signoffs[0]
    return {"id": release_id(release), "gaps": sorted(first.gaps), "kept": first.kept,
            "copy_reference": first.copy_reference, "copy_sha256": first.copy_sha256}


def note_whole(content: Any) -> bool:
    """A marker's `release` part as `note` writes it (None: no release)."""
    if content is None:
        return True
    return isinstance(content, dict) and set(content) == {"id", "gaps", "kept", "copy_reference", "copy_sha256"} \
        and isinstance(content["id"], str) and re.fullmatch(_HEX, content["id"]) is not None \
        and _gaps_ok(content["gaps"]) and content["kept"] in KEPT \
        and isinstance(content["copy_reference"], str) and len(content["copy_reference"]) <= 128 \
        and isinstance(content["copy_sha256"], str) and (content["copy_sha256"] == ""
                                                         or re.fullmatch(_HEX, content["copy_sha256"]) is not None)


def told(release: FileRelease) -> dict[str, Any]:
    """The platform stream's record of the release (6.8): both founders with their writing, and the note."""
    return {**note(release), "sha256": release.signoffs[0].sha256, "folder": release.signoffs[0].folder,
            "founders": sorted(f"{s.founder}={s.reference}@{s.issued}" for s in release.signoffs)}


def _agreed(s: FounderSignoff) -> tuple:
    return tuple(sorted(s.gaps) if f == "gaps" else getattr(s, f) for f in _AGREED)


def _whole(s: FounderSignoff, subject: Any) -> bool:
    text = (s.founder, s.reference, s.issued, s.instance_id, s.stream, s.file_name, s.sha256, s.kept,
            s.copy_reference, s.copy_sha256, s.folder)
    return all(isinstance(t, str) for t in text) and subject(s.reference) \
        and (s.folder == "" or (os.path.isabs(s.folder) and len(s.folder) <= FOLDER_MAX_CHARS)) \
        and re.fullmatch(_TIME, s.issued) is not None and re.fullmatch(_HEX, s.sha256) is not None \
        and s.kept in KEPT and isinstance(s.gaps, tuple) and _gaps_ok(list(s.gaps)) and _parses(s.issued)


def _gaps_ok(gaps: Any) -> bool:
    return isinstance(gaps, list) and 0 < len(gaps) <= GAPS_MAX \
        and all(isinstance(g, str) and 0 < len(g) <= GAP_MAX_CHARS for g in gaps) and len(set(gaps)) == len(gaps)


def _parse(text: str) -> datetime:
    if not isinstance(text, str) or re.fullmatch(_TIME, text) is None:
        raise ValueError(text)
    return datetime.fromisoformat(text)


def _parses(text: str) -> bool:
    try:
        _parse(text)
    except ValueError:
        return False
    return True


def gap_text(name: str) -> str:
    """A gap from a report's field, bounded (the drain's words are the spool's own, never a customer's)."""
    return name[:GAP_MAX_CHARS]
