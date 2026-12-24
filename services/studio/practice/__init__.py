"""The practice company of an approved plan (QA-009): the plan is built on an in-memory stand-in and a made-up month runs
on it. Nothing here is evidence about a real system, and the output, its `build` and its `month` say so (`standIn`,
`realSystemBuilt`); `held` and `released` carry no mark, so a page that shows them also shows `notices.month`.

    practise(blueprint, month)               the build, the month and the postings that wait for a person
    release(blueprint, month, approved_ids)  the same month with exactly those postings made

Code only: no AI, network, clock, file write or environment switch, and no team review, go-live or build state. Each call
makes its own objects and keeps nothing, so calls may run side by side; the same input gives the same output."""
from __future__ import annotations

import logging
import traceback

from .build import NOTICES, STAND_IN, PracticeError, build_plan, check_plan, checked_output, make_tools
from .month import check_month, run_month

__all__ = ["PracticeError", "practise", "release"]
_LOG = logging.getLogger(__name__)


def _run(blueprint: dict, month: dict, approved, with_build: bool) -> dict:
    plan, digest = check_plan(blueprint)   # first: it runs the plan validator, so the rest may read the plan freely
    try:
        tools = make_tools(plan)
        sample = check_month(month, plan)
        view, held, released = run_month(plan, sample, tools, digest, approved)
        out = {**STAND_IN, "notices": NOTICES, "planDigest": digest}
        if with_build:
            out["build"] = build_plan(plan, tools)
        else:
            out["released"] = released
        return checked_output({**out, "month": view, "held": held})
    except PracticeError:
        raise
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError) as exc:   # a plan the validator lets through and this code can't use
        # Type and place only, on the server: an error text can repeat a customer's words.
        _LOG.error("practice run failed type=%s at=%s", type(exc).__name__,
                   " > ".join(f"{f.name}:{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)))
        raise PracticeError("PRACTICE-PLAN", f"run: {type(exc).__name__}") from None


def practise(blueprint: dict, month: dict) -> dict:
    """`month` is a sample month in the shape of `services/datasets/plan_month.py`. Raises PracticeError."""
    return _run(blueprint, month, [], True)


def release(blueprint: dict, month: dict, approved_ids: list) -> dict:
    """`approved_ids` are ids from `held`. One id that is not waiting refuses the whole call and nothing is posted."""
    return _run(blueprint, month, approved_ids, False)
