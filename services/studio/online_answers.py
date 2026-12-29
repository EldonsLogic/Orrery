"""Payment reminders, typed questions, search, the list of tools and the accountant's view in the online judge demo (WEB-062, ADR-0141 item 7). Code works
out every draft and every figure (practice/reminders.py, practice/ask.py). The AI may only name one of our questions, when code
can't place the words. It reads the list and the words as `ask.open_words` leaves them: phone numbers and the like are hidden, and
so are digits, document numbers and the names of the sample customers, suppliers and items. Any other name goes as it was typed.
No words of a question are kept."""
from __future__ import annotations

import hashlib
import time
from urllib.parse import parse_qs

from ..datasets.plan_month import sample_month
from .online_store import LimitReached
from .pace import Busy
from .practice import PracticeError
from .practice.accountant import accountant_rows
from .practice.ask import IDS, answer, ask, choice_request, open_words, read_ask, read_choice
from .practice.find import find
from .practice.reminders import reminders
from .practice.tool_list import company_name, tool_rows

ASK_BYTES = 4000  # one question of 300 characters, each written the longest way
PICK_KEPT = 120  # seconds the AI's pick is remembered; the page sends a question again for about half a minute


class Refused(Exception):
    """`making`: what was asked for is being made, so the page says that and asks again until it is there."""

    def __init__(self, status: int, code: str, retry_after: int = 0, making: bool = False):
        super().__init__(code)
        self.status, self.code, self.retry_after, self.making = status, code, retry_after, making


class Answers:
    """The routes of `online.App` that work something out when it is asked, with its sign-in and limits. They read a company that is made in a line of their own, so an
    approval or a new company never waits behind questions."""

    def _paced(self, space, env, what: str = "asks") -> None:
        try:
            self.pace.work(space.sid, self._source(env), what)
        except Busy:
            raise Refused(429, "busy", 2) from None

    def _worked_out(self, space, make) -> tuple:
        """(200, what `make(plan, month, approved, digest, made)` says of the practice company as it is now) or (409, why not)."""
        with self._turn(space, self._line if self._kept(space) is None else self._reads):
            plan = self._approved_plan(space)  # read here: this request may have waited behind a decision
            made = space.kept_practice(plan) or self._build(space, plan)
            if made.get("ok") is False:
                return 409, made
            try:
                return 200, make(plan, sample_month(plan), made["practice"]["approved"], space._given(plan), made)
            except PracticeError as exc:
                return 409, exc.body()

    def _reminders(self, env) -> tuple:
        """The drafts at the month's end, or with `?on=` those of a later day. An empty `on` is a day that can't be shown."""
        space = self._space(env)
        self._paced(space, env)
        try:
            asked = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True, max_num_fields=2)
        except ValueError:
            asked = {"": []}
        if set(asked) - {"on"} or len(asked.get("on", [""])) != 1:
            raise Refused(400, "invalid_request")
        on = asked["on"][0] if asked else None
        self._approved_plan(space)
        return self._json(*self._worked_out(space, lambda plan, month, approved, digest, made: reminders(plan, month, approved, on, approved_digest=digest, made=made)))

    def _ask(self, env) -> tuple:
        space = self._space(env)  # signed in before the body is read
        self._paced(space, env)
        asked = read_ask(self._object(env, ASK_BYTES))
        if asked is None:
            raise Refused(400, "invalid_request")
        plan, began = self._approved_plan(space), time.monotonic()
        chosen, spent = self._choice(space, asked.text, plan) if asked.text is not None and space.choose else (None, False)

        def make(plan, month, approved, digest, made):
            if asked.text is None:
                return answer(asked.question, plan, month, approved, asked.lang, asked.about, approved_digest=digest, made=made)
            return ask(asked.text, plan, month, approved, asked.lang, lambda *_: chosen, approved_digest=digest, made=made)
        status, out = self._worked_out(space, make)
        if spent and out.get("kind") == "unsure":
            out = {**out, "aiLimit": True}  # the page says why the AI didn't choose
        self._log("asked", space=space.sid[:8], status=status, kind=out.get("kind", ""), by=out.get("by", ""), ms=round((time.monotonic() - began) * 1000))
        return self._json(status, out)

    def _company(self, env) -> tuple:
        """The name on the plan this judge approved, for the line above every page of the practice company."""
        return self._json(200, {"company": company_name(self._approved_plan(self._space(env)))})

    def _of_plan(self, rows, env) -> tuple:
        """What `rows` lists of the approved plan alone."""
        space = self._space(env)
        self._paced(space, env)
        self._approved_plan(space)
        return self._json(*self._worked_out(space, lambda plan, month, approved, digest, made: rows(plan, approved_digest=digest)))

    def _find(self, env) -> tuple:
        """Names in the practice company, as one role of the plan. The words are in the body and stay out of every log."""
        space = self._space(env)  # signed in before the body is read
        self._paced(space, env)
        asked = self._object(env, ASK_BYTES)
        if set(asked) != {"role", "text"}:
            raise Refused(400, "invalid_request")
        self._approved_plan(space)
        return self._json(*self._worked_out(space, lambda plan, month, approved, digest, made: find(
            plan, made["records"], role=asked["role"], text=asked["text"], approved_digest=digest)))

    def _choice(self, space, text: str, plan: dict) -> tuple:
        """(the question the AI picks for words that code can't place, or None: the visitor then chooses; whether the day's picks are used
        up). It is asked before the place in the line is taken, so a slow AI keeps no calculation waiting, and it holds only `picking`,
        so this judge can approve meanwhile. The same words within PICK_KEPT get the pick they had."""
        try:
            words = open_words(text, plan, sample_month(plan), approved_digest=space._given(plan))
        except ValueError:  # no sample month, or another plan than the approved one: `_worked_out` says so
            return None, False
        if not words:
            return None, False
        key = hashlib.sha256(words.encode("utf-8", "surrogatepass")).digest()
        if not space.picking.acquire(blocking=False):
            raise Refused(429, "busy", 2)
        try:
            if space.closed or space.busy.locked():  # left, or its answer could not be worked out now: the AI isn't asked for nothing
                raise Refused(429, "busy", 2)
            if space.picked and space.picked[0] == key and self._clock() - space.picked[1] < PICK_KEPT:
                return space.picked[2], False
            self.store.count_pick(space.sid)
            chosen = None
            try:
                chosen = read_choice(space.choose(choice_request(words, IDS)))
            except Exception as exc:  # noqa: BLE001 - no AI, no money left or a broken reply: the visitor chooses
                self._log("choice_failed", space=space.sid[:8], type=type(exc).__name__)
            space.picked = key, self._clock(), chosen
            return chosen, False
        except LimitReached:
            self._log("question_limit", space=space.sid[:8])
            return None, True
        finally:
            space.picking.release()
