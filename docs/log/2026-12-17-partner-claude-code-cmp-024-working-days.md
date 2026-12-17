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

## Fix round 1
Round-1 review by Claude Fable 5.2 (same vendor, different model; also the RULES 42 review) at head f6a7f65e: one High, five Lows. All fixed in this PR (RULES 53) by Claude Opus 5.5, the author model.

Partner decisions (2026-12-17, "1. A 2. A"):
1. A holiday rule that is still UNVERIFIED keeps the strict refusal (as Egypt and Qatar today).
2. An answer resting on unannounced holiday dates is marked provisional, not refused.

| Finding | Fix | Test or evidence |
|---|---|---|
| H1 (a): firm UAE answers rested on unannounced dates (2025-12-01, 09-05, 06-27 working; 12-03, 09-04, 06-26 holidays; `next_working_day(2025-11-28)` a plain 12-01) | Every function returns `WorkingDayAnswer(value, unannounced)`; `provisional` is true when a day the answer rests on lies within `ANNOUNCEMENT_MARGIN_DAYS` (7, our own margin) of a computed day of an occurrence with no announcement entry. All rules, Gregorian too; ordinary days near a forecast holiday too. Truth testing or comparing an answer with a plain value raises `TypeError`. A company override does not clear it. | `Provisional` tests: the six review days, `next_working_day(2025-11-28)` provisional with `national_day` 2025, Gregorian New Year 2026, margin edges (7 in, 8 out), plain answers far from holidays, step marked only on walked days, a synthetic announcement settles the occurrence (12-03 plain), override keeps the marker, no truthiness |
| H1 (b): spec and docstring claimed "never guess" | Docstring lines 6-7 rewritten; spec section 7 states the provisional rule, that Gregorian dates move too, and the decisions | Spec section 7 "Working days (slice 4)" |
| L1: Q-608 called open | Docstring and spec open question 3 cite the 2026-11-24 resolution. The Decisions section above still says "Q-608 is open": that line is wrong; this entry corrects it. | Docstring, spec |
| L2: spec said a day in neither list is simply not a work day | Spec section 1 `work_days` row says the working-day functions refuse such a week until the Q-608 setting exists | Spec |
| L3: a stale override on a later, unneeded day refused a step | When a 31-day fetch refuses for an override code, that fetch is walked day by day up to the answer | `StaleOverride`: override on 2026-12-15 gives `next_working_day(2026-12-07)` 12-08, previous from 12-20 gives 12-18, add 5 gives 12-14; a needed 12-15 still refuses |
| L4: "within 366 days" | Docstring and spec say "about a year": only fully empty 31-day fetches count, so the search stops after roughly 372 to 402 consecutive non-working days. The "within 366 days" line in Files touched above is corrected here. | Docs only |
| L5: no company check | Class docstring and spec state the caller's duty (one resolved pack, one company's `company.locale`); neither object carries a company id | Docs only |

Tests:
- `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .`: 180 OK (171 before, 9 new; the 13 old working-day tests now read `.value` with every value unchanged). Python 3.12, `hijridate==2.6.0`, `jsonschema`, throwaway environment outside the repo.
- Old head: the new test file run against a clean `git archive f6a7f65e` export (with a shim for the missing constant): all 9 new tests fail (one fail, eight errors, since the old functions return plain values). On the old head `next_working_day(2025-11-28)` returns a plain 2025-12-01, and the L3 case raises `holiday_override_target_missing`.
- Mutations on a scratch copy, 11 of 11 caught: basis always empty; margin 0; Hijri rules only; announced occurrences still provisional; marker over the whole fetch, forward and backward; no day-by-day retry; retry not stopping at the answer; truthy answer; equality with a plain value; margin 8.
- `python3 scripts/check_repo_hygiene.py` OK.

Left:
- H1 (b) data part: loading the official 2025 and 2026 UAE announcements into the UAE pack is not in this PR (pack data, outside these paths). Until then every UAE answer near a 2025 or 2026 holiday is provisional. The review's dates rest on search-result titles and press reports; the pack owner must check each source first.
- `ANNOUNCEMENT_MARGIN_DAYS` = 7 is our own margin; a founder may set another value.
- Holidays with no rule (one-off extra days) cannot mark an answer.

Advisor calls in this round: two.
