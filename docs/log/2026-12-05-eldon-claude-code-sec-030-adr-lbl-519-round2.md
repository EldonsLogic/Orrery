# Session log: sec-030-adr-lbl-519-round2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / fable-5.2
Plan IDs: SEC-030

## Summary
Eldon's line-by-line review of #519 for the changes since 89aff1fa (22 items at 1f3f041e; the ten risky items, in four groups, had an independent read-only security read first: all four groups found defects in the text, none in the bytes; the five 2.6 vectors were recomputed and match). ADR-0092 changed, docs only: depth and integer limits stated exactly (2.2), verify applies the input rules to stored rows (2.3), stale 2.6 paragraph fixed; signed head fields and encodings pinned, verifiers never rebuild signed bytes, key validity judged by the export location's write time, previous-export hash defined, export 1 at tenant creation, write-once defined, staff-class events exported before the action, hashes always recomputed from row content, verifier keeps its own high-water mark (4.3 to 4.6, 5.3); idempotency match rule (5.2); no v1 code path in the real store and a constant accepted-domain set (5.5); conformance suite takes the format under test (6.1); dual write as an ordered protocol with cross-committed hashes (6.6); recovery from the newest reachable export with two people and a signed recovery statement (6.8). The partner's round-2 findings 1 to 3 and Low 13 are covered by these.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: the changes above
- docs/decisions/INDEX.md: ADR-0092 row brought up to date
- docs/open-questions.md: Q-770 note (key kept for the life of the chain)

## Decisions
- In ADR-0092 (Proposed). New commitments SEC-008 inherits: export 1 at tenant creation, security-class events exported before the action, two-person recovery with a signed recovery statement, cross-committed hashes for staff actions.

## Tokens or cost
Not measured.

## Next step
SEC-030 (#507): add the copied-to-another-tenant test with a `copy` method on `Tamperer` and correct the `ports.py` docstring (ADR-0092 2.6, 3.1). #519: partner re-review of this head and the RULES 42 security review; do not merge before #502 (Q-754) and #507. SEC-008: its own ADR answers Q-769.
