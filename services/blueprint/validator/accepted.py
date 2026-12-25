"""What a contract schema has accepted, so that one build does not read the same document against the same schema again.

A build hands its plan, what it compiled from the plan and the parts library to several steps, and each checks them for itself. Reading a document
against a schema is most of that work. Inside `remembered()`, in that thread, a document whose very content the schema accepted before
is taken as accepted. Outside it every check reads the document, and `remembered(read=False)`, for the moment of a decision, reads it
too and only notes the result.

Kept are SHA-256 digests, over the name of the schema and the whole document with the type of every value (1, 1.0 and True differ),
and never a word of it. A document that was refused is not kept: it is read again, so its errors are always the schema's own. The
contract schemas are read once per process, and this memory ends with the process."""
from __future__ import annotations

import hashlib
import marshal
import threading
from collections import OrderedDict
from contextlib import contextmanager
from typing import Any, Iterator

BLUEPRINT, ARTIFACT, PART = "blueprint", "compiled-artifact", "component-manifest"
MOST = 500
_seen: OrderedDict = OrderedDict()
_lock = threading.Lock()
_moment = threading.local()


@contextmanager
def remembered(read: bool = True) -> Iterator[None]:
    before, _moment.mode = getattr(_moment, "mode", ""), "read" if read else "note"
    try:
        yield
    finally:
        _moment.mode = before


def errors(schema: str, document: Any, check) -> list:
    """`list(check(document))`, the errors that the named contract schema finds, or none for a document it accepted before."""
    mode = getattr(_moment, "mode", "")
    if not mode:
        return list(check(document))
    try:
        key = hashlib.sha256(schema.encode() + b"\n" + marshal.dumps(document, 2)).digest()
    except ValueError:  # no plain data
        return list(check(document))
    with _lock:
        if mode == "read" and key in _seen:
            _seen.move_to_end(key)
            return []
    found = list(check(document))
    if not found:
        with _lock:
            _seen[key] = None
            while len(_seen) > MOST:
                _seen.popitem(last=False)
    return found
