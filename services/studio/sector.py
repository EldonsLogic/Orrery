"""The kind of business in the demo interview (WEB-062): the owner's own words for "something else", and what the plan does not cover.

The plan is the one template we have, for buying, storing and selling goods. For another kind of business the parts it lacks
come from a list written by hand (`sector_needs.json`). They go into the plan's gap report, and each one becomes a request in
the component request pipeline (BPL-016). Nothing here calls an AI, and no need is made up for a business we have no list for."""
from __future__ import annotations

import json
import re
import secrets
import threading
from dataclasses import replace
from datetime import datetime, timezone

from . import _paths as P  # apphost has put services/discovery and services/operate on the path

from component_request.pipeline import ComponentRequests  # noqa: E402
from gap_analysis import analyse  # noqa: E402
from interview.catalog import without_personal  # noqa: E402
from interview.extract import (_NO_ANSWER, _norm, asks, clean_untrusted, is_unknown, parse_deterministic, plain_choice,  # noqa: E402
                               plain_yes_no)
from interview.extract import MAX_OWNER_TEXT  # noqa: E402
from interview.free_text import _typed, hide_registration  # noqa: E402
from privacy.mask import mask  # noqa: E402
from registry import Registry  # noqa: E402

from .talk import _own, _plain_words, about_vat, sendable  # noqa: E402

SECTOR, OTHER, TRADING = "q_sector", "other", "trading_distribution"
NEEDS = json.loads((P.REPO / "services/discovery/templates/trading-distribution/sector_needs.json").read_text(encoding="utf-8"))
BUSINESS = tuple(f"sector_{x}" for x in NEEDS["sectors"] if x != TRADING)  # "your shop", in `apphost_labels.json`
UNKNOWN = {"kind": "unknown"}  # what `not_covered` says when nobody told us the kind of business
NOT_LISTED = [{"ref": "business.needs", "listed": False}]
ASKED_WORDS = "none of the choices: asked for the owner's own words"
# A message of only these is a greeting or is said to us ("wait", "go back"), as `_plain_words` has it.
_GREETING = set("hi hello hey there good morning afternoon evening thanks thank you"
                " مرحبا اهلا وسهلا هلا السلام سلام عليكم ورحمه الله وبركاته صباح مساء الخير شكرا".split())
_TO_US = _GREETING | set("please sorry wait hold on a one moment minute second stop cancel undo help me go back start over again restart"
                         " انتظر لحظه دقيقه توقف الغاء مساعده ساعدني ارجع استني رجوع عوده العوده الي الخلف للخلف ابدا من جديد فضلك لو سمحت".split())
# "No, we are a factory". Not "no, we have a store": that may answer the question on the screen.
_NO_WE_ARE = re.compile(r"^\s*(?:no|nope|لا|كلا)\b[\s,،.;:!-]*(?=(?:we ?['\u2019]?re|we (?:are|run)|it ?['\u2019]?s|it is|our (?:business|company) is"
                        r"|نحن|[اأإ]حنا|هو|هي)\b)", re.I)


def greeting(text: str) -> bool:
    return set(_plain_words(text).split()) <= _GREETING


def _names_a_business(text: str, country) -> bool:
    """A message that can be the owner's words for a business: not a question, a yes or no, "I don't know", a bare number, a
    greeting, the name of a country or an instruction to us."""
    return (bool(re.search(r"[^\W\d_]{3}", _norm(text))) and not asks(text) and not is_unknown(text) and plain_yes_no(text) is None
            and not _NO_ANSWER.search(_norm(text)) and not clean_untrusted(text, MAX_OWNER_TEXT)[1]
            and not set(_plain_words(text).split()) <= _TO_US and not plain_choice(country, text))


def _kept(text: str) -> str:
    """The owner's words as they are stored and shown: without invisible and right-to-left signs, addresses and long numbers. An Emirates
    ID goes first: `mask` would leave a part of one that stands on two lines."""
    return sendable(_typed(hide_registration(mask(clean_untrusted(without_personal(text), MAX_OWNER_TEXT)[0]))))


def _corrected(iv, s, q, text: str) -> bool:
    """"No, we are a factory", at any question but the one for the name: the kind of business that code reads in it counts from now
    on. In place of a confirmed one it waits for the owner's yes: "no, we are a small shop" may answer the question on the screen.
    A sentence that also speaks of VAT is left for the usual reading, so that this part is not lost."""
    if s.current == "q_company_name":
        return False
    read = parse_deterministic(q, said) if (said := _NO_WE_ARE.sub("", text)) != text else None
    if not read or about_vat(said) or read[SECTOR] in (OTHER, (confirmed(s) or ("",))[0]):
        return False
    iv.begin_turn(s)
    if iv.propose(s, q, read, _kept(text)):  # nothing was confirmed before
        iv.confirm(s, SECTOR)
    iv.advance(s)
    return True


