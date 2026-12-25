"""Which month or day a report can be run for, and what time that covers. One rule for the report routes
(contracts/report-routes.md) and the chat (ADR-0168).

A period is a real calendar month or day, not later than today in the company's own time zone and not more than ten
years back. A month here is a calendar month, because that is what a metric is defined by (`grain`): the company's
fiscal year gives no other period, and a quarter or a year is refused."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from metrics.registry import MINOR_UNITS, parse_window
from metrics.words import NOT_OFF, WHOLE

from .errors import ReportError

MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DAY = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")
YEARS_BACK = 10  # proposed (ADR-0126 item 14)
# The rule a figure counts by, in words (ADR-0172): a document counts on its own date, the one the books use. Arabic is
# UNREVIEWED. No date stands right before a full stop: the chat's privacy mask would take it for a number.
_COUNTING = {
    "en": {"month": "The month {period} covers every document with a booking date from {start} to {end}, both days included.",
           "as_of": "The balance on {as_of} covers every document with a booking date up to that day.",
           "open": "This period is not over yet.",
           "branch": "The figures cover the branch {branch} only. Records without a branch, or of a branch that is no "
                     "longer in the setup, count only in the figure for the whole company.",
           "rule": "The booking date is the date in the books, not the day of entry, so a figure can still change when a "
                   "document is entered late."},
    "ar": {"month": "يشمل الشهر {period} كل مستند تاريخ قيده من {start} إلى {end}، بما فيهما هذان اليومان.",
           "as_of": "يشمل الرصيد في {as_of} كل مستند تاريخ قيده حتى ذلك اليوم.",
           "open": "هذه الفترة لم تنته بعد.",
           "branch": "تشمل الأرقام فرع {branch} فقط. أما السجلات من دون فرع، أو لفرع لم يعد ضمن إعداد الشركة، فلا تُحتسب إلا في رقم الشركة كلها.",
           "rule": "تاريخ القيد هو التاريخ في الدفاتر، لا يوم الإدخال، لذلك قد يتغير الرقم إذا أُدخل مستند متأخرًا."},
}


def fmt(rx, v) -> bool:
    return isinstance(v, str) and rx.fullmatch(v) is not None


def real_day(v) -> date | None:
    if not fmt(DAY, v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def floor_day(today: date) -> date:
    try:
        return today.replace(year=today.year - YEARS_BACK)
    except ValueError:  # 29 February
        return today.replace(year=today.year - YEARS_BACK, day=28)


def month_ok(v, today: date) -> bool:
    if not fmt(MONTH, v):
        return False
    y, m = int(v[:4]), int(v[5:])
    low = floor_day(today)
    return (low.year, low.month) <= (y, m) <= (today.year, today.month)


def day_ok(v, today: date) -> bool:
    d = real_day(v)
    return d is not None and floor_day(today) <= d <= today


def company_day(profile, now: datetime) -> tuple:
    """(currency, today) of a company, today in its own time zone. Raises on any doubt; nothing is assumed."""
    currency = profile["currency"]
    if currency not in MINOR_UNITS or now.tzinfo is None:
        raise ValueError("currency or clock")
    return currency, now.astimezone(ZoneInfo(profile["timezone"])).date()


def run_params(grains, period, as_of, today: date) -> dict:
    """The period of a run, checked against what the report's figures are defined by: `month`, `as_of` or both.
    A month without a day takes the month's last day for its balances, or today while the month runs. RPT-010 for a
    period that is missing or not possible, and for one that no figure would use: it is never left out in silence."""
    by_month, by_day = "month" in grains, "as_of" in grains
    if period is None:
        fits = as_of is not None and by_day and not by_month
    else:
        fits = month_ok(period, today) and (as_of is None or (by_month and by_day))
    if not fits or (as_of is not None and not day_ok(as_of, today)):
        raise ReportError("RPT-010")
    if as_of is None:
        as_of = min(parse_window("month", {"period": period})[1] - timedelta(days=1), today).isoformat()
    return {**({"period": period} if by_month else {}), **({"as_of": as_of} if by_day else {})}


def counting(params: dict, today: date, branch: dict | None = None) -> dict:
    """What the figures of these params cover and by which rule, in words: the same limits the metric layer uses.
    `branch`: the names of the branch they are limited to."""
    parts, still_open = [], False
    for grain, key in (("month", "period"), ("as_of", "as_of")):
        if key in params:
            start, end = parse_window(grain, params)
            still_open = still_open or today < end
            parts.append((grain, {key: params[key], "start": start.isoformat(), "end": (end - timedelta(days=1)).isoformat()}))
    return {lang: " ".join([t[grain].format(**v) for grain, v in parts] + [t["open"]] * still_open + [t["rule"], NOT_OFF[lang]]
                           + [t["branch"].format(branch=branch[lang]) if branch else WHOLE[lang]])
            for lang, t in _COUNTING.items()}
