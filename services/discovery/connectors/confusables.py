"""The vendored UTS #39 confusables table (Q-93, DSC-020). Fails closed.

`confusables/confusables.txt` is the unmodified Unicode data file (see `confusables/PROVENANCE.md`).
Its SHA-256 is pinned here; a missing, altered or malformed file raises `ConfusablesError` and the
connector layer does not import (no extraction runs on a table it cannot trust). Update by replacing
the file, the pinned hash, PROVENANCE.md and the tests together, in one reviewed change.
"""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

UNICODE_VERSION = "18.0.0"
TABLE_SHA256 = "6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92"
TABLE_PATH = Path(__file__).with_name("confusables") / "confusables.txt"
_LINE = re.compile(r"^([0-9A-F]{4,6}) ;\t((?:[0-9A-F]{4,6} ?)+) ;\t(SL|SA|ML|MA)\b")
_VERSION = re.compile(r"^# Version: (\S+)$")


class ConfusablesError(Exception):
    """Coded refusal. Messages never carry file content."""

    def __init__(self, code: str, reason: str):
        super().__init__(f"{code}: {reason}")
        self.code, self.reason = code, reason


def load_table(path: Path, sha256: str) -> dict:
    """Parse the file into {source code point: prototype string}, after checking the pinned hash."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        raise ConfusablesError("CON-020", "confusables table missing or unreadable") from None
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ConfusablesError("CON-021", "confusables table does not match the pinned hash")
    out: dict = {}
    version = None
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        if line.startswith("#"):
            m = _VERSION.match(line)
            version = version or (m.group(1) if m else None)
            continue
        m = _LINE.match(line)
        if not m:
            raise ConfusablesError("CON-022", "confusables table has a malformed line")
        out[int(m.group(1), 16)] = "".join(chr(int(h, 16)) for h in m.group(2).split())
    if version != UNICODE_VERSION or not out:
        raise ConfusablesError("CON-022", "confusables table version is not the pinned one")
    return out


@lru_cache(maxsize=1)
def table() -> dict:
    return load_table(TABLE_PATH, TABLE_SHA256)
