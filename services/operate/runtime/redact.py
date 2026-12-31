"""Deterministic personal-data (PD) redaction step for model-call items (contracts/model-call.md 0.4.0, PLT-041, Q-674).

The only code allowed to clear the PD tag. Plain code, no model, no network, no randomness: the same input always
gives the same output or the same refusal. Tier 3: change it only with a security review and fixture updates.

Posture: default deny, and when in doubt the item stays PD.
- Free text is never cleared (a regex cannot find a name). Only a JSON tool result is handled, with a reviewed
  profile from PROFILES (never a caller-supplied field list): each kept field has a type (number, bool, ISO date or a
  closed set of strings or an `ord_`/`inv_` reference), so a short free string such as a first name is refused. Every
  other key is not kept (a number anywhere that looks like an identifier still refuses the step).
  Arrays are refused, so an identifier cannot be split across elements.
- Every number field has reviewed bounds (`Num`), and the number fields of one document hold at most
  MAX_NUMBER_DIGITS digits together before their decimal points, so those digits cannot spell an identifier across
  number fields. A field marked `spare` (the line count) is left out when they do not fit; if they still do not fit,
  the step refuses. Outside this count: digits after the point (Eldon, PR 490 item 12; a `Num` bounds how many) and
  the digits of a reference or a date.
- If a kept value still looks like an identifier (email, IBAN, phone, national or Emirates id, card number, any long
  digit run) the step refuses; it never masks and then clears. Masked output would still be PD.
- The output item records its lineage (`transform: redact`, `parents` holding the source item, the profile id in
  `source`) and carries `pd_none`, meaning no direct identifier found by this step; it does not mean anonymised.
  Every copied label has the type the contract gives it, and `source` is scanned too; one value shaped like the
  platform's audit id is left out of that scan.
  `data_class` and `trust` are unchanged: redaction clears the PD tag only, never the data class.
`verify_redacted` is the gateway-side residual check of the same rules; labels stay caller-asserted, so it is a
backstop and not proof."""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from types import MappingProxyType
from typing import NamedTuple

MAX_INPUT_CHARS = 65_536
MAX_DEPTH = 8
MAX_KEPT_VALUES = 256
MAX_PARENTS = 32
MAX_FLAGS = 16
MAX_SAFE_INT = 2 ** 53
MAX_NUMBER_DIGITS = 7        # before the decimal point, all number fields of a document together; identifiers start at 8
REASONS = ("not_json", "too_large", "too_deep", "too_many_values", "duplicate_key", "bad_number", "residual_identifier",
           "untyped_value", "unknown_profile", "bad_item", "lineage_full")


class Num(NamedTuple):
    """A number field: lowest and highest value allowed, how many digits may follow the decimal point, and whether the
    field is left out when the number fields together hold too many digits."""
    low: float
    high: float
    decimals: int
    spare: bool = False


# Reviewed profiles: profile id -> {field: spec}. spec is a `Num`, "bool", "date" (ISO YYYY-MM-DD), "ref" (an
# internal order or invoice reference such as ord_1042), a frozenset of allowed strings, or a nested mapping of specs.
# Read-only at run time (tests swap it with monkeypatch). Adding or widening a profile is a Tier 3 change with fixtures.
PROFILES = MappingProxyType({
    "order_summary.v1": MappingProxyType({
        "id_ref": "ref", "status": frozenset({"draft", "open", "paid", "cancelled"}),
        "currency": frozenset({"SAR", "AED", "EGP", "QAR"}), "total": Num(-9_999_999.99, 9_999_999.99, 2),
        "due_date": "date", "line_count": Num(0, 9999, 0, spare=True)}),
})
_REF = re.compile(r"(?:ord|inv)_[0-9]{1,7}")
# The only fields a redacted item may carry (contract conversation item); anything else on the input is not copied.
ITEM_FIELDS = ("content_id", "trust", "role", "turn", "text", "data_class", "source", "parents", "transform", "flags",
               "content_hash")

