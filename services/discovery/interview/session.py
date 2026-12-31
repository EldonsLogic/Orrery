"""Resumable interview session: plain data, JSON round trip, validated on load (stored state is untrusted)."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Optional

from .catalog import Catalog, ValueRejected, validate_values
from .limits import LIMITS

STATES = ("asking", "complete")
STATUSES = ("confirmed", "proposed", "default")
SOURCES = ("owner", "document", "template")
FLAG_KINDS = ("contradiction", "uncertain", "injection_suspected", "extraction_rejected",
              "ungrounded", "cross_check", "budget", "outside_request")
MAX_FLAGS = 200
MISFITS = ("", "new", "told")  # "new": the owner has not heard it yet
MAX_QUOTE = 300  # the owner's words kept beside an answer
MAX_OFFERED = 5  # amounts that one question about a limit names
MAX_AROUND = 4000  # the rest of their sentence on each side: at most a whole message


class SessionInvalid(ValueError):
    pass


def _words(d: dict) -> dict:
    """The stored words of the owner: the quote and, before and after it, the rest of the sentence."""
    around = d.get("around")
    if around is not None and not (isinstance(around, list) and len(around) == 2 and all(isinstance(x, str) for x in around)):
        raise SessionInvalid("bad words")
    return {**({"quote": str(d["quote"])[:MAX_QUOTE]} if d.get("quote") else {}),
            **({"around": [x[:MAX_AROUND] for x in around]} if around else {})}


@dataclass
class Session:
    id: str
    language: str = "en"
    state: str = "asking"
    current: Optional[str] = None
    answers: dict = field(default_factory=dict)   # qid -> {"values", "source", "status", "doc"?, "quote"?, "around"?}
    pending: dict = field(default_factory=dict)   # qid -> new values awaiting a contradiction decision
    flags: list = field(default_factory=list)     # {"kind", "qid", "detail", "turn"}
    retries: dict = field(default_factory=dict)   # qid -> failed attempts
    turns: int = 0
    port_calls: int = 0
    said: dict = field(default_factory=dict)      # qid -> {"quote", "around"?} behind a pending value
    unread: list = field(default_factory=list)    # limits the owner typed an amount for that is not kept: asked for before a usual one counts (`limits`)
    offers: dict = field(default_factory=dict)    # limit -> the amounts we ask about: {"typed", "values", "quote"?, "around"?}. Nothing of it counts before a yes
    doubts: dict = field(default_factory=dict)    # limit on the list that waits for a yes -> other amounts the owner wrote for it. No yes counts until they pick one (`Talk._settle`)
    misfit: str = ""                              # a VAT number of the owner is not kept: it did not fit their country, or was for the one before. One of `MISFITS`

    def flag(self, kind: str, qid: Optional[str], detail: str) -> None:
        if len(self.flags) < MAX_FLAGS:
            self.flags.append({"kind": kind, "qid": qid, "detail": detail[:200], "turn": self.turns})

    def to_dict(self) -> dict:
        return copy.deepcopy({"id": self.id, "language": self.language, "state": self.state,
                              "current": self.current, "answers": self.answers, "pending": self.pending, "said": self.said,
                              "flags": self.flags, "retries": self.retries, "turns": self.turns,
                              "port_calls": self.port_calls, "misfit": self.misfit, "unread": self.unread, "offers": self.offers, "doubts": self.doubts})

    @classmethod
    def from_dict(cls, d: Any, catalog: Catalog) -> "Session":
        try:
            if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"] or len(d["id"]) > 128:
                raise SessionInvalid("bad id")
            if d.get("language") not in ("ar", "en") or d.get("state") not in STATES:
                raise SessionInvalid("bad language or state")
            cur = d.get("current")
            if cur is not None and catalog.get(cur) is None:
                raise SessionInvalid("unknown current question")
            answers = {}
            for qid, a in (d.get("answers") or {}).items():
                q = catalog.get(qid)
                if q is None or not isinstance(a, dict) or a.get("status") not in STATUSES \
                        or a.get("source") not in SOURCES:
                    raise SessionInvalid(f"bad answer record {qid!r}")
                # a usual setting may be a marker such as "country_pack", which no typed answer may be
                usual = a["status"] == "default" and a["source"] == "template" and len(q.keys) == 1 \
                    and q.default is not None and a.get("values") == {q.keys[0]: q.default}
                answers[qid] = {"values": {q.keys[0]: q.default} if usual else validate_values(q, a.get("values")),
                                "source": a["source"],
                                "status": a["status"], **({"doc": str(a["doc"])[:80]} if a.get("doc") else {}),
                                **_words(a)}
            pending = {}
            for qid, v in (d.get("pending") or {}).items():
                q = catalog.get(qid)
                if q is None:
                    raise SessionInvalid("unknown pending question")
                pending[qid] = validate_values(q, v)
            flags = d.get("flags") or []
            if (not isinstance(flags, list) or len(flags) > MAX_FLAGS
                    or any(not isinstance(f, dict) or f.get("kind") not in FLAG_KINDS for f in flags)):
                raise SessionInvalid("bad flags")
            flags = [{"kind": f["kind"], "qid": f.get("qid"), "detail": str(f.get("detail", ""))[:200],
                      "turn": int(f.get("turn", 0))} for f in flags]
            said = {str(k): _words(v) for k, v in (d.get("said") or {}).items() if k in pending}
            retries = {str(k): int(v) for k, v in (d.get("retries") or {}).items() if catalog.get(str(k))}
            turns, calls = int(d.get("turns", 0)), int(d.get("port_calls", 0))
            if turns < 0 or calls < 0:
                raise SessionInvalid("negative counters")
            if d.get("misfit", "") not in MISFITS:
                raise SessionInvalid("bad misfit")
            unread = [x for x in LIMITS if x in (d.get("unread") or [])]
            offers = {x: {"typed": [str(w)[:MAX_QUOTE] for w in o["typed"]][:MAX_OFFERED], "values": [validate_values(catalog.get(x), {x: v})[x] for v in o["values"]][:MAX_OFFERED],
                          **_words(o)} for x in LIMITS if (o := (d.get("offers") or {}).get(x))}
            doubts = {x: [("" + w)[:MAX_QUOTE] for w in words][:MAX_OFFERED] for x in LIMITS if (words := (d.get("doubts") or {}).get(x))}
        except (ValueRejected, TypeError, ValueError, AttributeError, KeyError) as e:
            raise SessionInvalid(str(e)) from e
        return cls(d["id"], d["language"], d["state"], cur, answers, pending, flags, retries, turns, calls, said, unread, offers, doubts,
                   d.get("misfit", ""))


class InMemoryStore:
    """Reference store. A real store persists `to_dict()` JSON per tenant; load goes through `from_dict`."""

    def __init__(self) -> None:
        self._rows: dict = {}

    def save(self, s: Session) -> None:
        self._rows[s.id] = s.to_dict()

    def load(self, sid: str, catalog: Catalog) -> Optional[Session]:
        row = self._rows.get(sid)
        return None if row is None else Session.from_dict(row, catalog)
