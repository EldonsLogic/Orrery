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
- `scripts/scan_secrets.py`: added patterns (quoted value under a compound name or JSON key, unquoted value in a settings or Markdown file, `name=value` inside a text, password inside an address, Stripe live key, signed token), `--commits BASE HEAD`, `.env.example` and files that are not clean UTF-8 are no longer skipped, a list of eleven made-up test values each bound to its file and its hash. The earlier patterns are unchanged and still read a line to its end.
- `scripts/tests/test_scan_secrets.py`: new, 25 tests; the first 16 were written before the script and failed on the old one.
- `.github/workflows/ci.yml`: the `secret-scan` job fetches the history and scans the commits of the PR.
- `docs/PLAN.md`: the INF-006 row names the three pipeline gaps the partner asked for.

## Checks
- Full history of main (5,842 commits, merges counted, 20 seconds): 0 hits. With the list of made-up values switched off the first version found exactly those values, so the run does read the lines.
- The 24 open pull requests, scanned the same way: 0 hits, so none turns red because of this change.
- Tree scan: about 7 seconds, 8 before. Worst made-up line found: 13 seconds for a million characters, growing in step with the length.
- Deliberate breaks in a scratch copy: eleven on the first version and 25 on the second. Two were missed at first (skipping `.env.example`, accepting a name instead of a full commit id); each got its own test.

## Known limits
- Under a compound name the value must hold a digit next to letters, a capital inside a word or one of `!@#%^&*+=`. A password of plain lower-case words, such as four joined words, still passes there; without this limit 32 ordinary test values and web settings in 16 files would be flagged.
- A value that contains a word such as `test` or `example` still passes, as before.
- Lines added only inside a merge commit are seen by the tree scan, not by the commit scan.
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

## Next step
INF-006 (b): the Python tests report on every PR. It waits for the open pull requests that change `tests.yml`. Then (c), the dependency audit.
