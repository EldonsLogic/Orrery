"""Holiday calendars per country in three layers: computed, announced, company override (CMP-024).

Spec: docs/specs/company-calendar-settings.md section 7. Holidays are stored and returned as Gregorian dates; Hijri
is only the rule layer (RULES 31), read from the pinned Umm al-Qura tables of `hijridate` (CMP-022). Precedence:
company override, then announced date, then computed date (Q-12). Announced dates come only from the resolved pack's
`holidays.announcedDates`: the pack owner publishes them through a pack patch release (partner decision 2 A), so no
caller or company can supply one. They apply forward only (Q-607): an announcement never changes its own
`announcedOn` day or an earlier one (partner decision 5 A).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from components.compliance.country_pack import resolve_country_pack

from .settings import CalendarSettingsError, _check_date, _library, _to_date

HIJRI_MIN_YEAR = 1365  # Q-145: refuse Hijri dates before 1365 AH until the table is confirmed
HIJRI_MAX_YEAR = 1500  # last year of the pinned tables (Q-146)
LAYERS = ("computed", "announced", "override")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")  # date.fromisoformat alone also accepts 20261210 and week dates
# ASCII host, no user, printable path; `_https_url_ok` also asks for a letter or digit in each host label and a
# port of 1 to 65535 (review L5)
_HTTPS_URL = re.compile(r"https://(?P<host>[A-Za-z0-9.-]+)(?::(?P<port>[0-9]{1,5}))?(?:/[!-~]*)?")
_URL_MAX = 2048  # typo and abuse guard on the returned `source`, not a legal limit
_OVERRIDE_KEYS = {"action", "date", "movedTo", "labels", "reason"}
_ANNOUNCEMENT_KEYS = {"holidayId", "occurrenceYear", "dates", "announcedOn", "sourceUrl", "accessed"}
_ANNOUNCED_PATH = "holidays.announcedDates"
_REASON_MAX = 200  # contracts/blueprint.schema.json holidays.overrides.reason maxLength
# Typo guard on one announcement entry (partner decision 6 A): our own limit, not law. Refused as
# `implausible_announcement`.
_ANNOUNCED_DAYS_MAX = 14  # listed days per entry (counted, not the span from first to last)
_ANNOUNCED_GAP_MAX = 2  # unlisted days between two consecutive listed days (Thu and Sun: Fri and Sat, so 2)
NO_REASON = "no reason given"  # audit value for a missing or blank reason (partner decision); not display text


@dataclass(frozen=True)
class HolidayRule:
    """An inclusive span from `start` to `end`, or `length` days from `start` (exactly one of the two). `calendar`
    "hijri": Umm al-Qura month and day within one Hijri year, and a start day the month does not have that year
    (day 30) is skipped. `calendar` "gregorian": month and day."""
    holiday_id: str
    calendar: str
    start: tuple[int, int]
    end: tuple[int, int] | None
    source: str  # URL, or "UNVERIFIED"
    accessed: str | None = None  # YYYY-MM-DD, with a URL only
    from_year: int | None = None  # first Gregorian year the rule applies (gregorian rules)
    length: int | None = None  # days, counted from the start day, when `end` is None
    sourced_from: int | None = None  # first Gregorian year the source covers; earlier days are labelled UNVERIFIED


_UAE = "https://u.ae/en/information-and-services/public-holidays-and-religious-affairs/public-holidays"
_SA = ("https://www.hrsd.gov.sa/sites/default/files/2023-02/"
       "The%20Implementing%20Regulations%20of%20Labor%20Law%20and%20its%20Annexes.pdf")
_U = "UNVERIFIED"
# Rule data per calendarRef (id, version). Every rule is UNVERIFIED unless it names a source it was read from.
# The UAE, Egypt and Qatar fix Islamic holidays by moon sighting, so their computed Hijri dates are a forecast only.
# EG, QA and the other SA rules: no official holiday source found (docs/research/cmp-037-official-sources.md);
# values from general knowledge, to be confirmed by a local accountant before they drive payroll.
_RULES: dict[tuple[str, str], tuple[HolidayRule, ...]] = {
    # SA Eids, private sector: Implementing Regulations of the Labor Law, Article 24 (I), read 2026-12-10 in the
    # ministry's PDF (page 28; file created March 2020: later amendments were not read, and days before 2020 are
    # labelled UNVERIFIED because earlier editions were not read either): Eid al-Fitr is 4 days from
    # the day after 29 Ramadan (Umm al-Qura), so (9, 30) with the day-30 skip; Eid al-Adha is 4 days from Arafat.
    # Same wording on https://www.hrsd.gov.sa/en/knowledge-centre/articles/322 (read 2026-12-10). Article 24 (II)
    # weekend compensation days are not computed. National Day is "the first day of Libra" there; 23 September is our
    # reading (UNVERIFIED). Founding day is not in that text (UNVERIFIED).
    ("sa.holidays", "0.1.0"): (
        HolidayRule("founding_day", "gregorian", (2, 22), (2, 22), _U, from_year=2022),
        HolidayRule("eid_al_fitr", "hijri", (9, 30), None, _SA, "2026-12-10", length=4, sourced_from=2020),
        HolidayRule("eid_al_adha", "hijri", (12, 9), (12, 12), _SA, "2026-12-10", sourced_from=2020),
        HolidayRule("national_day", "gregorian", (9, 23), (9, 23), _U),
    ),
    # Read 2026-12-10 (page "Updated on: 29 Oct 2026", citing Cabinet Resolution No. 27 of 2024, which was not read):
    # Eid al-Fitr is 30 Ramadan when the month has 30 days (the page's footnote), then 1 to 3 Shawwal; no holiday
    # moves off a weekend. The resolution's effective date was not read, so days before 2025 are labelled UNVERIFIED.
    ("ae.holidays", "0.1.0"): tuple(HolidayRule(*r, _UAE, "2026-12-10", sourced_from=2025) for r in (
        ("new_year", "gregorian", (1, 1), (1, 1)),
        ("eid_al_fitr", "hijri", (9, 30), (10, 3)),
        ("arafat_day", "hijri", (12, 9), (12, 9)),
        ("eid_al_adha", "hijri", (12, 10), (12, 12)),
        ("islamic_new_year", "hijri", (1, 1), (1, 1)),
        ("prophet_birthday", "hijri", (3, 12), (3, 12)),
        ("national_day", "gregorian", (12, 2), (12, 3)),
    )),
    # Sham el-Nessim follows Orthodox Easter and is left to the announced layer; Egypt often moves holidays by decree.
    ("eg.holidays", "0.1.0"): (
        HolidayRule("coptic_christmas", "gregorian", (1, 7), (1, 7), _U),
        HolidayRule("revolution_day_january", "gregorian", (1, 25), (1, 25), _U),
        HolidayRule("sinai_liberation_day", "gregorian", (4, 25), (4, 25), _U),
        HolidayRule("labour_day", "gregorian", (5, 1), (5, 1), _U),
        HolidayRule("revolution_day_june", "gregorian", (6, 30), (6, 30), _U),
        HolidayRule("revolution_day_july", "gregorian", (7, 23), (7, 23), _U),
        HolidayRule("armed_forces_day", "gregorian", (10, 6), (10, 6), _U),
        HolidayRule("eid_al_fitr", "hijri", (10, 1), (10, 3), _U),
        HolidayRule("arafat_day", "hijri", (12, 9), (12, 9), _U),
        HolidayRule("eid_al_adha", "hijri", (12, 10), (12, 12), _U),
        HolidayRule("islamic_new_year", "hijri", (1, 1), (1, 1), _U),
        HolidayRule("prophet_birthday", "hijri", (3, 12), (3, 12), _U),
    ),
    # The QA pack evidence cites year-specific Ministry of Labour announcements (three-day Eids, 18 December); the
    # spans below generalise them and stay UNVERIFIED.
    ("qa.holidays", "0.1.0"): (
        HolidayRule("eid_al_fitr", "hijri", (10, 1), (10, 3), _U),
        HolidayRule("eid_al_adha", "hijri", (12, 10), (12, 12), _U),
        HolidayRule("national_day", "gregorian", (12, 18), (12, 18), _U),
    ),
}


@dataclass(frozen=True)
class Announcement:
    """Dates an authority announced for one occurrence of a holiday, shipped in a pack release. `occurrence_year` is
    the Hijri year for a Hijri rule and the Gregorian year for a Gregorian rule. The publisher is the owner of that
    pack release (`HolidayCalendar.pack_id` and `pack_version`). Several entries may name one occurrence: a later
    `announced_on` corrects the earlier ones for the days after it (see `HolidayCalendar._lower_layers`)."""
    holiday_id: str
    occurrence_year: int
    dates: tuple[date, ...]  # sorted, unique, all after `announced_on` (partner decision 5 A)
    announced_on: date
    source_url: str
    accessed: date  # not before `announced_on`

    def __post_init__(self) -> None:  # also checks direct construction and `dataclasses.replace`
        if not self.dates or self.dates != tuple(sorted(set(self.dates))) or self.dates[0] <= self.announced_on \
                or self.accessed < self.announced_on:  # forward only, not the day itself (5 A); a source read early
            raise CalendarSettingsError("invalid_announcement")
        if len(self.dates) > _ANNOUNCED_DAYS_MAX or any(  # our typo guard (6 A), not law
                (b - a).days - 1 > _ANNOUNCED_GAP_MAX for a, b in zip(self.dates, self.dates[1:])):
            raise CalendarSettingsError("implausible_announcement")


@dataclass(frozen=True)
class HolidayOverride:
    action: str  # "add", "remove" or "move"
    day: date
    moved_to: date | None
    labels: tuple[tuple[str, str], ...]  # (language, text) pairs, add only
    reason: str


@dataclass(frozen=True)
class Holiday:
    day: date
    holiday_id: str  # "company_day" for a company add
    layer: str  # "computed", "announced" or "override"
    source: str  # rule source URL or "UNVERIFIED"; announcement source URL; "company"
    accessed: str | None = None
    reason: str | None = None  # override only
    moved_from: date | None = None  # move only
    labels: tuple[tuple[str, str], ...] = ()  # company text for an add; otherwise use label_key

    @property
    def label_key(self) -> str:
        """i18n key for the holiday name; a company add carries its own `labels` instead."""
        return f"holiday.{self.holiday_id}"


def _iso(value: Any, code: str) -> date:
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        raise CalendarSettingsError(code)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise CalendarSettingsError(code) from None


def _text_pairs(raw: Any, code: str) -> tuple[tuple[str, str], ...]:
    # Blueprint localizedText: ar and en required, each value 1 to 200 characters (the locale pattern is not checked)
    if not isinstance(raw, dict) or not {"ar", "en"} <= set(raw) or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip() and len(v) <= _REASON_MAX for k, v in raw.items()):
        raise CalendarSettingsError(code)
    return tuple(sorted(raw.items()))


def _parse_override(raw: Any) -> HolidayOverride:
    bad = "invalid_holiday_override"
    if not isinstance(raw, dict) or set(raw) - _OVERRIDE_KEYS or not isinstance(raw.get("action"), str) \
            or raw["action"] not in {"add", "remove", "move"}:
        raise CalendarSettingsError(bad)
    action = raw["action"]
    reason = raw.get("reason", "")  # optional, as in the Blueprint; a present null or non-string is still refused
    if not isinstance(reason, str) or len(reason) > _REASON_MAX:
        raise CalendarSettingsError(bad)
    if not reason.strip():  # missing, empty or blank: recorded, never refused (partner decision)
        reason = NO_REASON
    if ("movedTo" in raw) != (action == "move") or ("labels" in raw) != (action == "add"):
        raise CalendarSettingsError(bad)
    day = _iso(raw.get("date"), bad)
    moved_to = _iso(raw["movedTo"], bad) if action == "move" else None
    if moved_to == day:
        raise CalendarSettingsError(bad)
    labels = _text_pairs(raw["labels"], bad) if action == "add" else ()
    return HolidayOverride(action, day, moved_to, labels, reason)


def _https_url_ok(url: str) -> bool:
    """`url` has the `_HTTPS_URL` shape, every dot-separated host label holds an ASCII letter or digit (so `.`, `-`,
    `a..b` and a trailing dot are refused) and an explicit port is 1 to 65535."""
    match = _HTTPS_URL.fullmatch(url)
    if match is None or not all(any(c.isalnum() for c in label) for label in match["host"].split(".")):
        return False
    return match["port"] is None or 1 <= int(match["port"]) <= 65535


def _parse_announcement(raw: Any, rules: dict[str, HolidayRule]) -> Announcement:
    """One pack `holidays.announcedDates` entry, parsed strictly (the pack framework only checks it is an object)."""
    bad = "invalid_announcement"
    if not isinstance(raw, dict) or set(raw) != _ANNOUNCEMENT_KEYS or not isinstance(raw["holidayId"], str) \
            or type(raw["occurrenceYear"]) is not int or not isinstance(raw["dates"], list) or not raw["dates"] \
            or not isinstance(raw["sourceUrl"], str) or len(raw["sourceUrl"]) > _URL_MAX \
            or not _https_url_ok(raw["sourceUrl"]):
        raise CalendarSettingsError(bad)
    dates = tuple(sorted(_iso(d, bad) for d in raw["dates"]))  # a repeat or a day before announcedOn: __post_init__
    announcement = Announcement(raw["holidayId"], raw["occurrenceYear"], dates, _iso(raw["announcedOn"], bad),
                                raw["sourceUrl"], _iso(raw["accessed"], bad))
    if raw["holidayId"] not in rules:
        raise CalendarSettingsError("unknown_holiday")
    return announcement


def _check_occurrence(a: Announcement, rule: HolidayRule) -> None:
    """Every announced day must lie strictly nearer the named occurrence's computed days than the previous or next
    occurrence's, so dates filed under the wrong year, or landing on another occurrence, are refused. No tolerance
    constant: a wrong date within half a cycle of its occurrence still passes (spec section 7)."""
    own = _occurrence(rule, a.occurrence_year)  # calendar_range for a year outside the tables
    if not own:  # before the rule's first year: there is no occurrence to announce
        raise CalendarSettingsError("wrong_occurrence")
    first, last = _hijri_span()
    if a.dates[0] < first or a.dates[-1] > last:  # a day no query can serve
        raise CalendarSettingsError("calendar_range")
    lo, hi = (HIJRI_MIN_YEAR, HIJRI_MAX_YEAR) if rule.calendar == "hijri" else (date.min.year, date.max.year)
    free = replace(rule, from_year=None)  # a neighbour before the rule's first year still bounds the dates
    others = [_occurrence(free, y) for y in (a.occurrence_year - 1, a.occurrence_year + 1)
              if lo <= y <= hi]  # a neighbour off the Hijri tables is none: the range check above bounds that side

    def gap(d: date, days: tuple[date, ...]) -> int:
        return max((days[0] - d).days, (d - days[-1]).days, 0)

    if any(gap(d, s) <= gap(d, own) for d in a.dates for s in others):
        raise CalendarSettingsError("wrong_occurrence")


def _hijri_span() -> tuple[date, date]:
    _, Hijri = _library()
    last = Hijri(HIJRI_MAX_YEAR, 12, 1)
    return (_to_date(Hijri(HIJRI_MIN_YEAR, 1, 1).to_gregorian()),
            _to_date(Hijri(HIJRI_MAX_YEAR, 12, last.month_length()).to_gregorian()))


def _occurrence(rule: HolidayRule, year: int) -> tuple[date, ...]:
    """Gregorian days of `rule` in `year` (Hijri or Gregorian year as the rule says); () before `from_year`."""
    if rule.calendar == "gregorian":
        if rule.from_year is not None and year < rule.from_year:
            return ()
        try:
            first = date(year, *rule.start)
            last = date(year, *rule.end) if rule.end else first + timedelta(days=rule.length - 1)
        except (ValueError, OverflowError):  # OverflowError: a year beyond a C long, from pack data
            raise CalendarSettingsError("calendar_range") from None
    else:
        if not HIJRI_MIN_YEAR <= year <= HIJRI_MAX_YEAR:
            raise CalendarSettingsError("calendar_range")
        _, Hijri = _library()
        sm, sd = rule.start
        if sd > Hijri(year, sm, 1).month_length():  # day 30 this year does not have: the span starts next month
            sm, sd = sm + 1, 1
        first = _to_date(Hijri(year, sm, sd).to_gregorian())
        last = (_to_date(Hijri(year, *rule.end).to_gregorian()) if rule.end
                else first + timedelta(days=rule.length - 1))
    return tuple(first + timedelta(days=i) for i in range((last - first).days + 1))


@dataclass(frozen=True)
class HolidayCalendar:
    country_code: str
    pack_id: str
    pack_version: str
    evidence_status: str
    calendar_id: str
    calendar_version: str
    rules: tuple[HolidayRule, ...]
    overrides: tuple[HolidayOverride, ...]
    announcements: tuple[Announcement, ...] = ()  # from the pack release only; checked by `holiday_calendar_from_pack`

    def holidays_between(self, start: date, end: date) -> tuple[Holiday, ...]:
        """Holidays from `start` to `end` inclusive, sorted by day and id."""
        start, end = _check_date(start), _check_date(end)
        if start > end:
            raise CalendarSettingsError("invalid_range")
        relevant = [o for o in self.overrides if start <= o.day <= end or (o.moved_to and start <= o.moved_to <= end)]
        touched = [d for o in relevant for d in (o.day, o.moved_to) if d is not None]
        base = self._lower_layers(min([start, *touched]), max([end, *touched]))
        for o in relevant:
            on_day = [h for h in base if h.day == o.day]
            if o.action == "add":
                if on_day:
                    raise CalendarSettingsError("holiday_override_conflict")
                base.append(Holiday(o.day, "company_day", "override", "company", reason=o.reason, labels=o.labels))
                continue
            if not on_day:  # stale or wrong (for example an announcement moved it): an admin must fix it
                raise CalendarSettingsError("holiday_override_target_missing")
            if len(on_day) > 1:  # two holidays share the day; a date-only override cannot say which one it means
                raise CalendarSettingsError("ambiguous_holiday_override")
            if o.action == "move" and any(h.day == o.moved_to for h in base):
                raise CalendarSettingsError("holiday_override_conflict")
            base = [h for h in base if h.day != o.day]
            if o.action == "move":
                base += [Holiday(o.moved_to, h.holiday_id, "override", "company", reason=o.reason, moved_from=o.day)
                         for h in on_day]
        return tuple(sorted((h for h in base if start <= h.day <= end), key=lambda h: (h.day, h.holiday_id)))

    def _lower_layers(self, start: date, end: date) -> list[Holiday]:
        lo, hi = _hijri_span()
        if start < lo or end > hi:
            raise CalendarSettingsError("calendar_range")
        Gregorian, _ = _library()
        hijri_years = range(max(HIJRI_MIN_YEAR, Gregorian(start.year, start.month, start.day).to_hijri().year - 1),
                            Gregorian(end.year, end.month, end.day).to_hijri().year + 1)
        keys = {(r.holiday_id, y) for r in self.rules
                for y in (hijri_years if r.calendar == "hijri" else range(start.year - 1, end.year + 1))}
        by_id = {r.holiday_id: r for r in self.rules}
        by_key: dict[tuple[str, int], list[Announcement]] = {}
        for a in sorted(self.announcements, key=lambda a: a.announced_on):  # each occurrence in announcedOn order
            by_key.setdefault((a.holiday_id, a.occurrence_year), []).append(a)
        out: list[Holiday] = []
        for hid, year in keys | set(by_key):  # every announcement: its days can fall in range from a year not in keys
            rule = by_id[hid]
            occ = {d: Holiday(d, hid, "computed", *_source(rule, d)) for d in _occurrence(rule, year)}
            for a in by_key.get((hid, year), ()):  # forward only (Q-607, 5 A): its day and earlier stay
                occ = {d: h for d, h in occ.items() if d <= a.announced_on}
                occ.update((d, Holiday(d, hid, "announced", a.source_url, a.accessed.isoformat())) for d in a.dates)
            out += occ.values()
        if len({(h.day, h.holiday_id) for h in out}) != len(out):  # defensive: the load-time checks rule this out
            raise CalendarSettingsError("conflicting_announcement")
        return out


def _source(rule: HolidayRule, day: date) -> tuple[str, str | None]:
    """The rule's source and access date, or UNVERIFIED for a day before the years its source covers."""
    if rule.sourced_from is not None and day.year < rule.sourced_from:
        return "UNVERIFIED", None
    return rule.source, rule.accessed


