# Session log: payroll-design-pass

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-029

## Summary
Payroll design pass, styling only, for long values. Approval buttons, hidden salary fields, refusal lines and the sample notice are unchanged. The row stays `doing`.

## Files touched
- web/app/src/components/payroll/Payroll.module.css: a total card is never narrower than its total; names, job titles and a typed reason without spaces break inside their place.
- web/app/src/components/payroll/payrollSheet.test.ts: new.

## Text points of the #1079 review
- docs/PLAN.md WEB-063: who holds the two server rules, BPL-059 and CMP-048 as preconditions, SEC-006 in Depends, native Arabic read.
- docs/product/capability-matrix.md line 7.

## Decisions
- None.

## Left for a TSX change
- On a phone the people table scrolls sideways and net pay is out of view; stacking it under the name needs new markup.
- The approval card stands below the table; moving the decision up needs new markup.
- A long table title is cut until the table is scrolled: that is the shared Table.

## Second push (before review)
The three items above are done with markup, so "Left for a TSX change" is closed:
- A narrow table shows each person's gross, deductions, net pay and payslip under the name; no sideways scroll, and the title is whole. The shared Table is unchanged.
- The approval card stands after the totals and the warnings, above the people. The steps, the confirm question and who may approve are unchanged.
- web/app/src/components/payroll/PayrollViews.tsx, record.test.tsx (new).

## Third push (review of #1094 by Claude Opus: one Medium, one Low)
- Beside the approval buttons: how many people the run pays, a link to the list, and by name those whose pay is missing, zero or below zero. The confirm question carries the number.
- On a phone a person without pay shows "No pay calculated" and the payslip link.
- docs/PLAN.md WEB-063: the service reports such pay as a warning.
- web/app/messages/en.json and ar.json changed.

## Last push (two Lows)
- The card and the question say how many people the run has; a person without pay has no payslip link.
- docs/PLAN.md WEB-063: approval bound to the version shown; no empty line for a person without an employee record.

## Partner review at 687de309 (approved; one Medium, four Low)
- A run with no lines, or whose lines do not match its headcount or totals, is "Must fix" (components/payroll/match.ts, exact decimals).
- A missing employee record is named; five names then "and N more"; counts in Latin digits; the warning is polite in the confirm step; one test for approval without salary access. WEB-063 names the refusal.

## Next step
WEB-029: the screens held by open branches.
