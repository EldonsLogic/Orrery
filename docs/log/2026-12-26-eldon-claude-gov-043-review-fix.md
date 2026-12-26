# Session log: gov-043-review-fix

Date: 2026-12-26
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6
Plan IDs: GOV-043

## Summary
Two small commits on PR #1095 for the [second-round review of the partner's side](https://github.com/EldonsLogic/Orrery/pull/1095#pullrequestreview-6509726587) at 53278b47. The page `docs/security/off-until-checked.md` stays byte for byte the same (SHA-256 `7cb7ce39...`). New tests first, seen red on the old script, except the one for N5, which closes a gap in the tests only.
- N1 (Medium): a server variable whose name is written as bytes turns the check red again, in all three places: the constants, the names of the mapping (`os.environb`), the search words. A name in bytes counts as not written out, whatever it says.
- N2 (Low): before the start, a founder's answer in ADR-0164 needs the time and the link, and holds printable characters only; a carriage return or a U+2028 changes the text code. One sentence in ADR-0164 "Start" says that a reviewer of the other side compares the answer with the comment it links to.
- N3 (Low): an empty `--pr` is red.
- N5 (Low): a test holds that a read line names what was read with "the".
- N4 (Low): the three open questions stand in `docs/open-questions.md` as Q-981 to Q-983 (second commit, after the coordinator widened the task).
- An escaped name, found in this round and older than it: `os.environ["CHANGE\x5fENGINE_ENV"] = "test"` passed the check. The question about the test machine is now asked of the code as read, not of its raw text. New test first, seen red (second commit).

## Files touched
- scripts/check_off_until_checked.py, scripts/tests/test_check_off_until_checked.py: N1, N2, N3, N5, the escaped name
- docs/open-questions.md: Q-981 to Q-983 (N4)
- docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md: one sentence in "Start" (N2)

## Decisions
- None.

## Founders' read
Open. The last step of `pr-log-gate` stays red, on purpose, until the log has the read line of both founders for the final text and ADR-0164 says Accepted.

## Tokens or cost
Unknown.

## Next step
GOV-043: the partner's side checks the difference since 53278b47; then the partner's own read, and the last push with the founders' words.
