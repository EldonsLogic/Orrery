# Session log: web-062-demo-join

Date: 2026-12-26
Author: eldon
Tool and model: claude / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The demo branch (#950, from 3e46890a) takes in four parts, one merge commit each: #1036 at a74a0c6c, #1091 at d537d37b, #1093 at 3e0b933c, #1083 at f5b20805.

## Conflicts
- #1036: none.
- #1091, `services/studio/decide.py`, the imports: `content_digest` and `deciding` of the demo branch, `coverage` and `planned_quote` of #1091. The file is then the same as in #1093.
- #1093, the import lines of `web/app/src/demo/demo.test.tsx` and the end of the ten judges' log: both sides kept.
- #1083, `Ask.fixture.json` and `ReminderCard.fixture.json`: written again from the joined service with `fixture_text()` of their tests. `practiceParts.fixture.json` is written again with `pages_fixture_text()`. Against the demo branch before this merge only `planDigest` differs in the three files. `answers.fixture.json` came out the same.

## The rules after the join
- `online.py` (passcode, session, limits at the door), `pace.py`, `online_store.py`, `decide.py`, `owner_approval/flow.py` and `interview/catalog.py` (Emirates ID) are the files of #1093, unchanged. `online_practice.py` differs from #1093 in one comment.
- The question to the practice company (`practice/ask.py`) holds the rules of #1036 and the states of the demo branch.

## Tests
- `services/studio/tests` 6,280; `services/discovery` 3,160 (5 expected failures) and 494; `services/blueprint/tests` 4,769; `evals/tests` 620 (22 expected failures), sets and release gate passed; all other tests passed.
- Web: 280 script tests and 3,811 unit tests passed; lint, types, the build of both apps and the build of the online demo (136 pages) passed. An earlier full run beside a build and the evals had 69 failures in three files: five tests ran into the limit of 5 seconds, one of them in `practiceParts.test.tsx`, where 64 more then found an empty page. The three files alone (251) and the second full run passed.
- Not run: the image and the ten judges against it (the job `online-demo-image` does both), a browser.

## Decisions
- None.

## Next step
WEB-062: push when the coordinator says so, then #1087. Its commit 836c55d8 meets this branch in one place, `docs/decisions/INDEX.md`: the rows of ADR-0174 and ADR-0175 here, the row of ADR-0176 there; all three stay.

## Last step of the join
Four more merges, one commit each: #1093 at c2f02538, #1083 at 42e1cdf6, #1087 at e4abae19, main at a93444b3 (with the payroll pages of #1094).
- Conflicts, both times the same two tables: `docs/decisions/INDEX.md` (the rows of ADR-0165, 0174, 0175 and 0176) and `docs/open-questions.md` (the rows of Q-977 to Q-979 and Q-985 to Q-988). Every row of both sides stays, in number order. No code conflicted, no lockfile changed.
- Fixtures: written again from the joined service with the tests' own functions; all four came out byte for byte the same.
- Compared file by file with the head of each part. A file that is not the same differs because another part or main changed it too, and the lines a part added are here, or a later version of them from #1093, the demo branch or main. The files of the door, the pace, the store, the decision, the owner approval and the Emirates ID are the same as in #1093; everything under `services/studio/host/` is the same as in #1087.
- Tests: `services/studio/tests` 6,404 (the host, the container and the proxy check among them); `services/discovery` 3,213 (5 expected failures) and 494; `services/blueprint/tests` 4,769; `evals/tests` 620 (22 expected failures), sets and release gate passed; `scripts/tests` 1,071; `infra/invisibility` passed. Web: 280 script tests, 3,853 unit tests in one run, theme, public and storefront tests, lint, tokens, types, the build of both apps with the bundle check, and the build of the online demo (136 pages) passed. Docs, hygiene, plan independence, lanes and task trail passed.
- `infra/dev/docker/tests`: 242 run, none failed, 12 skipped, 49 errors. Each error is the missing `docker` program, which is off on this Mac; CI runs them. The three new tests of the demo's image pins passed.
- Not run: the image and the ten judges against it (job `online-demo-image`), nginx and the host files on a real server, a browser.
- Next: the runs of GitHub on this head, then the review of the head by the other side before a commit is named for the server (ADR-0176).

## The last heads
Four more merges, one commit each: #1036 at d1ac86bb, #1093 at adcbc0d6, #1087 at 4a92e170, main at e6cd9d90. This is the head that is pushed.
- One conflict, twice: `docs/open-questions.md`. Q-985 and Q-986 are as in #1083, Q-987 and Q-988 as in #1087, Q-989 as in #1093; each number stands once.
- `services/studio/README.md`, the row of 429 `busy`: #1093 wrote that the page asks again until the company is there, and the page of #1083 stops after 180 seconds. The row now says what the joined page does.
- Fixtures: written again, all four byte for byte the same.
- Compared by script. Lines that stand in no part, not in main and not in the demo branch: this log, the sentence above, and in three fixtures the lines with the plan's digest. Lines of a part that are not here were replaced by a later version in #1093, the demo branch or main. No file of a part is missing.
- Tests: `services/studio/tests` 6,553; `services/discovery` 3,224 (5 expected failures) and 494; web unit 3,853, types and the build of the online demo passed. The other suites were not run again; they are above, and GitHub runs them on the pushed head.
- What a visitor can load (893 files of the built demo, no source maps, plus the four fixtures of real answers) holds "frappe" and "erpnext" 0 times.
- `pnpm lint` was not run on the version of typescript-eslint that main brings (8.77.0): it is not on this Mac.

## Third join, on 746ebae5
Four merges, one commit each: #1036 at cfa5f99c, #1093 at 42eb8c70, #1087 at 325054ec, #1036 at a458f59b. #1083 (42e1cdf6), #1091 (d537d37b) and main (e6cd9d90) had not moved.
- One conflict, `docs/open-questions.md`: Q-987 is the row of #1087, all other rows are as before.
- Compared by script: apart from this log no line comes from outside the parts, main and 746ebae5, and no file of a part is missing. Fixtures written again: all four byte for byte the same.
- Asked one by one, of this code and of 746ebae5: the names one letter from a list word, who owes whom, the note of a decision with an Emirates ID, a phone number and a long number, the first message beside an Emirates ID, and the waiting line when a wait fails. All fixes are in force. The table of who owes whom (1,146 sentences): 0 figures of the wrong direction, 258 before.
- `test_host.py` and `test_notify.py` leave no thread behind.
- What a judge sees differently: such names, and questions in a direction that no figure answers, get the three buttons and no company figure; "VAT on purchases" and "VAT on sales" have their own figures; "when is INV-0003 due" gives the day; beside an Emirates ID the chat says that it did not read the rest. In the right direction «الموردان» (the two suppliers) no longer gets its figure, in 16 sentences of the table, and «كم عميل عليهم لنا» neither: the three buttons.
- Tests: `services/studio/tests` 6,981 (6 min 12 s, four workers); `services/discovery` 3,736 (5 expected failures); the rehearsal of `evals` and `build_state` of `services/blueprint` 280; web unit 3,853, types and the build of the online demo passed, although `web/` is the same as at 746ebae5. "frappe" and "erpnext": 0 times in the 893 files of the build.
- Not run: the image and the ten judges, a browser. The day as the figure of an invoice was read in the page's code, not seen on screen.

## The last piece: #1036 at 0192fe09
One more merge, no conflict; no other head had moved. This is the head that is pushed. Where it differs from the section above, this one counts.
- By script, as before: no line from outside the sources but this log, no file missing. Fixtures written again: all four byte for byte the same.
- 54 questions through the online app (English and Arabic, a signed-in judge, everything approved, an AI that always names the other side): none gets a figure of the wrong side, 13 did on 746ebae5. "Unpaid purchase invoices" now gives what we owe.
- The table of who owes whom (1,146 sentences): 0 of the wrong direction; 437 right figures, 417 on 746ebae5. «الموردان» has its figure again; only «كم عميل عليهم لنا» (how many customers) gets the three buttons now.
- Tests: `services/studio/tests` 7,239 (6 min 15 s, four workers); `services/discovery` 3,736 (5 expected failures); web unit 3,853, types, the build of the online demo; docs, hygiene, plan independence, lanes, task trail. "frappe" and "erpnext": 0 times in the 893 files of the build. `evals` and `services/blueprint` were not run again: nothing they use changed.
- Known and left: when an AI names the other side no figure is shown, but its pick is still the first button.
