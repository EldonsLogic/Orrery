"""The kind of business in the demo interview (WEB-062): the owner's own words for "something else", and what the plan does not cover.

The plan is the one template we have, for buying, storing and selling goods. For another kind of business the parts it lacks
come from a list written by hand (`sector_needs.json`). They go into the plan's gap report, and each one becomes a request in
the component request pipeline (BPL-016). Nothing here calls an AI, and no need is made up for a business we have no list for."""
from __future__ import annotations

import json
import re
import secrets
from dataclasses import replace
from datetime import datetime, timezone

from . import _paths as P  # apphost has put services/discovery and services/operate on the path

from component_request.pipeline import ComponentRequests  # noqa: E402
from gap_analysis import analyse  # noqa: E402
from interview.extract import _NO_ANSWER, _norm, asks, clean_untrusted, is_unknown, parse_deterministic, plain_yes_no  # noqa: E402
from interview.extract import MAX_OWNER_TEXT  # noqa: E402
from interview.free_text import _typed, hide_registration  # noqa: E402
from privacy.mask import mask  # noqa: E402
from registry import Registry  # noqa: E402

from .talk import _own, sendable  # noqa: E402

SECTOR, OTHER, TRADING = "q_sector", "other", "trading_distribution"
NEEDS = json.loads((P.REPO / "services/discovery/templates/trading-distribution/sector_needs.json").read_text(encoding="utf-8"))
BUSINESS = tuple(f"sector_{x}" for x in NEEDS["sectors"] if x != TRADING)  # "your shop", in `apphost_labels.json`
ASKED_WORDS = "none of the choices: asked for the owner's own words"


def _names_a_business(text: str) -> bool:
    """A message that can be the owner's words for a business: not a question, a yes or no, "I don't know", a bare number or an
    instruction to us."""
    return (bool(re.search(r"[^\W\d_]{3}", _norm(text))) and not asks(text) and not is_unknown(text) and plain_yes_no(text) is None
            and not _NO_ANSWER.search(_norm(text)) and not clean_untrusted(text, MAX_OWNER_TEXT)[1])


def own_words(iv, s, text: str, words: dict):
    """The lines of the reply when the message is about "something else", or None when it is for the usual reading. The choice
    itself asks for the words. The next message that is not one of the other choices is kept as it is, without the numbers that
    may identify someone, and does not go to the AI."""
    if s.current != SECTOR:
        return None
    q = iv.catalog.get(SECTOR)
    read, asked = parse_deterministic(q, text), any(f["qid"] == SECTOR and f["detail"] == ASKED_WORDS for f in s.flags)
    if read == {SECTOR: OTHER}:
        iv.begin_turn(s)
        s.flag("uncertain", SECTOR, ASKED_WORDS)
        return [words["sector_words"]]
    usual = _norm(text) == _norm(words["usual_reply"])
    skipped = asked and (usual or is_unknown(text))  # "something else", and no words for it
    if read or not (skipped or asked and _names_a_business(text)):
        return None
    iv.begin_turn(s)
    iv.propose(s, q, {SECTOR: OTHER}, "" if skipped else sendable(_typed(hide_registration(mask(text)))))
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


def needs(blueprint: dict) -> list:
    """What the plan's kind of business needs beside the plan, for the gap report."""
    return NEEDS["sectors"].get(blueprint["company"].get("industry"), {}).get("needs", [])


class Requests:
    """The component requests of this host, in memory. Nothing is drafted here: an engineer or a reviewer goes on from them."""

    def __init__(self):
        self._store = ComponentRequests(None, Registry.load(P.REGISTRY_DIR), owner_github="demo-host",
                                        integrity_key=secrets.token_bytes(32))

    def file(self, gap: dict, wanted: list, p) -> dict:
        """{need: request id}. The pipeline returns the open request for a need that was filed before."""
        now, refs = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), {n["ref"] for n in wanted}
        caller = replace(p, session_id=p.session_id or f"demo-{p.tenant_id}")
        return {r["ref"]: self._store.intake(r, caller, now)["request"]["id"] for r in gap["component_requests"] if r["ref"] in refs}

    def list(self) -> list:
        return self._store.list()


def not_covered(blueprint: dict, s, requests: Requests, p):
    """What the plan page says about this kind of business, or None for the one the plan is built for."""
    answer = confirmed(s)
    if answer is None:
        return {"kind": "unknown"}
    sector, said = answer
    if sector == OTHER:
        return {"kind": "person", **({"words": said} if said else {})}
    wanted = needs(blueprint)
    if not wanted:
        return None
    filed = requests.file(analyse(blueprint, Registry.load(P.REGISTRY_DIR), "sandbox", wanted), wanted, p)
    entities = {e["id"]: e["labels"] for e in blueprint["entities"]}
    return {"kind": "listed", "note": NEEDS["note"],
            "needs": [{"ref": n["ref"], "label": n["labels"], "request": filed[n["ref"]]} for n in wanted if n["ref"] in filed],
            "mayNotNeed": [entities[x] for x in NEEDS["sectors"][sector]["mayNotNeed"] if x in entities]}
