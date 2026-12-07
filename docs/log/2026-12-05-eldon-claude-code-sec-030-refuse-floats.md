# Session log: sec-030-refuse-floats

Date: 2026-12-05
Author: eldon
Tool and model: claude-code (Sonnet 5.5, claude-sonnet-5-5)
Plan IDs: SEC-030

## Summary
The audit-chain canonicalisation now refuses floats, finite or not, fail-closed as `AuditInputError`, as ADR-0092 2.2 (PR #519, Q-767) specifies; both Lows from verify-507 fixed.

## Files touched
- services/control-plane/auditstore/ports.py: `_check_json` refuses any float (and float subclasses) with a message naming the fix; docstring no longer mentions float `repr`; unused `math` import removed.
- services/control-plane/auditstore/conformance.py: pinned vectors use `"1.5"` and `"250.75"` strings (hashes recomputed with a separate hashlib and json script); float cases (1.5, 0.0, nested, -inf, float subclass) in the refused payloads; tests for the error wording and for a stored body holding a float.
- services/control-plane/tests/auditstore/test_fake_conformance.py: two tests force `RecursionError` (monkeypatched `json.loads` and `json.dumps`), because 100,000-deep JSON no longer raises it on Python 3.15 (verify-507 F1); mutation check: removing `RecursionError` from `verify_chain` fails the new test.
- docs/log/2026-12-04-eldon-claude-code-sec-030-line-by-line-fixes.md: raw U+202E replaced by the text `\u202e` (verify-507 F2; the file is this PR's own new log).

## Decisions
- Follows ADR-0092 section 2.2 (Proposed, PR #519) and Q-767. The ADR gives no error wording beyond `AuditInputError`; the message is ours.

## Tokens or cost
Not measured.

## Next step
Eldon re-check and partner review of #507; #519 can drop its 'code does not yet refuse floats' caveat. SEC-008 stays after ADR-0092 is accepted.
