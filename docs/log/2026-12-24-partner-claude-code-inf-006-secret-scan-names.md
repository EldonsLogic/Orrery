# Session log: inf-006-secret-scan-names

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
The secret scan now sees the common ways a password is written that it missed, and reads every commit of a pull request, not only its final files.

## Why
The scan needed the bare word before the sign, so `DB_PASSWORD`, `JWT_SECRET`, `client_secret`, a JSON `"password":` key and unquoted values in settings files all passed (tried with made-up values on main at 95609db37). It also read only the final files: a secret added in one commit and removed in the next stayed in the public history unseen.

## Files touched
- `scripts/scan_secrets.py`: added patterns (quoted value under a compound name or JSON key, unquoted value in a settings or Markdown file, `name=value` inside a text, a default value as in `getenv("DB_PASSWORD", "...")`, password inside an address, Stripe live key, signed token), `--commits BASE HEAD`, `.env.example` and files that are not clean UTF-8 are no longer skipped, a list of eleven made-up test values each bound to its file and its hash. The earlier patterns are unchanged and still read a line to its end.
- `scripts/tests/test_scan_secrets.py`: new, 31 tests; the first 16 were written before the script and failed on the old one.
- `.github/workflows/ci.yml`: the `secret-scan` job fetches the history and scans the commits of the PR.
- `docs/PLAN.md`: the INF-006 row names the three pipeline gaps the partner asked for.

## Checks
- Full history of main (5,863 commits, merges counted, 38 seconds): 0 hits. With the list of made-up values switched off the first version found exactly those values, so the run does read the lines.
- The 25 open pull requests, scanned the same way with the final version: 0 hits, so none turns red because of this change.
- Tree scan: about 7 seconds, 8 before. About 10,000 random repeated inputs of 20,000 characters: none slower than 0.3 seconds, so no input was found whose time grows faster than its length.
- Deliberate breaks in a scratch copy: eleven on the first version, 25 on the second, 4 on the third, 2 on the fourth, 9 on the fifth. Two were missed at first (skipping `.env.example`, accepting a name instead of a full commit id); each got its own test.

## Known limits
- Under a compound name the value must hold a digit next to letters, a capital inside a word or one of `!@#%^&*+=`. A password of plain lower-case words, such as four joined words, still passes there; without this limit 32 ordinary test values and web settings in 16 files would be flagged.
- A value that contains a word such as `test` or `example` still passes, as before.
- Lines added only inside a merge of three or more branches are seen by the tree scan, not by the commit scan: git skips them.
- Not seen: a value under a bare `auth` name, `ENV NAME value` without a sign in a Dockerfile, passwords given as command options.
- `docs/brand/`, `dist/`, `build/` and image names stay skipped, as before. A pull request runs its own copy of this script, so a change to the script needs a careful review.
- GitHub's own secret scanning (GOV-026) stays the check for provider tokens.

## Decisions
- None needs an ADR. The partner asked for this work in the DevOps thread on 2026-12-24; the three gaps are folded into INF-006 (RULES 53).

## Delegated tasks
- INF-019 slice 1 (local foundation: worker, scheduler, health), Claude Opus 5.5, own branch `inf-019-local-foundation`, paths `infra/dev/docker/**` and its plan row: running, recorded in its own log.
- Review of this change at 4164fea1a: Claude Sonnet 5.5 (same vendor, a different model): changes needed, 1 High, 5 Medium, 4 Low.
  - Fixed: H1 (the first version cut a line at 20,000 characters, which lost hits the old script had), M1 (a pull request could mark its files as binary and hide them), M2 (an empty range passed), M3 (one slow check on very long values), M4 (files that are not clean UTF-8 were skipped), M5 (the common forms it listed; the rest is under Known limits), L1 and L2.
  - Kept: L3 (skip rules older than this change, listed above) and L4 (a rare false alarm on names such as `existingSecret`).
- Check of the fixes at dcd023c38, same reviewer: changes needed, 2 Medium, 2 Low, all caused by the fixes and all fixed. N1: `?token=` repeated on one line took time that grew with the square of its length (the author found the same in the signed-token pattern). N2: a value in a link was missed when a space, the end of the line, a backtick or a bracket followed it. N3: a file name with odd bytes could turn into a skipped path in the commit scan. N4: a wrong statement on the slowest input in this log.
- Third check at 6d84cbd8a, same reviewer: N1 to N4 closed; 1 Medium, caused by the N2 fix: a value with a bracket or a comma among its first characters was cut and missed. Fixed: the value holds the same characters as at dcd023c38 again, only what may follow it was widened, so no earlier detection is lost.
- Fourth check at 8367d360c, same reviewer: approve.

## Review from Eldon's side at 8367d360c (Claude Sonnet 5.6): changes requested, 2 Medium, 3 Low, all fixed
1. The help text told people to edit the line, but the commit scan stays red because the older commit is still read. In that mode it now says to use a new branch and a new pull request.
2. Nine common forms passed: names with an ending (`SECRET_KEY_BASE`, `DB_PASSWORD_PROD`, `DB_PASSWORD_2`), a type between name and value, and default values. All are seen now. On 322,000 random lines nothing found at 8367d360c is lost.
3. A value added only while resolving a merge was not seen by the commit scan. It is now (`--diff-merges=remerge`, git 2.36 or later; an older git fails with exit 2), so only merges of three or more branches stay in the list above.
4. A file name with a quote switched off the rule for settings files. Fixed.
5. The commit scan now prints `not scanned: <path>` once for each file it skips.
The remark that the pull request text was out of date did not apply: it had been corrected before the review.

Check of these five changes at dfc6ec1e1 by Claude Sonnet 5.5: approve, 2 Low, both on this log and corrected (the git version, merges of three or more branches).

## Next step
INF-006 (b): the Python tests report on every PR. It waits for the open pull requests that change `tests.yml`. Then (c), the dependency audit.
