"""The digest of a plan (`build_state.canon.content_digest`), worked out once for the same content. One page of the online demo
asks for it more than twenty times: whether this very plan was approved, which seal belongs to it, and in every step of the
approval. The key is a hash of the whole content with its types, so any change is another content. Two hashes are kept, never a word
of a plan. A decision takes nothing from here: `worked_out_anew`."""
from __future__ import annotations

import hashlib
import marshal
import threading
from collections import OrderedDict
from contextlib import contextmanager

from . import _paths  # noqa: F401  (puts the packages on the path)

from build_state.canon import content_digest as _work_out  # type: ignore  # noqa: E402

MOST = 1000
_known: OrderedDict = OrderedDict()  # sha256 of the content with its types -> its digest
_lock = threading.Lock()
_moment = threading.local()


@contextmanager
def worked_out_anew():
    """Around the moment of a decision, in its thread: every digest, and once in it the plan of the answers (`Space._build`), is worked
    out from the content itself, whatever an earlier page left in memory."""
    before = deciding()
    _moment.deciding = before or object()
    try:
        yield
    finally:
        _moment.deciding = before


def deciding():
    """The decision this thread is in, a mark of its own for each, or None."""
    return getattr(_moment, "deciding", None)


def content_digest(content) -> str:
    if deciding():
        return _work_out(content)
    try:
        key = hashlib.sha256(marshal.dumps(content, 2)).digest()  # says of every value which type it is, so 1, 1.0 and True differ
    except ValueError:  # no plain data: refused below, with the reason
        return _work_out(content)
    with _lock:
        found = _known.get(key)
        if found is not None:
            _known.move_to_end(key)
            return found
    digest = _work_out(content)  # raises for what a plan may not hold, so that is never kept
    with _lock:
        _known[key] = digest
        while len(_known) > MOST:
            _known.popitem(last=False)
    return digest
