# Session log: web-029-home-lows

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-029

## Summary
PR #367 (owner home): merged current main and fixed the partner's four Low review findings. The red pr-log-gate came from a stale base SHA (36995e40) in the event payload after the retarget to main; the trail check passes locally against the current merge-base, and a new push refreshes the base.

## Files touched
- web/app/src/components/home/HomeScreen.tsx: earlier activity days get a real date heading (only the day before is "Yesterday"); Sparkline returns nothing for fewer than 2 points; the hard-coded `latn` digit system is replaced by the company's number system, applied to every figure and to plural counts through a pre-formatted `{n}` (ICU `#` ignores the numbering system).
- web/app/src/home/types.ts, web/app/src/home/fixture.ts: optional `numberSystem` (`western` or `eastern_arabic`, as in the Blueprint `company.locale`) on the home view-model; the fixture is western.
- web/app/src/components/home/Home.module.css: `.tiles` joins the token focus-ring rule.
- web/app/messages/en.json, web/app/messages/ar.json: `home.today.count`, `home.kpis.oldest`, `home.activity.kind.drafted` use `{n}` instead of `#`.
- web/app/src/components/home/home.test.tsx: tests for each finding.

## Decisions
- None. The home port does not yet read the company setting from a live source; it carries the field on the view-model so the metrics layer can fill it.

## Tokens or cost
Unknown.

## Next step
Partner delta re-review and formal re-approval of #367 (WEB-029).
