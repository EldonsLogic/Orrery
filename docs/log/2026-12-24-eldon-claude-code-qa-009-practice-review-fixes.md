# Session log: qa-009-practice-review-fixes

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: QA-009, WEB-062

## Summary
Closes the review of the practice company (package C, reviewer claude-sonnet-5-6): a "no" in the interview no longer ends in a refusal, the VAT comparison compares two separate calculations, and "Passed" is not said while something waits. Main (29ac5b466) is merged.

## Files touched
- services/studio/practice/build.py: `unmapped` keeps only the fields the plan has; `check_plan` runs the plan validator with the component library, for `practise` and `release`; `services/operate` is no longer put on the import path; page texts
- services/studio/practice/month.py: the stand-in works out VAT inside a price by itself (`StandIn._inside`); label for a pass with an order still waiting; names with control or direction characters are refused; Arabic separator; page texts
- services/studio/practice/__init__.py: any fault on the way is a `PracticeError`
- services/discovery/interview/apply_answers.py: "no" to price lists is held while quotes stay; the order of the answers makes no difference
- services/studio/apphost.py, apphost_labels.json: the chat gives the reason in one sentence, English and Arabic
- services/blueprint/simulator/compare.py, simulated_port.py, tests/simulator/, docs/architecture/simulator.md: comments and citations on rounding
- services/studio/README.md, services/discovery/README.md: practice company, held answer
- services/studio/tests/test_practice.py, test_apphost.py, services/discovery/tests/interview/test_apply_answers.py: tests, written first; 68 studio and 11 interview tests failed on the old code

## Decisions
- No ADR. "No" to price lists with quotes on is held for a person, because the quote part requires the price list part. Quotes are not dropped.
- The review's fix for the first finding compared a field name with "entity.field", which would have emptied the whole `unmapped` list. The pair of entity and field is compared instead.
- Correction to the earlier log of this branch: "once per document" is the engine's default as ADR-0125 and the ERP-014 property tests state it. ADR-0033 decides half away from zero.
- Page texts say "practice system" and "entered in the books" (the coordinator's words). Keys and codes are unchanged.

## Tokens or cost
Unknown.

## Re-check (reviewer claude-sonnet-5-6 at 4a4bc8d10: passed)
QA-009, small points closed by claude-sonnet-5-6: the trace of a fault in a practice run is logged on the server, the refusal is unchanged; VAT inside a price rounds a half away from zero on a negative total too (no month can reach one). Tests first, both failed on the old code.
Line-by-line points (claude-sonnet-5-6): the server log of a practice fault holds only the error type and the place (test failed first); the README, the package docstring and two test remarks now match the code.
Second read by Claude Opus 5.6, points closed by claude-sonnet-5-6 (QA-009, tests first): VAT on top is worked out without the stand-in's rounding function; a month with another VAT rate than the plan's is refused; the refusal of an unexpected fault no longer carries the first error; a payment is released only with its invoice (demo-D review, M1). The sample months give the same figures.
Partner review of e0f23f0c (claude-opus-5-5), closed by claude-sonnet-5-6 (QA-009, tests first): `practise` and `release` require the digest of the approved plan; a plan that makes a draft itself wait is refused; tests for the left-out field count and for an order exactly on an at-or-above limit. `meta.buildState` is not checked: nothing in the product writes the approval into the plan. The `web-062` demo branches that call these must pass the digest.

## Open
- Two answers are refused by the template before there is a plan, and the chat asks again: languages without Arabic, and "registered for VAT" in Qatar.
- `apphost.py` on main also puts `services/operate` on the import path, so its tests and the rehearsal cannot share one process in that order. CI runs them apart.
- The Arabic texts need a native reader.

## Next step
QA-009: open the pull request (Tier 3, line-by-line review), then the practice pages (WEB-062) read this output.
