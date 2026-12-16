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
# Opt-out words (OPR-015 section 9): STOP and its Arabic equivalents, matched as the whole message after trimming.
OPT_OUT = {"stop", "stopall", "unsubscribe", "cancel", "end", "quit", "optout", "opt out", "opt-out",
           "توقف", "قف", "ايقاف", "إيقاف", "الغاء", "إلغاء", "الغاء الاشتراك", "إلغاء الاشتراك", "الغاء الإشتراك"}
ARABIC_DIACRITICS = re.compile("[ً-ٰٟـ]")


def keyword_form(text):
    t = unicodedata.normalize("NFKC", text)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Cf").casefold().strip()
    t = ARABIC_DIACRITICS.sub("", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .!؟?،,")


def sanitise(text, max_length, opt_in_keywords=None):
    """Returns (sanitised_text, flags, contentHash, matched_opt_in). ``opt_in_keywords`` maps a keyword form to the
    (purpose, textVersion) the tenant configured; the flag carries no purpose, so the match is returned separately for
    the message's audit record (validator rule 19)."""
    flags = []
    if not isinstance(text, str):
        raise TypeError("inbound text must be a string")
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
    if opt_in_keywords and form in opt_in_keywords and form not in OPT_OUT:
        flags.append("opt_in_keyword")
        matched = opt_in_keywords[form]
    return cleaned, flags, sha(cleaned), matched
