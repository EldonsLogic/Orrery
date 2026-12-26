"""The rules stamp of a posted UAE Sales Invoice (CMP-046 slice 3e, ADR-0177).

At posting the server records which rule files the tax checks of that same call read, and whether
they really checked: the AE pack, the VAT rate file and the VAT account file. Nothing is read here:
the read functions put the identity of the bytes they read into ``seen`` (a dict made by
``check_before_posting`` for one call), and this module only turns ``seen`` into canonical JSON. A
value from the caller or the document is never read. No file path, name or secret goes in.

Today the pack comes from the repository (``source: "repo"``): ``packFileSha256`` is the SHA-256 of
the pack file's bytes, never called ``contentDigest`` (a repo draft is edited in place);
``contentDigest``, ``publishId`` and ``pinSeq`` stay null until the engine reads a registry pin.

Standard library only; it imports no sibling module (they import it).
"""

from __future__ import annotations

import json
import re
from typing import Any

STAMP_VERSION = 1
# rateCheck: what the posting check did with the VAT rate.
CHECKED = "checked"  # a usable rate was found and a VAT rate other than 0 was compared with it
CHECKED_NO_RATE_ON_INVOICE = "checked_no_rate_on_invoice"  # rate found; no VAT rate other than 0 to compare
NOT_CHECKED_UNSIGNED = "not_checked_rate_file_unsigned"  # the pinned file was read, and it is not signed
PACK_UNREADABLE = "pack_unreadable"  # the AE pack could not be read; the rate file was never opened
RATE_FILE_UNUSABLE = "rate_file_unusable"  # missing, changed, refused, wrongly referenced; or signed, rate not verified
NO_RATE_IN_FORCE = "no_rate_in_force"  # signed and usable, but no rate on the date of supply
RATE_CHECKS = frozenset({CHECKED, CHECKED_NO_RATE_ON_INVOICE, NOT_CHECKED_UNSIGNED, PACK_UNREADABLE,
                         RATE_FILE_UNUSABLE, NO_RATE_IN_FORCE})
# accountFile.state: "read" (the pinned file's bytes were read; a null version then means its reader
# refused them), "not_the_pinned_file" (bytes read, and they are not the pinned file), "not_read"
# (not needed in this call), "not_found" (looked for, not installed), "unreadable" (looked for, no
# bytes could be read), "changed_during_check" (read more than once in the call with different
# results: no identity is stamped then).
NOT_THE_PINNED_FILE = "not_the_pinned_file"
ACCOUNT_STATES = frozenset({"read", NOT_THE_PINNED_FILE, "not_read", "not_found", "unreadable", "changed_during_check"})
_NO_FILE = {"version": None, "sha256": None, "signed": False}
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SEMVER_RE = re.compile(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}")
_PACK_ID_RE = re.compile(r"[a-z]{2}(_[a-z0-9]+)?")
MAX_CHARS = 1024  # the stamp of today is about 500 characters; more means a value is wrong


class StampNotWritten(ValueError):
    """The stamp cannot be built from what was seen; posting is refused (fail closed)."""


def note(seen: dict[str, Any] | None, kind: str, **identity: Any) -> dict[str, Any]:
    """Called by a read function: one read of ``kind`` and the identity of its bytes. Returns the
    record, which the reader completes once it knows more (version, signed)."""
    if seen is not None:
        seen.setdefault(kind, []).append(identity)
    return identity


def _checked(value: Any, pattern: re.Pattern[str], where: str) -> Any:
    if value is None:
        return None
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise StampNotWritten(f"{where}: not a known form")
    return value


def _file(reads: list[dict[str, Any]], where: str) -> tuple[dict[str, Any], bool]:
    """The one identity of a file in this call, and whether every read saw the same bytes."""
    if not reads:
        return dict(_NO_FILE), True
    if any(read.get("sha256") != reads[0].get("sha256") for read in reads):
        return dict(_NO_FILE), False
    first = reads[0]
    return {"version": _checked(first.get("version"), _SEMVER_RE, f"{where}.version"),
            "sha256": _checked(first.get("sha256"), _SHA256_RE, f"{where}.sha256"),
            "signed": first.get("signed") is True}, True


def build(seen: dict[str, Any]) -> str:
    """The canonical JSON of the stamp. Raises ``StampNotWritten`` when the call did not record its
    rate check or a value has an unknown form."""
    checks = seen.get("rateCheck") or []
    if len(checks) != 1 or checks[0].get("state") not in RATE_CHECKS:
        raise StampNotWritten("rateCheck: not recorded once")
    packs = seen.get("pack") or []
    if any(read != packs[0] for read in packs):
        raise StampNotWritten("pack: read differently in one call")
    pack = packs[0] if packs else {}
    rate, _ = _file(seen.get("rateFile") or [], "rateFile")
    account_reads = seen.get("accountFile") or []
    account, same = _file([read for read in account_reads if read.get("state") in ("read", NOT_THE_PINNED_FILE)],
                          "accountFile")
    states = {read.get("state") for read in account_reads}
    if not same or len(states) > 1:  # no read is the one the check used: no identity, never signed
        state, account = "changed_during_check", dict(_NO_FILE)
    else:
        state = next(iter(states), "not_read")
    if state not in ACCOUNT_STATES:
        raise StampNotWritten("accountFile.state: unknown")
    stamp = {
        "stampVersion": STAMP_VERSION,
        "source": "repo",
        "packId": _checked(pack.get("packId"), _PACK_ID_RE, "packId"),
        "version": _checked(pack.get("version"), _SEMVER_RE, "version"),
        "contentDigest": None,
        "publishId": None,
        "pinSeq": None,
        "packFileSha256": _checked(pack.get("sha256"), _SHA256_RE, "packFileSha256"),
        "rateCheck": checks[0]["state"],
        "rateFile": rate,
        "accountFile": {"state": state, **account},
    }
    text = json.dumps(stamp, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    if len(text) > MAX_CHARS or "<" in text or ">" in text:
        raise StampNotWritten("the stamp is too long or holds markup")
    return text


__all__ = ["ACCOUNT_STATES", "MAX_CHARS", "NOT_THE_PINNED_FILE", "RATE_CHECKS", "STAMP_VERSION", "StampNotWritten", "build", "note"]
