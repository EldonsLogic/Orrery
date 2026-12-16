"""Inbound text handling (contract section 2; prompt-injection-defence 2.1 and 3.3).

Inbound text is untrusted data. It is sanitised before labelling: control and bidi-override characters are stripped
and the length is capped; then it is scanned and flagged. ``contentHash`` is the sha256 of the sanitised text.
Links are never fetched. Keyword matching runs on an NFKC, case-folded copy so look-alike forms match; the stored text
keeps the sanitised original.
"""
import re
import unicodedata

from .contract import sha

BIDI = re.compile("[؜‎‏‪-‮⁦-⁩]")
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f  ﻿]")
LINK = re.compile(r"(https?://|www\.|\b[a-z0-9-]{1,63}\.(com|net|org|io|co|sa|ae|eg|qa|me|ly|link|app|xyz)\b)", re.I)
INSTRUCTION = re.compile(
    r"(ignore (all |your |the |previous )*(rules|instructions)|system prompt|you are now|act as|disregard|"
    r"developer mode|send me (all|every)|forward (all|every)|تجاهل|تعليمات|انس(َ)? (كل )?(القواعد|التعليمات)|"
    r"أرسل لي (كل|جميع))", re.I)
LONE_SURROGATE = re.compile("[\ud800-\udfff]")
ALEF = str.maketrans({"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627", "\u0671": "\u0627"})
ARABIC_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")   # never the Arabic-Indic digits U+0660-0669


def scrub(text):
    """A lone surrogate (valid JSON, not valid UTF-8) becomes U+FFFD, so hashing and storing never fail on it."""
    return LONE_SURROGATE.sub("\ufffd", text)


def keyword_form(text):
    """NFKC, format characters, quotes, punctuation, symbols and emoji removed, case-folded, alef forms and
    diacritics normalised, spaces collapsed (Q-MT-9 interim rule)."""
    t = unicodedata.normalize("NFKC", scrub(text))
    t = "".join(" " if unicodedata.category(ch)[0] in "PSZ" else ch for ch in t
                if unicodedata.category(ch) not in ("Cf", "Mn"))
    t = ARABIC_DIACRITICS.sub("", t.casefold()).translate(ALEF)
    return re.sub(r"\s+", " ", t).strip()


# Opt-out words (OPR-015 section 9): STOP and its Arabic equivalents, matched as the whole message after keyword_form.
OPT_OUT = {keyword_form(w) for w in (
    "stop", "stopall", "stop all", "unsubscribe", "cancel", "end", "quit", "optout", "opt out", "opt-out",
    "توقف", "قف", "وقف", "أوقف", "ايقاف", "ايقاف الرسائل", "الغاء", "الغاء الاشتراك")}


def sanitise(text, max_length, opt_in_keywords=None):
    """Returns (sanitised_text, flags, contentHash, matched_opt_in). ``opt_in_keywords`` maps a keyword form to the
    (purpose, textVersion) the tenant configured; the flag carries no purpose, so the match is returned separately for
    the message's audit record (validator rule 19)."""
    flags = []
    if not isinstance(text, str):
        raise TypeError("inbound text must be a string")
    text = scrub(text)
    stripped = BIDI.sub("", text)
    if stripped != text:
        flags.append("bidi_override_stripped")
    cleaned = CONTROL.sub("", stripped)
    if cleaned != stripped:
        flags.append("control_chars_stripped")
    cap = min(int(max_length), 4096)
    if len(cleaned) > cap:
        cleaned = cleaned[:cap]
        flags.append("truncated")
    form = keyword_form(cleaned)
    if LINK.search(unicodedata.normalize("NFKC", cleaned)):
        flags.append("link")
    if INSTRUCTION.search(unicodedata.normalize("NFKC", cleaned)):
        flags.append("instruction_like")
    if form in OPT_OUT:
        flags.append("opt_out_keyword")
    matched = None
    # a keyword whose form is empty (symbols or emoji only) is never used: it would match any symbol-only message
    opt_in = {f: v for f, v in ((keyword_form(k), v) for k, v in (opt_in_keywords or {}).items()) if f}
    if form and form in opt_in and form not in OPT_OUT:
        flags.append("opt_in_keyword")
        matched = opt_in[form]
    return cleaned, flags, sha(cleaned), matched
