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
_BAD = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}      # control, invisible, private and unassigned characters, line separators
_OK_CTRL = {"\n", "\t"}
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


def _no_hostile(code: str, *texts: str) -> None:
    """No hidden character, no instruction-like phrase, no personal data, web address or key, in any text of a reply. Give
    it the decoded texts of a JSON file as well as the file: an escape (\\u202e, \\u0040) hides nothing then. Persian
    written with its zero-width non-joiner is refused too (known over-refusal)."""
    for t in texts:
        if any(unicodedata.category(c) in _BAD and c not in _OK_CTRL for c in t) or injection(t) or personal_data(t):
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
