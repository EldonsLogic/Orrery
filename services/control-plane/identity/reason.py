"""The written reason of a support grant or a tenant suspension: what the approver reads and signs."""
import unicodedata

MAX_REASON_LEN = 500
# A reason holds only what the approver can read (M1, SEC-026): letters, marks,
# numbers, punctuation, symbols, the plain and the non-breaking space, and the
# marks used in ordinary Arabic typing (ZWNJ, ZWJ, LRM, RLM, ALM). Every other
# format, control, separator, private-use, surrogate or unassigned character is refused.
_REASON_CATEGORIES = ("L", "M", "N", "P", "S")
_REASON_EXTRA = frozenset("\u0020\u00a0\u200c\u200d\u200e\u200f\u061c")
# default-ignorable characters outside the format class and blank glyphs: they
# render as nothing or as an empty box
_INVISIBLE = frozenset(map(chr, [0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0,
                                 0x2800, 0xFFFC, 0x13441, 0x13442, 0x16FE4, 0x1D159,
                                 *range(0x180B, 0x1810), *range(0xFE00, 0xFE10),
                                 *range(0xE0100, 0xE01F0)]))


def reason_ok(text: str, least: int = 1) -> bool:
    """`text` (already stripped) is made only of characters the approver can see,
    plus spaces and the Arabic typing marks in `_REASON_EXTRA`, and holds at least
    one visible letter, number, punctuation mark or symbol. So no control, bidi
    override, tag, zero-width space, line or paragraph separator, private-use,
    surrogate (the digest stays computable) or unassigned character gets through.
    `least`: the smallest length. The typing marks and combining marks do not count, and
    a run of spaces counts as one."""
    first = next((ch for ch in text if ch not in _REASON_EXTRA), "")
    if first and unicodedata.category(first)[0] == "M":
        return False  # a leading mark would join the text shown before the reason
    visible = False
    for ch in text:
        if ch in _REASON_EXTRA:
            continue
        cat = unicodedata.category(ch)
        if cat[0] not in _REASON_CATEGORIES or ch in _INVISIBLE:
            return False
        visible = visible or cat[0] != "M"
    shown = "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and unicodedata.category(ch)[0] != "M")
    return visible and len(" ".join(shown.split())) >= least
