# Session log: web-062-practice-ask-round5

Date: 2026-12-26
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Fixes the partner side's review of #1036 at a74a0c6c4 (one Medium, one Low), and one Low of the security read of the joined demo. A small word that may also be a name keeps the figure away unless the sentence decides that it is no name.

## Files touched
- services/studio/practice/manners.py: «رجاء» at the end of a question stays, with its ending («رجاءً») it is "please" everywhere; `HIM_OR_HER`, `WHO` and `about_one` find an Arabic question about "him" or "her" in all its forms, not only «كم/هل … عليه»; «مشكور», «لطفا» and «فضلا» stay behind such a question and right behind "balance", "sales" and the like
- services/studio/practice/ask.py: `_bare` uses these; «معين», «معينة», «مرحبا», «إعمار» and "hello" are names where a name may stand (`CALLED_SO`)
- services/studio/tests/test_practice_ask_manners.py: the review's sentences, more of each kind, with and without a customer of that name, by code and by every pick of an AI
- services/studio/README.md: the Sir and please exception, and the plain sentence about names made of ordinary words

## Decisions
- None that needs an ADR. «كم علينا رجاء» without the ending gets the three questions now: it may be a name, and the sentence does not decide it.
- «ما طلبات عميل معيّن؟», one of the written questions, stays as it was: "a certain customer" behind "orders of".

## Checks
- The new tests on the old code: 55 red, all green now. No existing question lost its answer; none was changed.
- 11,235 made-up questions about "him" or "her" behind «سلام»: 3,075 showed a figure, now 562. Those have a subject of their own («متى يدفع العملاء») or are forms nobody writes.
- 6,048 sentences, the questions of the tests with a polite word before or behind: 461 more have a figure (nearly all with «رجاءً»), 4 lost it (a bare «لطفا» right behind an indefinite noun, such as «متأخرات لطفا»), no figure is another one.
- 34 rules taken out once each: every one turns a test red.
- `services/studio`: 4,062 tests pass in two parts (3,104 of the practice company, 958 others); the practice part ran again on the last version, with `test_online_store.py`: 3,143. `check_docs`, `check_repo_hygiene`: clean.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the partner's side reads a74a0c6c4 to the new head. #950 takes this in after that.
