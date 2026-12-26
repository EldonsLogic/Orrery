"""Checks on text and paths that every AI draft passes, whichever part of a component it is (BPL-017, ADR-0065).

Shared by `drafting.py` (a component) and `codegen/` (its tests and translations). A hit refuses; a miss proves nothing:
the word lists are a second line behind the structural checks and the human reviewer. A draft is never repaired."""
from __future__ import annotations

import posixpath
import re
import unicodedata

from component_request import policy
from component_request.text import ar_forms, fold, injection, personal_data, scope_hits, stems, tokens

from .approval import MALFORMED, OUTSIDE, RIGID, Refused

TEMPLATE_MARKS = ("eval:", "{{", "{%")
# Common words the shared lists catch but that are not rigid-zone words on their own (L4): "due date", "total",
# "session". Compounds (overdue, unpaid, session token, total amount) still hit through the other word.
_COMMON = re.compile(r"(?i)(?<![a-z0-9])(totals?|due|sessions?)(?![a-z0-9])")
# Default_Ignorable_Code_Point, Unicode 18.0.0: what a screen may leave out, with the ranges Unicode keeps for more of them.
# Python has no such property, so this is the repo's pinned copy (contracts/tests/test_business_operations_contract.py, with
# its source); a test compares the two.
DEFAULT_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                     (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                     (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
                     (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
# With them: letters and symbols drawn as nothing or as an empty box. Unicode has no property for these (as identity/support.py).
_UNSEEN = frozenset(chr(n) for lo, hi in DEFAULT_IGNORABLE for n in range(lo, hi + 1)) | set("\u2800\ufffc\U00013441\U00013442\U00016fe4\U0001d159")
_SEEN_CTRL = frozenset("\n\t ")
_EMOJI_STYLE = "\ufe0f"
_DAY = r"(?:0[1-9]|[12]\d|3[01])"
# A date as people write it, Gregorian or Hijri, not part of a longer number: its eight digits read like a phone number.
_DATE = re.compile(rf"(?<![\d.\-])(?:(?:1[34]|19|20)\d\d-(?:0[1-9]|1[0-2])-{_DAY}|{_DAY}([-.])(?:0[1-9]|1[0-2])\1(?:1[34]|19|20)\d\d)(?!\d|[.\-]\d)")
# In code: a method call (the word alone reads like an instruction), and a field such as `row.net` (else the end of a host).
_RUN_QUERY, _FIELD = re.compile(r"\.execute(?:many)?\("), re.compile(r"\.(?:net|org)(?![\w./:\-])")
# Secondary deny lists (a hit refuses, a miss proves nothing): auth and tenancy words, plus money words the shared
# BPL-016 scope list leaves out on purpose (it allows a link to a sales invoice).
AUTH_TOKENS = {"auth", "authentication", "authorization", "authorisation", "login", "logon", "logout", "signin",
               "password", "passcode", "permission", "privilege", "role", "rbac", "acl", "accesscontrol", "admin",
               "administrator", "superuser", "sudo", "tenant", "tenancy", "session", "sso", "mfa", "otp", "oauth", "jwt",
               "credential", "token", "authenticate", "authenticated", "authenticating", "passwd", "2fa", "apikey",
               "user"}
MONEY_TOKENS = policy.RESTRICTED_TOKENS | policy.FINANCIAL_TOKENS | {
    "invoice", "debit", "credit", "posting", "levy", "billing", "pricing", "margin", "bank", "treasury", "fiscal", "postto"}
# Arabic stems, matched per word (and adjacent word pair) after prefix removal, never across word boundaries.
AUTH_AR = tuple(fold(x) for x in ("صلاحي", "مستاجر", "دخول", "كلمهالمرور", "كلمهالسر", "اذون", "اذن", "مصادق",
                                  "مستخدم", "ادوار", "جلسه", "جلسات", "تفويض", "تسجيلالدخول"))
MONEY_AR = tuple(fold(x) for x in ("رصيد", "خصم", "سعر", "اسعار", "مبلغ", "عموله", "دائن", "قبض", "ارباح", "ربح",
                                   "ميزانيه", "بدل", "رسوم", "بنك", "مصروف", "ايراد", "دفع", "سداد", "تسويه"))
# Short stems that are also ordinary words (مدينة city, نقدم we offer) match as whole words only (L4).
MONEY_AR_EXACT = {fold(x) for x in ("مدين", "مدينون", "مدينين", "مدينا", "نقد", "نقدي", "نقديه", "نقدا", "نقود")}

ENGINE_NAMES = ("frappe", "erpnext")                # ADR-0016
ENGINE_NAMED = "the text names the underlying engine, which customers must never see"


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def hidden(text: str) -> bool:
    """True when a person would not see every character: control, format, private, unassigned or default-ignorable ones, a
    blank glyph, or any space but the ordinary one, a tab or a line break. One emoji style mark right after a symbol is
    seen (a red heart is two characters). Known over-refusals, by the same rule: the zero-width non-joiner of Persian, the
    joiner in a family emoji, a number in a box, and a no-break space. Not looked at: how many spaces there are."""
    before = ""
    for c in text:
        cat = unicodedata.category(c)
        if (cat[0] in "CZ" and c not in _SEEN_CTRL or c in _UNSEEN) and not (
                c == _EMOJI_STYLE and before and unicodedata.category(before) in ("So", "Sm")):
            return True
        before = c
    return False


def _no_hostile(code: str, texts, files=()) -> None:
    """No hidden character, no instruction-like phrase, no personal data, web address or key, in any text of a reply. Give
    it the decoded texts of a JSON file as well as the file: an escape (\\u202e, \\u0040) hides nothing then. `files` are
    code: a call of `.execute(` is no instruction there, `row.net` alone is a field, and digits of several lines are not one
    phone number.
    What is refused and what is accepted is settled by the samples in `tests/factory/test_drafting.py`."""
    for t, is_file in (*((t, False) for t in texts), *((t, True) for t in files)):
        seen = _DATE.sub("date", t)
        if is_file:
            seen = _RUN_QUERY.sub(".run(", _FIELD.sub(".field", seen))
        if hidden(t) or injection(seen) or personal_data(seen) and (
                not is_file or any(personal_data(line) for line in seen.split("\n"))):
            raise Refused(code, "hostile_text")


def rigid_hits(*texts: str) -> list[str]:
    """Ledger, tax, e-invoicing, payroll, audit, money, auth or tenancy words (with "ta x" and "log in" pairs)."""
    hits = set(scope_hits(*texts))
    for t in texts:
        t = _COMMON.sub(" ", t)
        toks = tokens(t)
        words = {s for w in toks + [a + b for a, b in zip(toks, toks[1:])] for s in stems(w)}
        hits.update(words & (AUTH_TOKENS | MONEY_TOKENS))
        forms = {f for w in toks + [a + b for a, b in zip(toks, toks[1:])] for f in ar_forms(w)}
        hits.update(a for a in AUTH_AR + MONEY_AR if any(f.startswith(a) for f in forms))
        hits.update(f for f in forms if f in MONEY_AR_EXACT)
        if policy.financial_hit(t):
            hits.add("financial")
        hits.update(m for m in TEMPLATE_MARKS if m in t)
    return sorted(hits)


def _deny(code: str, *texts: str) -> None:
    hits = rigid_hits(*texts)
    if hits:
        raise Refused(code, "route_to_human", hits=hits)


def _no_engine(*texts: str) -> None:
    """The engine is invisible (ADR-0016): its name may not reach a component's text, code or paths. Accents and other
    combining marks are dropped. The name matches inside one word, or across words from the start of a word, so a
    separator inside it still matches. The reason and `hits` do not repeat the name; `component_id` in the audit can."""
    for t in texts:
        plain = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.category(c).startswith("M"))
        w = tokens(plain)
        if any(x in a for x in ENGINE_NAMES for a in w + tokens(plain.casefold())) or any(
                "".join(w[i:i + len(x)]).startswith(x) for x in ENGINE_NAMES for i in range(len(w))):
            raise Refused(RIGID, ENGINE_NAMED)


def _layout(files: list) -> None:
    """Paths compared after normpath, NFC and casefold; no '.', twins or file-versus-folder clashes."""
    seen, dirs = {"manifest.json", "draft.json"}, set()
    for rel, _ in files:
        if rel != posixpath.normpath(rel) or "." in rel.split("/") or rel != unicodedata.normalize("NFC", rel):
            raise Refused(OUTSIDE, "unnormalised_path")
        key = rel.casefold()
        if key in seen:
            raise Refused(MALFORMED, "reserved_or_duplicate_path")
        seen.add(key)
        parts = key.split("/")
        dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
    if seen & dirs:
        raise Refused(MALFORMED, "file_folder_clash")


def _no_duplicates(pairs):
    keys = [str(k).casefold() for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def unverified(manifest: dict) -> dict:
    """The manifest of a draft without claims that nobody has checked, for every part AI drafts: right-to-left not
    verified, not for the library, nothing to a model, and every test blocks. It stores personal data until the named
    reviewer says otherwise in the component's manifest (README, Claims set by code): a name or a photo looks like any
    other field here. Set by code, whatever the model or the approved draft says."""
    return {**manifest, "tests": [{**t, "blocking": True} for t in manifest["tests"]],
            "dataHandling": {"storesPersonalData": True, "sendsDataToModels": False, "promotableToLibrary": False},
            **({"i18n": {**manifest["i18n"], "rtlVerified": False}} if isinstance(manifest.get("i18n"), dict) else {})}
