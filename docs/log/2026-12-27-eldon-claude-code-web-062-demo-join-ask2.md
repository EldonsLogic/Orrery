# Session log: web-062-demo-join-ask2

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The last commit of #1036 (round 12, c1f08ca6c) is in the demo branch, on top of dcb7a4f39, and the demo's end day in the runbook is 1 June 2027.

- Taken by `git cherry-pick -x`, not by a merge, for the reason in 2026-12-27-eldon-claude-code-web-062-demo-join-ask.md. GitHub does not show c1f08ca6c as part of this branch.
- One conflict, `services/studio/tests/test_practice_ask.py`, the list of ways to ask who owes us: the words of c1f08ca6c, and the six wordings with «يدين لنا» of this branch below them. `sides.py`, `manners.py` and the three files `test_practice_ask_documents.py`, `_forms.py` and `_manners.py` are the same as at c1f08ca6c, byte for byte.
- An AI's pick of a figure of one side is a button now. So the web example "chosen" is a pick of `vat_month`, and four tests of `test_online_answers.py` let the AI pick `waiting`. The fourth of them, about an approval while the AI reads, compares the number of items that wait: one less than before.
- The demo stays open until the end of May 2027 (#950, 2026-12-27). `services/studio/host/RUNBOOK.md`: the end day is `2027-06-01` in four commands and lines, 1 June in the sentence that explains it, and the AI key ends on 7 June. No page, setting or test names the day.

## Files touched
What c1f08ca6c brings, `test_online_answers.py`, `Ask.fixture.json`, `RUNBOOK.md` and this log.

## Decisions
- None.

## Checks
- `services/studio`, in four parts, each test once: 7,161 pass (3,052 + 1,015 + 687 + 2,407). The tests of the host package that need no Docker are among them; Docker was off the path.
- Web: 3,853 unit tests, 280 of the scripts, 13 of the theme; types, lint, both builds, the bundle check and the build of the online demo.
- The 15 demo questions and the four new button texts give their figure, with nothing approved and with everything approved. All 40 button texts give their own question, and so do the two buttons with a customer's name, for all nine customers. "who orders from us and has not paid" and «الفواتير غير المسددة من الشركة» give buttons.
- Four tests of `test_product_samples.py` failed on this Mac in other sessions. They pass here. They fail when the package `rfc3339-validator` of `services/blueprint/requirements.txt` is not installed: the message connector then refuses everything (`schema_unchecked`).

## Limits
- Not checked: the image and the ten judges (they need Docker), a browser, a real AI, the Arabic by a native speaker.

## Tokens or cost
Unknown.

## Next step
WEB-062: a read of e89a0aa1 to the new head by another model, then the co-founder's side installs it.
