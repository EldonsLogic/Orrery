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
from metrics.words import WHOLE

from .errors import ReportError

MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DAY = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")
YEARS_BACK = 10  # proposed (ADR-0126 item 14)
# The rule a figure counts by, in words. The metric layer cuts by the moment an event was recorded (`occurred_at`), at
# midnight UTC; the limits are shown in company time. Arabic is UNREVIEWED.
_COUNTING = {
    "en": {"month": "The month {period} covers everything recorded from {start} to {end}, company time.",
           "as_of": "The balance on {as_of} covers everything recorded up to {end}, company time.",
           "open": "This period is not over yet.",
           "branch": "The figures cover the branch {branch} only. Records without a branch, or of a branch that is no "
                     "longer in the setup, count only in the figure for the whole company.",
           "rule": "A document counts at the time it was recorded, not by the date written on it."},
    "ar": {"month": "يشمل الشهر {period} كل ما سُجّل من {start} إلى {end} بتوقيت الشركة.",
           "as_of": "يشمل الرصيد في {as_of} كل ما سُجّل حتى {end} بتوقيت الشركة.",
           "open": "هذه الفترة لم تنته بعد.",
           "branch": "تشمل الأرقام فرع {branch} فقط. أما السجلات من دون فرع، أو لفرع لم يعد ضمن إعداد الشركة، فلا تُحتسب إلا في رقم الشركة كلها.",
           "rule": "يُحتسب المستند في وقت تسجيله، لا بالتاريخ المكتوب عليه."},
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
    """(currency, time zone, today there) of a company. Raises on any doubt; nothing is assumed."""
    currency = profile["currency"]
    if currency not in MINOR_UNITS or now.tzinfo is None:
        raise ValueError("currency or clock")
    zone = ZoneInfo(profile["timezone"])
    return currency, zone, now.astimezone(zone).date()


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
        as_of = min(parse_window("month", {"period": period})[1].date() - timedelta(days=1), today).isoformat()
    return {**({"period": period} if by_month else {}), **({"as_of": as_of} if by_day else {})}


def counting(params: dict, zone, now: datetime, branch: dict | None = None) -> dict:
    """What the figures of these params cover and by which rule, in words: the same limits the metric layer uses.
    `branch`: the names of the branch they are limited to."""
    parts, still_open = [], False
    for grain, key in (("month", "period"), ("as_of", "as_of")):
        if key in params:
            start, end = parse_window(grain, params)
            local = {"end": end.astimezone(zone)}
            if grain == "month":
                local["start"] = start.astimezone(zone)
            still_open = still_open or now < end
            parts.append((grain, {key: params[key], **{k: v.strftime("%Y-%m-%d %H:%M") for k, v in local.items()}}))
    return {lang: " ".join([t[grain].format(**v) for grain, v in parts] + [t["open"]] * still_open + [t["rule"]]
                           + [t["branch"].format(branch=branch[lang]) if branch else WHOLE[lang]])
            for lang, t in _COUNTING.items()}
