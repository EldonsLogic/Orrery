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
- `scripts/scan_secrets.py`: three added patterns (quoted value under a compound name or JSON key, unquoted value in a settings file, password inside an address), `--commits BASE HEAD`, `.env.example` is no longer skipped, a list of ten made-up test values each bound to its file and its hash. The earlier patterns are unchanged.
- `scripts/tests/test_scan_secrets.py`: new, 16 tests, written first (all red on the old script).
- `.github/workflows/ci.yml`: the `secret-scan` job fetches the history and scans the commits of the PR.
- `docs/PLAN.md`: the INF-006 row names the three pipeline gaps the partner asked for.

## Checks
- Full history of main (3,742 commits with added lines, 644,802 lines, 17 seconds): 0 hits. With the list of made-up values switched off the same run finds exactly those values, so the run does read the lines.
- The 24 open pull requests, scanned the same way: 0 hits, so none turns red because of this change.
- Tree scan: 5 seconds, 8 before.
- Eleven deliberate breaks of the script in a scratch copy: ten caught at once; the eleventh (skipping `.env.example` again) got its own test and is caught now.

## Known limits
- Under a compound name the value must hold a digit next to letters, a capital inside a word or one of `!@#%^&*+=`. A password of plain lower-case words, such as four joined words, still passes there; without this limit 32 ordinary test values and web settings in 16 files would be flagged.
- A value that contains a word such as `test` or `example` still passes, as before.
- Lines added only inside a merge commit are seen by the tree scan, not by the commit scan.
- GitHub's own secret scanning (GOV-026) stays the check for provider tokens.

## Decisions
- None needs an ADR. The partner asked for this work in the DevOps thread on 2026-12-24; the three gaps are folded into INF-006 (RULES 53).

## Delegated tasks
- INF-019 slice 1 (local foundation: worker, scheduler, health), Claude Opus 5.5, own branch `inf-019-local-foundation`, paths `infra/dev/docker/**` and its plan row: running, recorded in its own log.
- Review of this change: Claude Sonnet 5.5 (same vendor, a different model), result below.

## Next step
INF-006 (b): the Python tests report on every PR. It waits for the open pull requests that change `tests.yml`. Then (c), the dependency audit.