def holiday_calendar_from_pack(resolved_pack: dict[str, Any]) -> HolidayCalendar:
    """Holiday calendar from the output of `resolve_country_pack` (pack defaults plus `company.locale`)."""
    if any(p == _ANNOUNCED_PATH or p.startswith(f"{_ANNOUNCED_PATH}.") or _ANNOUNCED_PATH.startswith(f"{p}.")
           for p in resolved_pack["appliedOverrides"]):  # only the pack owner publishes, even if a pack allowed this
        raise CalendarSettingsError("untrusted_publisher")
    hol = resolved_pack["locale"]["holidays"]
    ref = hol["calendarRef"]
    rules = _RULES.get((ref.get("id"), ref.get("version")))
    if rules is None:
        raise CalendarSettingsError("unknown_holiday_calendar")
    pack_raw, overrides_raw = hol.get("announcedDates", []), hol.get("overrides", [])
    if not isinstance(pack_raw, list):
        raise CalendarSettingsError("invalid_announcement")
    by_id = {r.holiday_id: r for r in rules}
    announcements = tuple(sorted((_parse_announcement(a, by_id) for a in pack_raw),
                                 key=lambda a: (a.holiday_id, a.occurrence_year, a.announced_on)))  # list order: moot
    if len({(a.holiday_id, a.occurrence_year, a.announced_on) for a in announcements}) != len(announcements):
        raise CalendarSettingsError("conflicting_announcement")  # same occurrence and day: no order says which wins
    for a in announcements:
        _check_occurrence(a, by_id[a.holiday_id])
    if not isinstance(overrides_raw, list):
        raise CalendarSettingsError("invalid_holiday_override")
    overrides = tuple(_parse_override(o) for o in overrides_raw)
    touched = [d for o in overrides for d in (o.day, o.moved_to) if d is not None]
    if len(touched) != len(set(touched)):  # one override per day, so the result never depends on their order
        raise CalendarSettingsError("holiday_override_conflict")
    return HolidayCalendar(
        country_code=resolved_pack["countryCode"], pack_id=resolved_pack["packId"],
        pack_version=resolved_pack["version"], evidence_status=resolved_pack["evidenceStatus"],
        calendar_id=ref["id"], calendar_version=ref["version"], rules=rules,
        overrides=overrides, announcements=announcements)


def resolve_holiday_calendar(
    country_code: str,
    packs_dir: Path,
    company_locale: dict[str, Any] | None = None,
    *,
    version: str | None = None,
    pack_id: str | None = None,
    allow_test_packs: bool = False,
    allow_unpinned: bool = False,
    environment: str = "production",
) -> HolidayCalendar:
    """Pack defaults plus `company.locale` overrides (validated by the framework), then this module's checks."""
    pack = resolve_country_pack(
        country_code, packs_dir, company_locale, version=version, pack_id=pack_id,
        allow_test_packs=allow_test_packs, allow_unpinned=allow_unpinned, environment=environment,
    )
    return holiday_calendar_from_pack(pack)
