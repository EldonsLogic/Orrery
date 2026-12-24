"""Payment reminders and typed questions in the practice company of the online judge demo (WEB-062, ADR-0141 item 7). Code works
out every draft and every figure (practice/reminders.py, practice/ask.py). The AI may only name one of our questions, when code
can't place the words; it reads the masked words and the list, nothing of the company. No words of a question are kept."""
from __future__ import annotations

import time
from urllib.parse import parse_qs

from ..datasets.plan_month import sample_month
from .online_store import LimitReached
from .practice import PracticeError
from .practice.ask import IDS, answer, ask, choice_request, open_words, read_ask, read_choice
from .practice.reminders import reminders

ASK_BYTES = 4000  # one question of 300 characters, each written the longest way


class Refused(Exception):
    def __init__(self, status: int, code: str, retry_after: int = 0):
        super().__init__(code)
        self.status, self.code, self.retry_after = status, code, retry_after


class Answers:
    """Two routes of `online.App`, with its sign-in, limits and line of calculations."""

    def _worked_out(self, space, make) -> tuple:
        """(200, what `make(plan, month, approved, digest)` says of the practice company as it is now) or (409, why not)."""
        with self._turn(space):
            plan = self._approved_plan(space)  # read here: this request may have waited behind a decision
            made = space.kept_practice(plan) or self._build(space, plan)
            if made.get("ok") is False:
                return 409, made
            try:
                return 200, make(plan, sample_month(plan), made["practice"]["approved"], space._given(plan))
            except PracticeError as exc:
                return 409, exc.body()

    def _reminders(self, env) -> tuple:
        """The drafts at the month's end, or with `?on=` those of a later day. An empty `on` is a day that can't be shown."""
        space = self._space(env)
        try:
            asked = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True, max_num_fields=2)
        except ValueError:
            asked = {"": []}
        if set(asked) - {"on"} or len(asked.get("on", [""])) != 1:
            raise Refused(400, "invalid_request")
        on = asked["on"][0] if asked else None
        self._approved_plan(space)
        return self._json(*self._worked_out(space, lambda plan, month, approved, digest: reminders(plan, month, approved, on, approved_digest=digest)))

    def _ask(self, env) -> tuple:
        space = self._space(env)  # signed in before the body is read
        asked = read_ask(self._object(env, ASK_BYTES))
        if asked is None:
            raise Refused(400, "invalid_request")
        plan, began = self._approved_plan(space), time.monotonic()
        chosen = self._choice(space, asked.text, plan) if asked.text is not None and space.choose else None

        def make(plan, month, approved, digest):
            if asked.text is None:
                return answer(asked.question, plan, month, approved, asked.lang, asked.about, approved_digest=digest)
            return ask(asked.text, plan, month, approved, asked.lang, lambda *_: chosen, approved_digest=digest)
        status, out = self._worked_out(space, make)
        self._log("asked", space=space.sid[:8], status=status, kind=out.get("kind", ""), by=out.get("by", ""), ms=round((time.monotonic() - began) * 1000))
        return self._json(status, out)

    def _choice(self, space, text: str, plan: dict):
        """The question the AI picks for words that code can't place, or None: the visitor then chooses. It is asked before the
        place in the line is taken, so a slow AI keeps no calculation waiting; it counts as one of the day's messages."""
        try:
            words = open_words(text, sample_month(plan))
        except ValueError:  # no sample month: `_worked_out` says so
            return None
        if not words:
            return None
        self._hold(space)
        try:
            self.store.count_message(space.sid)
            return read_choice(space.choose(choice_request(words, IDS)))
        except LimitReached:
            self._log("message_limit", space=space.sid[:8])
        except Exception as exc:  # noqa: BLE001 - no AI, no money left or a broken reply: the visitor chooses
            self._log("choice_failed", space=space.sid[:8], type=type(exc).__name__)
        finally:
            space.busy.release()
        return None