def own_words(iv, s, text: str, words: dict):
    """The lines of the reply when the message is about "something else", or None when it is for the usual reading. The choice
    itself asks for the words. The next message that is not one of the other choices is kept as it is, without the numbers that
    may identify someone, and does not go to the AI."""
    q = iv.catalog.get(SECTOR)
    if _corrected(iv, s, q, text):
        return [] if SECTOR in s.pending else [words["saved"]]
    if s.current != SECTOR:
        return None
    read, asked = parse_deterministic(q, text), any(f["qid"] == SECTOR and f["detail"] == ASKED_WORDS for f in s.flags)
    if read == {SECTOR: OTHER}:
        iv.begin_turn(s)
        s.flag("uncertain", SECTOR, ASKED_WORDS)
        return [words["sector_words"]]
    usual = _norm(text) == _norm(words["usual_reply"])
    skipped = asked and (usual or is_unknown(text))  # "something else", and no words for it
    if read or not (skipped or asked and _names_a_business(text, iv.catalog.get("q_country"))):
        return None
    iv.begin_turn(s)
    iv.propose(s, q, {SECTOR: OTHER}, "" if skipped else _kept(text))
    iv.confirm(s, SECTOR)
    iv.advance(s)
    return None if usual else []  # that reply also settles every question that is left


def confirmed(s):
    """(the kind of business, the owner's words) once it counts, else None."""
    a = s.answers.get(SECTOR)
    return (a["values"][SECTOR], a.get("quote", "")) if a and a["status"] == "confirmed" else None


def fit(s, words: dict) -> str:
    """What the plan is built for, said once to an owner in another kind of business."""
    sector, said = confirmed(s)
    if sector == OTHER:
        return words["sector_other"].format(words=_own(said)) if said else words["sector_other_no_words"]
    return "" if sector == TRADING else words["sector_fit"].format(business=words[f"sector_{sector}"])


def told(shown) -> bool:
    """The owner has told us the kind of business (`shown`: what `not_covered` says). The plan itself does not hold this."""
    return shown != UNKNOWN


def needs(blueprint: dict, known: bool = True) -> list:
    """What the plan's kind of business needs beside the plan, for the gap report: one open entry for a person where we have no list."""
    listed = NEEDS["sectors"].get(blueprint["company"].get("industry")) if known else None
    return NOT_LISTED if listed is None else listed["needs"]


class Requests:
    """The component requests of one runtime, in memory and gone with it: one per company and need, filed once, so never more than
    the needs in our list. Nothing is drafted and nobody works on them here."""

    def __init__(self):
        self._library, self._key = Registry.load(P.REGISTRY_DIR), secrets.token_bytes(32)
        self._filed: dict = {}  # (company, need) -> (request id, its pipeline)
        self._lock = threading.Lock()  # looking for a request and filing it is one step

    def file(self, gap: dict, wanted: list, p) -> dict:
        """{need: request id}. A pipeline takes nothing over an hour after its last event, so each request has one of its own."""
        refs = {n["ref"] for n in wanted}
        asked = {r["ref"]: r for r in gap["component_requests"] if r["ref"] in refs}
        with self._lock:
            for ref, request in asked.items():
                if (p.tenant_id, ref) not in self._filed:
                    pipeline = ComponentRequests(None, self._library, owner_github="demo-host", integrity_key=self._key)
                    filed = pipeline.intake(request, replace(p, session_id=p.session_id or f"demo-{p.tenant_id}"),
                                            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
                    self._filed[p.tenant_id, ref] = filed["request"]["id"], pipeline
            return {ref: self._filed[p.tenant_id, ref][0] for ref in asked}

    def list(self) -> list:
        with self._lock:
            return [record for _, pipeline in self._filed.values() for record in pipeline.list()]


def not_covered(blueprint: dict, s, requests: Requests, p):
    """What the plan page says about this kind of business, or None for one that the plan and the library cover."""
    answer = confirmed(s)
    if answer is None:
        return dict(UNKNOWN)
    sector, said = answer
    if sector == OTHER:
        return {"kind": "person", **({"words": said} if said else {})}
    wanted = needs(blueprint)
    if not wanted:
        return None
    filed = requests.file(analyse(blueprint, Registry.load(P.REGISTRY_DIR), "sandbox", wanted), wanted, p)
    if not filed:
        return None
    entities = {e["id"]: e["labels"] for e in blueprint["entities"]}
    return {"kind": "listed", "note": NEEDS["note"],
            "needs": [{"ref": n["ref"], "label": n["labels"], "request": filed[n["ref"]]} for n in wanted if n["ref"] in filed],
            "mayNotNeed": [entities[x] for x in NEEDS["sectors"][sector]["mayNotNeed"] if x in entities]}
