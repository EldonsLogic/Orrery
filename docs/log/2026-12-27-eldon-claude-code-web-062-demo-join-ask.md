# Session log: web-062-demo-join-ask

Date: 2026-12-27
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: WEB-062

## Summary
The work of #1036 from 0192fe09 to b62f199a, and the four button texts of #1038 (commit acf97107, head 9945a12f), taken into the demo branch on top of e89a0aa1.

- Taken commit by commit (`git cherry-pick -x`), not by a merge. b62f199a carries main at b64c6640, 32 merged pull requests that this branch does not have: 431 files, five more conflicts, two of them in the questions of the interview. The five commits of #1036 itself touch 12 files. GitHub does not show b62f199a as part of this branch for that reason.
- One conflict, `services/studio/tests/test_practice_ask.py`, the list of ways to ask who owes us: the words of b62f199a, and the line «من يدين لنا بالمال؟» of this branch below them.
- `services/studio/practice/sides.py`, `manners.py` and the seven test files `test_practice_ask_*.py` are the same as at b62f199a, byte for byte. `ask.py` and `test_practice_ask.py` keep what this branch added earlier.
- The new rule and the new texts belong together: a test of this branch types every button text and expects its own question. With the old texts it fails.
- The other commit of #1038, two names in the demo's menu, changes nothing here: this branch had those lines already.

## Files touched
15 files of the two sources and this log.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: #1036 gets one more commit (two figures of the wrong side found at b62f199a). It comes in the same way, then this branch is pushed.
