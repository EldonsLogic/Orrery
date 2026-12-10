"""Company time zones (CMP-026): store UTC, show local time, derive the local business date.

Offsets and daylight-saving transitions come only from the IANA tz database through `zoneinfo`; this module
knows no offset and no transition date. Rules and sources: docs/architecture/calendars-and-locale.md, "Time zones".
Zone names are the `timezone` of `CompanyCalendarSettings`. Every refusal is a `CalendarSettingsError`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from .settings import CalendarSettingsError

# Files some tz databases ship that do not name a place. `localtime` is whatever the server happens to be set to.
_NOT_A_COMPANY_ZONE = frozenset({"localtime", "posixrules", "Factory"})


@cache
def _known_zones() -> frozenset[str]:
    return frozenset(available_timezones()) - _NOT_A_COMPANY_ZONE


def company_zone(name: str) -> ZoneInfo:
    """The IANA zone called exactly `name`; anything else is refused with `invalid_timezone`, never defaulted."""
    if not isinstance(name, str) or name not in _known_zones():
        raise CalendarSettingsError("invalid_timezone")
    return ZoneInfo(name)


def to_local(instant: datetime, zone_name: str) -> datetime:
    """A stored UTC instant as the company's local time, for display.

    The instant must be timezone-aware with a zero offset. A naive value is refused (`naive_datetime`) rather
    than guessed to be UTC or server time; any other offset is refused too (`not_utc`).
    """
    if not isinstance(instant, datetime):
        raise CalendarSettingsError("invalid_datetime")
    if instant.utcoffset() is None:
        raise CalendarSettingsError("naive_datetime")
    if instant.utcoffset() != timedelta(0):
        raise CalendarSettingsError("not_utc")
    zone = company_zone(zone_name)
    try:
        return instant.astimezone(zone)
    except OverflowError:
        raise CalendarSettingsError("calendar_range") from None


def business_date(instant: datetime, zone_name: str) -> date:
    """The company's local calendar date at a UTC instant: a document's "today", not the UTC date."""
    return to_local(instant, zone_name).date()


def to_utc(local_time: datetime, zone_name: str, *, repeated: str | None = None) -> datetime:
    """A local wall-clock time (no tzinfo, for example typed into a form) as the UTC instant to store.

    A time the clocks skipped is refused (`nonexistent_local_time`). A time the clocks showed twice is refused
    (`ambiguous_local_time`) unless the caller says which one it means: `repeated="earlier"` or `"later"`.
    `repeated` has no effect on a time that happened once.
    """
    if not isinstance(local_time, datetime) or local_time.tzinfo is not None:
        raise CalendarSettingsError("invalid_local_time")
    if repeated not in (None, "earlier", "later"):
        raise CalendarSettingsError("invalid_repeated_choice")
    zone = company_zone(zone_name)
    instants = set()
    try:
        for fold in (0, 1):
            candidate = local_time.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            # A skipped time does not survive the round trip: it comes back as a different wall time.
            if candidate.astimezone(zone).replace(tzinfo=None) == local_time:
                instants.add(candidate)
    except OverflowError:
        raise CalendarSettingsError("calendar_range") from None
    if not instants:
        raise CalendarSettingsError("nonexistent_local_time")
    if len(instants) > 1 and repeated is None:
        raise CalendarSettingsError("ambiguous_local_time")
    return max(instants) if repeated == "later" else min(instants)
