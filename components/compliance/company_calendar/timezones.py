"""Company time zones (CMP-026): store UTC, show local time, derive the local business date.

Offsets and daylight-saving transitions come only from the IANA tz database through `zoneinfo`; this module
knows no offset and no transition date. Rules and sources: docs/architecture/calendars-and-locale.md, "Time zones".
Zone names are the `timezone` of `CompanyCalendarSettings`. Every refusal is a `CalendarSettingsError`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from components.compliance.country_pack.loader import is_company_zone

from .settings import CalendarSettingsError


def company_zone(name: str) -> ZoneInfo:
    """The IANA zone called exactly `name`; anything else is refused with `invalid_timezone`, never defaulted."""
    if not is_company_zone(name):
        raise CalendarSettingsError("invalid_timezone")
    return ZoneInfo(name)


def to_local(instant: datetime, zone_name: str) -> datetime:
    """A stored UTC instant as the company's local time, for display.

    The instant must be timezone-aware in a zone that is UTC all year: `timezone.utc`, `ZoneInfo("UTC")` or
    another fixed zero offset. A naive value is refused (`naive_datetime`) rather than guessed to be UTC or
    server time. Any other zone is refused (`not_utc`), including one whose offset is zero only on some dates
    (Europe/London in winter), so the answer does not depend on the season of the value.
    """
    if not isinstance(instant, datetime):
        raise CalendarSettingsError("invalid_datetime")
    if instant.utcoffset() is None:
        raise CalendarSettingsError("naive_datetime")
    # `utcoffset(None)` (no particular date): `datetime.timezone` and `zoneinfo` answer only for a zone whose
    # offset never changes, and None otherwise. The second check keeps a third-party tzinfo honest.
    if instant.tzinfo.utcoffset(None) != timedelta(0) or instant.utcoffset() != timedelta(0):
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
