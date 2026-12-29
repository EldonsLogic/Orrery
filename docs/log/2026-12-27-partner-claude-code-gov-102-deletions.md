# Session log: gov-102-deletions

Date: 2026-12-27
Author: partner
Tool and model: claude-code (Claude Sonnet 5.5)
Plan IDs: GOV-102

## Summary
Closed the Medium of the round 2 review of GOV-102: a commit or clean merge that only deletes files or only adds a symlink ran none of scan-secrets, repo-hygiene and no-engine-imports, because pre-commit skips a hook when no staged file matches. The three hooks now have `always_run: true`, so they run whatever the staged files are, and a test fails if that line is taken out.

## Files touched
- .pre-commit-config.yaml: `always_run: true` on the three hooks; the top comment says what runs and why
- scripts/tests/test_check_no_engine_imports_workers.py: always_run test, files-filter test, and a test that runs the real pre-commit on a throwaway repo (skipped when pre-commit is not installed)
- docs/ONBOARDING.md, CONTRIBUTING.md: the sentence on how often the checks run now holds for every `git commit` and clean `git merge`, and says the scan and hygiene checks also run inside the pre-push guard

## Decisions
- engine-image-licences and engine-app-imports keep their `files:` filter: at the old commit-message step the message file never matched it, so the old setup did not catch a deletion or symlink there either. No ADR.

## Tokens or cost
Approximate: one Sonnet 5.5 session, one advisor call.

## Next step
Fix-check of the head by Eldon's side after the coordinator commits this; GOV-102.

Closes: GOV-102
