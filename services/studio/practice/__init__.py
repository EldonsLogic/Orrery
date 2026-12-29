"""The practice company of an approved plan (QA-009): the plan is built on an in-memory stand-in and a made-up month runs
on it. Nothing here is evidence about a real system, and the output, its `build` and its `month` say so (`standIn`,
`realSystemBuilt`); `held` and `released` carry no mark, so a page that shows them also shows `notices.month`.

    practise(blueprint, month, approved_digest=d)               the build, the month and the postings that wait for a person
    release(blueprint, month, approved_ids, approved_digest=d)  the same month with exactly those postings made

`approved_digest` is the `content_digest` (build_state.canon) of the plan the owner approved; a plan with another digest is
refused before anything runs. That is the only check of approval: this package can't see who approved, or whether anyone did,
and does not read `meta.buildState`, which the product's approval leaves as it is. The calling server passes the digest its
approval was given on, never one from a request; one computed from the very plan it passes checks nothing by itself.

Code only: no AI, network, clock, file write or environment switch, and no team review, go-live or build state. Each call
makes its own objects and keeps nothing, so calls may run side by side; the same input gives the same output."""
from __future__ import annotations

import hmac
import logging
import traceback
from contextlib import contextmanager

from .build import NOTICES, STAND_IN, PracticeError, accepted, build_plan, check_plan, checked_output, make_tools
from .month import check_month, run_month

__all__ = ["PracticeError", "practise", "release"]
_LOG = logging.getLogger(__name__)


def approved_plan(blueprint: dict, approved_digest: str) -> tuple:
    """(own copy, digest) of the plan, refused when it is not the one the owner approved. First in every call: it runs the plan
    validator, so the rest may read the plan freely."""
    plan, digest = check_plan(blueprint)
    if type(approved_digest) is not str or not hmac.compare_digest(digest.encode(), approved_digest.encode(errors="replace")):
        raise PracticeError("PRACTICE-PLAN", "plan: not the approved one")
    return plan, digest


@contextmanager
def closed():
    """A plan or a month the checks let through and this code can't use leaves as a plain PracticeError."""
    try:
        yield
    except PracticeError:
        raise
    except (ArithmeticError, AttributeError, LookupError, StopIteration, TypeError, ValueError) as exc:
        # Type and place only, on the server: an error text can repeat a customer's words.
        _LOG.error("practice run failed type=%s at=%s", type(exc).__name__,
                   " > ".join(f"{f.name}:{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)))
        raise PracticeError("PRACTICE-PLAN", f"run: {type(exc).__name__}") from None


@accepted.remembered()  # the check of the plan, the compiler and the stand-in read the same plan against the same schema
def _run(blueprint: dict, month: dict, approved, with_build: bool, approved_digest: str) -> dict:
    plan, digest = approved_plan(blueprint, approved_digest)
    with closed():
        tools = make_tools(plan)
        sample = check_month(month, plan)
        view, held, released = run_month(plan, sample, tools, digest, approved)
        out = {**STAND_IN, "notices": NOTICES, "planDigest": digest}
        if with_build:
            out["build"] = build_plan(plan, tools)
        else:
            out["released"] = released
        return checked_output({**out, "month": view, "held": held})


def practise(blueprint: dict, month: dict, *, approved_digest: str) -> dict:
    """`month` is a sample month in the shape of `services/datasets/plan_month.py`; `approved_digest` is the digest of the plan
    the owner approved (see above). Raises PracticeError."""
    return _run(blueprint, month, [], True, approved_digest)


def release(blueprint: dict, month: dict, approved_ids: list, *, approved_digest: str) -> dict:
    """`approved_ids` are ids from `held`. One id that is not waiting, or a payment whose invoice still waits and is not among
    them, refuses the whole call and nothing is posted. `approved_digest` as in `practise`."""
    return _run(blueprint, month, approved_ids, False, approved_digest)
