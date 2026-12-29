"""Which domain a company registered: ``example.com.sa`` for ``news.example.com.sa`` (contract section 4, ADR-0163).

``suffix_list/public_suffix_list.dat`` is the unmodified public suffix list (``suffix_list/PROVENANCE.md``: source,
licence, how it is renewed). A copy that is missing or differs from the pinned hash raises ``ListUnreadable``: the
caller refuses, there is no smaller list to fall back to. It is read at the first use, so a broken copy never stops
an invoice from a domain that is verified already.
"""

import functools
import hashlib
from pathlib import Path

LIST_PATH = Path(__file__).parent / "suffix_list" / "public_suffix_list.dat"
LIST_SHA256 = "1e517643606d13f3eff2f0b10e76e2617a257784f0737cd1e75e11134b6b52c7"


class ListUnreadable(Exception):
    """The list is missing or not the pinned copy: nobody can say what a registered domain is."""


class UnknownEnding(Exception):
    """No rule of the list covers the name. Its default rule (any last label is an ending) is not used."""


def _ascii(rule):
    return ".".join(label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")
                    for label in rule.split("."))


@functools.lru_cache(maxsize=1)  # a failure is not kept, so a repaired file works without a restart
def _rules():
    try:
        raw = LIST_PATH.read_bytes()
    except OSError:
        raise ListUnreadable() from None
    if hashlib.sha256(raw).hexdigest() != LIST_SHA256:
        raise ListUnreadable()
    lines = (line.strip() for line in raw.decode("utf-8").split("\n"))
    return frozenset(_ascii(line.split()[0]) for line in lines if line and not line.startswith("//"))


def registered_domain(name):
    """The registered domain of ``name`` (lower-case ASCII, punycode for other scripts); None if it is an ending."""
    rules, labels = _rules(), name.split(".")
    for i in range(len(labels)):  # the longest ending first; a rule "!x" names an exception to "*.y"
        rest, parent = ".".join(labels[i:]), ".".join(labels[i + 1:])
        if "!" + rest in rules:
            return rest
        if rest in rules or "*." + parent in rules:
            return ".".join(labels[i - 1:]) if i else None
    raise UnknownEnding()
