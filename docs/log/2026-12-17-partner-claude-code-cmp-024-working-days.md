# Session log: cmp-024-working-days

Date: 2026-12-17
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder sub-agent, coordinator dispatch w86)
Plan IDs: CMP-024

## Summary
CMP-024 slice 4: deterministic working-day functions that combine the company week (CMP-023) with the three-layer holiday calendar, and refuse when the calendar cannot vouch for a day.

## Files touched
- `components/compliance/company_calendar/working_days.py` (new): `WorkingDayCalendar(settings, holidays)` with `is_working_day`, `next_working_day`, `previous_working_day`, `add_working_days` and `count_working_days`.
  - A working day is a weekday in `work_days` that is not a holiday from `holidays_between`. All three layers count: computed, announced (moon sighting) and company override.
  - Refusals at construction:
    - `calendar_mismatch`: settings and calendar come from different country, pack or pack version.
    - `unclassified_weekday`: a weekday is in neither `work_days` nor `weekend_days`, or in both, or `work_days` is empty (Q-608 is open, so we do not guess).
    - `incomplete_holiday_rules`: `sa.holidays` at any version, because the Article 24 (II) compensation day is not computed.
    - `unverified_holiday_rules`: any rule whose source is UNVERIFIED.
  - Refusals per query:
    - `unverified_holiday_rules`: a span that starts before a rule's `sourced_from` year.
    - `calendar_range`: a span outside 1945-12-05 to 2077-11-16.
    - `no_working_day`: no working day within 366 days.
    - `invalid_count`: `n` is 0, a bool or not an int.
    - `invalid_range` and `invalid_date`.
  - Holidays are fetched in chunks of up to 31 days. Each chunk is clamped to the covered span, which runs from the later of 1945-12-05 and 1 January of the latest `sourced_from` year up to 2077-11-16. So an answer just inside either end is found, and only a step that has to leave the span refuses. The module reads no clock.
- `components/compliance/company_calendar/__init__.py`: exports `WorkingDayCalendar`.
- `components/compliance/company_calendar/tests/test_working_days.py` (new), 13 tests:
  - weekends per country: UAE Sat-Sun, Saudi Fri-Sat on sourced rules only, Egypt week only;
  - holidays subtracted;
  - a holiday on a weekend is not moved (UAE source);
  - the year boundary (UAE New Year 2027 on a Friday, 2028 on a Saturday);
  - long steps across chunks;
  - a company override that moves or removes a holiday;
  - a synthetic announced moon-sighting date;
  - every refusal.
- This log.

## Decisions
- Refusal on UNVERIFIED is gated on the calendar's rules, not on the returned holidays, so an Egypt or Qatar range that happens to hold no holiday still refuses, and a company `move` of an UNVERIFIED holiday (source "company") cannot bypass it. Effect today: Saudi Arabia, Egypt and Qatar working days always refuse, and the UAE works from 2025-01-01. This is a deliberate fail-closed choice; the decision card in the result asks the partner to confirm.
- No environment or allow flag. Eldon's line-by-line item 1 (production refusal of UNVERIFIED rules when the calendar loads) is not included: it changes slice 1 to 3 behaviour and tests in a Tier 3 module. The refusal sits in the working-day functions only.
- The pack `evidenceStatus` (all four packs `unverified`) is not gated: weekend days are company settings, and that gate would refuse everything. Open point below.
- `add_working_days(day, 0)` is refused (`invalid_count`) rather than returning `day` or rolling it; negative `n` steps backwards. `count_working_days` includes both ends.

## Open points (for the coordinator; outside owned paths)
- `docs/specs/company-calendar-settings.md` section 7 still says working-day functions are not in this slice. It needs a paragraph on `working_days.py` and its refusal list, and the refusal codes need i18n mappings before a UI shows them.
- From the spec's existing open point: these functions re-derive holidays from the pack version they are given. Payroll must store a closed period's working days or the pack version it used, not call these again after an upgrade.
- Saudi compensation day (Article 24 (II)) must be computed, or the founders must decide to ignore it, before Saudi working days can be served. The same applies to verifying Founding Day and National Day.
- The UAE computed Hijri dates are a forecast until an announcement or a company override corrects them (spec section 7). Working days follow whatever the calendar returns.

## Tests and checks
- `python3 -m unittest components.compliance.company_calendar.tests.test_working_days`: 13 OK.
- `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .`: 171 OK (158 before, plus 13). Python 3, `hijridate==2.6.0` and `jsonschema`, in a throwaway environment outside the repo.
- One-line mutations on a scratch copy: 18 of 19 caught. Caught:
  - holiday subtraction off; `sourced_from` check off; incomplete-calendar check off; UNVERIFIED check off; mismatch check inverted;
  - neither-list check off; both-lists check off; zero-count check off; off-by-one index; backward order not reversed; count range off by one; 366-day search cap off;
  - forward clamp off; backward clamp off; each end comparison off by one; the end-of-span refusal code; the `sourced_from` floor off.
  - The survivor: the explicit `start > end` check. `holidays_between` raises the same `invalid_range` first, so the check is redundant and was kept for clarity.
- `python3 scripts/check_repo_hygiene.py` OK. `git diff --check` clean.

## Model and advisor
Claude Opus 5.5. Advisor calls: two.
- Before the approach: it set the rule-level UNVERIFIED gate, the week check and the no-flag choice.
- Before done: it found three things, now fixed. A test locked in a refusal at 2077-11-15 although the answer lies inside the range, so chunks are now clamped and the tests corrected. A weekday in both lists was not refused. The Saudi incomplete check was keyed to version 0.1.0 only.

## Tokens or cost
Unknown.

## Next step
The coordinator commits, opens the PR, updates spec section 7 (outside this builder's paths), and asks for the RULES 42 review and Eldon's Tier 3 line-by-line record. CMP-024 stays `doing`. Remaining: the Saudi compensation day, Ramadan hours following announcements, and Eldon's item 1.
