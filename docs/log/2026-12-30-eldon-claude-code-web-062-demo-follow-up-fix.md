# Session log: web-062-demo-follow-up-fix

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The one fix round on #1174 after two reads of a0e449dc0: the read of Eldon's side (one Medium, five Lows) and the partner's (six Lows).

- **A VAT number that does not fit the country (Medium; the partner's L1).** The owner gave it before the country, it was dropped without a word, and the plan said "not registered". Now the company stays registered, the chat says that the number does not fit and how many digits it can store there, and asks for it again, also after "usual settings". "Saved" leaves the number out, or says that it is still to be checked. Same in English and Arabic, with the AI, with the AI down and without one. Qatar as before.
- **Names before a number (L1, L2; the partner's L3 and nit).** Any case, a colon and dots are read. Behind a name the number must have the length of that country and the usual parts: "TRN 2026 12345", "CR 0501234567" (a phone number) and "C.R. 12345678" are not taken.
- **The flag for a person (the partner's L2)** for a VAT number beside "not registered" is raised again, whichever comes first.
- **Report tool (L3):** its description names `filters.branch` only where the tool takes it; elsewhere it tells the model to say that no report here can be limited to one branch.
- **Report filters in the validator (L4):** tests hold the check again.
- **Tool loans:** the Arabic line says who borrowed each tool; it had said which tool each person borrowed. The English was right.

## Correction to the log of the first round
`2026-12-30-eldon-claude-code-web-062-demo-follow-up.md` says that the filters of marketing segments were kept "because they are applied". They stay because the contract requires at least one for each segment. `BP-MOD-006` checks them, the plan comparison and the marketing screen read them; no code in this repository selects members by them.

## Files touched
- `services/discovery/interview/agent.py`, `free_text.py`, `session.py` (one new field, `misfit`)
- `services/studio/apphost.py`, `talk.py`, `apphost_labels.json` (five new sentences, en and ar), `README.md`
- `services/operate/toolapi/gen_platform.py`; `web/app/src/factory/fixture.ts`
- Tests: `services/studio/tests/test_apphost_vat_misfit.py` (new), `test_online_countries.py`, `services/operate/tests/reports/test_report_filter.py`, `services/blueprint/tests/test_rules.py`, `web/app/src/sampleWords.test.tsx`

## Decisions
- None. No contract changed.

## Checks
- `services/studio/tests`: 7,360 passed (4,126 of them in the practice files; 18 needed `gunicorn` and `anthropic` and ran after those were installed).
- `services/discovery`, folder by folder: 3,851 passed, 5 expected failures.
- `services/blueprint/tests`: 7,863 passed. `contracts/tests`: 1,488 passed.
- `services/operate/tests`, the folders `toolapi`, `reports` and `runtime`, each on its own: 3,888 passed, 1 skipped. Run together, three `toolapi` files fail to import (two `conftest.py` of one name).
- Web: the two test files of the changed fixture, 50 passed; lint of the two changed files and typecheck green. The full web suite was not run again.
- Red without the fix: with the old code, the new tests of each point are red; then each of 14 new lines was taken out once, and every time at least one test turned red.
- `check_docs` (one old warning), `check_repo_hygiene`, `check_plan_independence`: OK.

## Self-check for RULES 42 (by the author; it does not replace the review)
- What is stored: 10,800 combinations of name, number, country, question and AI state, against the interview and chat code of `main`. New are only a number of the right length behind its own name; 148 pairs of a text and a country that were stored before no longer are (a number kept with letters in it: 128 at Qatar's VAT question, which the chat does not ask). The first version of this fix took "C.R. 12345678"; this comparison found it.
- An Emirates ID behind seven spellings of a name, in three ways of writing, at both questions in four countries: not stored and not in what the AI gets.
- The new field holds one of three fixed words, never a number, and a stored session with another value is refused. The new sentences name the country from the catalogue and a count of digits, never the number.
- Lengths come from `instantiate.py`; the model decides none of this. No tenancy, permission or approval rule changed.

## Limits
- When the stream's own check refuses a reply (`not_shown`), the sentence about the number is not repeated; its question still comes and the plan still lists the number as missing.
- "The commercial registration number has ten digits in all four countries" is older and stays unverified (the partner's L4).
- The AI is a stub in every test. If a real one leaves out a request that is phrased as a question, the chat says how it goes on (the partner's L5).
- Not run: Docker, a real AI, a browser, a demo build. The new Arabic was not read by a native speaker.

## Tokens or cost
Unknown.

## Next step
WEB-062 stays open. #1174 needs a re-read of a0e449dc0 to the new head by a model other than Claude Opus 5.6, with the security review.