# Arabic-Indic (U+0660..9) and extended Arabic-Indic (U+06F0..9) digits; NFKC does not fold them to ASCII.
# The tatweel counts as a letter but only stretches a line.
_FOLD = {**{0x0660 + i: 0x30 + i for i in range(10)}, **{0x06F0 + i: 0x30 + i for i in range(10)},
         0x0640: None}
# Letters and symbols that show nothing: Hangul fillers (NFKC folds U+3164 and U+FFA0 to U+1160), the Braille blank, the
# hieroglyph blanks, the null notehead. Every other character that shows nothing is of category C, M or Z.
_BLANKS = frozenset("\u115f\u1160\u2800\U00013441\U00013442\U0001d159")
# Text on both sides of an at sign, or a blank beside it and a domain name behind it (`ali @ example.com`).
_EMAIL = re.compile(r"[^\s@]@[^\s@]|[^\s@]\s*@\s*[^\s@]+\.[^\W\d_]{2}")
_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_SEP = re.compile(r"(?<=\d)[\W_]+(?=\d)")     # all that is no letter and no digit, also in a row: `055 - 123 : 4567`
_LONG_DIGITS = re.compile(r"\d{8,}")          # covers phones (8 digits in Qatar), Iqama, national ids, Emirates id, cards
_PHONE = re.compile(r"\+\d{8,}")
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
# The types of contracts/model-call.schema.json for copied labels, used with fullmatch.
_SOURCE = re.compile(r"[A-Za-z0-9_.:/ -]{1,256}")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_FLAG = re.compile(r"[a-z][a-z0-9_]{0,63}")
# `aud_` + uuid4 hex, as toolapi/calls.py makes it: random, no person. The shape does not prove who made the value.
_AUDIT_ID = re.compile(r"(?<![A-Za-z0-9_])aud_[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}(?![A-Za-z0-9_])")
PROFILE_SOURCE_RE = re.compile(r"(?:^| )redact:([a-z0-9_.]{1,64})$")


class RedactionRefused(Exception):
    """The item cannot be cleared; it stays PD. `reason` is one of REASONS (closed, never carries the content)."""

    def __init__(self, reason: str):
        if reason not in REASONS:               # not an assert: `python -O` drops those
            raise ValueError("unknown redaction refusal reason")
        super().__init__(reason)
        self.reason = reason


def _shown(s: str) -> str:
    """`s` without the characters that show nothing or only mark another one (controls, format, private and unassigned
    characters, all marks, blanks). Only this copy is scanned; the text itself is never changed."""
    return "".join(c for c in s if unicodedata.category(c)[0] not in "CM" and c not in _BLANKS)


def find_identifiers(s: str) -> list[str]:
    """Kinds of identifier shape found in `s` (sorted, deduplicated); empty means none found. Conservative:
    a false positive keeps an item PD, a miss would clear PD wrongly."""
    whole = unicodedata.normalize("NFKC", s).translate(_FOLD)         # one form per digit
    f = _shown(whole)
    kinds = set()
    if _EMAIL.search(whole) or _EMAIL.search(f):      # a hidden character can stand between the at sign and a blank
        kinds.add("email")
    squashed = re.sub(r"\s", "", f).upper()
    if _IBAN.search(squashed) and any(c.isdigit() for c in squashed):
        kinds.add("iban")
    compact = _SEP.sub("", f)
    if _LONG_DIGITS.search(compact):
        kinds.add("digits")
    if _PHONE.search(compact):
        kinds.add("phone")
    return sorted(kinds)


def _check_source(source: str) -> None:
    """`source` is copied to the cleared item, so it has the type of the contract (its profile tag counts too) and
    holds no identifier. A random audit id often looks like one."""
    if not _SOURCE.fullmatch(source):
        raise RedactionRefused("bad_item")
    if find_identifiers(_AUDIT_ID.sub("", source, count=1)):
        raise RedactionRefused("residual_identifier")


