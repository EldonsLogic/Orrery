# Session log: fix-592-round1

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-026

## Summary
Fixes for round 1 of the partner's cross-vendor security review of #592 (High 1-4, Medium 5-7 and 9, Lows), each
reproduced first by a failing test in `services/operate/tests/privacy/test_privacy_review_fixes.py`.

## Files touched
- services/operate/privacy/mask.py: invisible format and control characters (what `runtime/untrusted.py` strips
  later) are ignored when matching and dropped with the identifier (H1); a comma is always a boundary and `.` or
  `٫` joins digits only as a decimal point with 1 to 3 digits after it; a run of 8+ digits after a point is
  masked (H2); long digit runs are recorded directly, no `#` filler (M5); document numbers
  keep their digits only after a reviewed prefix or in an engine naming series `PRE(-PRE){0,2}-YYYY-n` (M7); punycode TLDs in e-mails (Low).
- services/operate/privacy/policy.py: `access` excluded by default (H3); `DOC_PREFIXES` (M7); Egypt PDPC licence
  labelled UNVERIFIED (Low).
- services/operate/privacy/fields.py: the caller needs a role in `requires.roles`; a non-string hidden-field entry
  withholds the result (H4).
- services/operate/privacy/gate.py: tool-call arguments in steps masked (M6); UNVERIFIED label (Low).
- services/operate/runtime/schedule.py: a `pd_none` becomes `pd` unless the block passes `redact.verify_redacted`
  (M9).
- services/operate/runtime/agui_adapter.py: market checked before `model_for` builds a port (Low).
- services/operate/README.md, docs/PLAN.md (stale "blocked" text on the OPR-026 row), test fixtures given
  `requires.roles`.

## Decisions
- `DOC_PREFIXES` is a small allow-list from the ids in repo fixtures plus the engine's default naming series
  (UNVERIFIED against a live site); other prefixes are masked. Reviewer to confirm the list.
- M8 (history cut before masking) needs `services/operate/chat/history.py`, outside this PR's files: not fixed here.
- HR child tables deferred to ERP-043 (partner).

## Tests
- `pytest services/operate/tests -q`: 1478 passed, 1 skipped. `pytest evals/tests/test_e2e_rehearsal.py -q`: 22
  passed. `_fold_digits` mutation now killed (Arabic-Indic ISO date test). check_docs, check_repo_hygiene,
  check_plan_independence OK.

## Cross-model review of the fix
- Over-masking of engine naming series (`HR-EXP-2026-00001` and 16 others) fixed by matching the series shape;
  under-masking of `1.0551234567` and `12.2345678901` fixed by removing the fraction exemption. Tests added.
- A series number followed by a space and an amount (`INV-2026-00012 12,500.00`) was masked: the series number is
  now kept and what follows it is checked on its own.

## Tokens or cost
Unknown.

## Next step
Round 2 review of #592; M8 fix in `chat/history.py` (mask before truncating) as a follow-up in OPR-026's scope.