def _check_labels(item: dict, flags: list, ids: list) -> None:
    """The other labels copied to the cleared item have the closed types of the contract, and a flag holds no number.
    `ids` (`content_id`, then `parents`) are not scanned: the host makes them, and a random id often looks like a
    number. No id and no flag stands there twice, so an item is never its own parent."""
    turn = item["turn"]
    if (item["role"] not in ("user", "assistant", "tool") or item["data_class"] not in ("C0", "C1", "C2", "C3")
            or type(turn) is not int or not 0 <= turn <= 1023
            or any(not _FLAG.fullmatch(f) or find_identifiers(f) for f in flags)
            or not all(_ID.fullmatch(i) for i in ids)
            or len(set(ids)) != len(ids) or len(set(flags)) != len(flags)):
        raise RedactionRefused("bad_item")


def _no_dupes(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise RedactionRefused("duplicate_key")
    return dict(pairs)


def _no_constant(_):
    raise RedactionRefused("bad_number")


def _int(tok):
    v = int(tok)
    if abs(v) > MAX_SAFE_INT or find_identifiers(tok):
        raise RedactionRefused("bad_number" if abs(v) > MAX_SAFE_INT else "residual_identifier")
    return v


def _float(tok):
    # exponents hide digits; scan the raw token up to the decimal point (what may follow it is bounded per kept field)
    if "e" in tok or "E" in tok or find_identifiers(tok.partition(".")[0]):
        raise RedactionRefused("bad_number")
    return float(tok)


def _parse(text: str):
    if not isinstance(text, str) or len(text) > MAX_INPUT_CHARS:
        raise RedactionRefused("too_large")
    try:
        return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_no_constant, parse_int=_int,
                          parse_float=_float)
    except RedactionRefused:
        raise
    except (ValueError, RecursionError):
        raise RedactionRefused("not_json") from None


def _real_date(v: str) -> bool:
    try:
        return 1900 <= datetime.date.fromisoformat(v).year <= 2100
    except ValueError:
        return False


def _typed(v, spec) -> None:
    """The kept value must match its type; strings are only dates or members of a closed set."""
    if spec == "bool":
        ok = isinstance(v, bool)
    elif isinstance(spec, Num):
        ok = (isinstance(v, (int, float)) and not isinstance(v, bool) and spec.low <= v <= spec.high
              and len(str(v).partition(".")[2].rstrip("0")) <= spec.decimals)
    elif spec == "date":                     # a real calendar date: no digit scan, so no 8-digit number passes as one
        ok = isinstance(v, str) and bool(_DATE.match(v)) and _real_date(v)
        if not ok:
            raise RedactionRefused("untyped_value")
        return
    elif spec == "ref":
        ok = isinstance(v, str) and bool(_REF.fullmatch(v))
    elif isinstance(spec, frozenset):
        ok = isinstance(v, str) and v in spec
    else:
        ok = False
    if not ok:
        raise RedactionRefused("untyped_value")
    if isinstance(v, str) and find_identifiers(v):
        raise RedactionRefused("residual_identifier")


def _walk(v, profile, depth, count):
    """Keep profile fields only (default deny), typed; return the kept value."""
    if depth > MAX_DEPTH:
        raise RedactionRefused("too_deep")
    if not isinstance(v, dict):
        raise RedactionRefused("untyped_value")          # arrays and bare scalars at object level
    out = {}
    for k, x in v.items():
        if k not in profile:
            continue                                       # dropped unread
        spec = profile[k]
        if isinstance(spec, Mapping):
            out[k] = _walk(x, spec, depth + 1, count)
            continue
        count[0] += 1
        if count[0] > MAX_KEPT_VALUES:
            raise RedactionRefused("too_many_values")
        _typed(x, spec)
        out[k] = x
    return out


def _digits(doc, profile) -> int:
    """Digits before the decimal point in all number fields of `doc` together."""
    return sum(_digits(x, profile[k]) if isinstance(profile[k], Mapping)
               else len(str(abs(int(x)))) if isinstance(profile[k], Num) else 0 for k, x in doc.items())


def _without_spare(doc, profile):
    """`doc` without its fields marked `spare`, on every level."""
    return {k: _without_spare(x, profile[k]) if isinstance(profile[k], Mapping) else x for k, x in doc.items()
            if not (isinstance(profile[k], Num) and profile[k].spare)}


def _canon(doc) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def redact_json(text: str, profile_id: str) -> str:
    """Canonical JSON holding only the reviewed profile's fields of `text`, or RedactionRefused. The output is
    re-checked with the verify_redacted rules: it must parse back, be canonical and conform to the profile (a float
    whose canonical form has an exponent, such as 1e-05, therefore refuses)."""
    profile = PROFILES.get(profile_id)
    if profile is None:
        raise RedactionRefused("unknown_profile")
    kept = _walk(_parse(text), profile, 0, [0])
    out = _canon(kept if _digits(kept, profile) <= MAX_NUMBER_DIGITS else _without_spare(kept, profile))
    back = _parse(out)
    if _canon(back) != out:
        raise RedactionRefused("bad_number")
    _conforms(back, profile)
    return out


def redact_item(item: dict, profile_id: str, new_content_id: str) -> dict:
    """A copy of conversation item `item` that is no longer PD, or RedactionRefused (the caller then keeps the
    original, which stays PD). The source is kept as a parent and the profile id goes in `source`."""
    if (not isinstance(item, dict) or "text" not in item or item.get("trust") not in ("user", "untrusted")
            or not isinstance(item.get("content_id"), str) or not isinstance(new_content_id, str)
            or new_content_id == item["content_id"]):
        raise RedactionRefused("bad_item")
    for key in ("role", "turn", "data_class"):
        if key not in item:
            raise RedactionRefused("bad_item")
    old_parents, old_flags, old_source = item.get("parents", []), item.get("flags", []), item.get("source", "")
    if (not isinstance(old_parents, list) or not isinstance(old_flags, list) or not isinstance(old_source, str)
            or not all(isinstance(x, str) for x in old_parents + old_flags)):
        raise RedactionRefused("bad_item")
    parents = [*old_parents, item["content_id"]]
    flags = [f for f in old_flags if f not in ("pd", "pd_none")] + ["pd_none"]
    if len(parents) > MAX_PARENTS or len(flags) > MAX_FLAGS:
        raise RedactionRefused("lineage_full")
    _check_labels(item, flags, [new_content_id, *parents])
    text = redact_json(item["text"], profile_id)
    source = f"{PROFILE_SOURCE_RE.sub('', old_source).strip()} redact:{profile_id}".strip()
    _check_source(source)
    out = {k: item[k] for k in ITEM_FIELDS if k in item}
    out.update(content_id=new_content_id, text=text, transform="redact", parents=parents, flags=flags,
               source=source,
               content_hash="sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest())
    return out


def _typed_all(doc, profile) -> None:
    """Every key and value fits the profile."""
    if not isinstance(doc, dict):
        raise RedactionRefused("untyped_value")
    for k, x in doc.items():
        spec = profile.get(k)
        if spec is None:
            raise RedactionRefused("untyped_value")        # a key outside the profile: forged or widened
        if isinstance(spec, Mapping):
            _typed_all(x, spec)
        else:
            _typed(x, spec)


def _conforms(doc, profile) -> None:
    """The document fits the profile, and its number fields do not hold too many digits together."""
    _typed_all(doc, profile)
    if _digits(doc, profile) > MAX_NUMBER_DIGITS:
        raise RedactionRefused("residual_identifier")


def verify_redacted(item: dict) -> bool:
    """Gateway-side backstop: True only if `item` looks like the output of `redact_item` (lineage and a known profile
    id present, no `pd` flag, canonical JSON whose keys all belong to that profile and whose values are typed with no
    residual identifier). Any doubt is False, so the item stays PD. Labels remain caller-asserted: this is not proof."""
    try:
        if (item.get("transform") != "redact" or not isinstance(item.get("parents"), list) or not item["parents"]):
            return False
        flags = item.get("flags", [])
        if "pd" in flags or "pd_none" not in flags:
            return False
        m = PROFILE_SOURCE_RE.search(item.get("source", ""))
        profile = PROFILES.get(m.group(1)) if m else None
        text = item["text"]
        if profile is None or _canon(_parse(text)) != text:
            return False
        _conforms(_parse(text), profile)
        _check_labels(item, flags, [item["content_id"], *item["parents"]])
        _check_source(item["source"])
        return True
    except (RedactionRefused, AttributeError, KeyError, TypeError):
        return False
