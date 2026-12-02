# Session log: bpl-032-test-06-tighten

Date: 2026-12-02
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-032

## Summary
BPL-032 investigation result: the 0-of-161 role.upsert grants bug was already fixed in #235 (e5b262e7, 2026-11-21); on the BPL-027 offline fixture 111 of the 161 tracked level-0 action triples are granted. Of the 50 omissions, 20 come from branch scope and 17 from warehouse scope, 1 (the sales representative's Item read) is withheld because a native hidden field cannot be protected, and 12 are action flags narrowed on documents that still have a grant (counts from the Codex review of #444, round 1). The only code change is a 3-line tightening of `grant_gaps` in the BPL-027 fixture test so a field-level permission rule carrying anything beyond read (and write where the role writes the document) counts as an extra grant. Written by a Claude Opus 5.5 child; the coordinator committed it. Coordination log: `docs/log/2026-11-26-partner-claude-code-partner-g1-sprint.md`.

## Files touched
- apps/engine/change_engine/change_engine/tests/test_bpl_027_fixture_real_adapter.py: `grant_gaps` flags write, delete or other flags on a field-level rule that the role's document grants do not allow (ADR-0039 item 3).

## Decisions
- Partner, 2026-12-02 (verbatim): "yes i need whole record type and per-field read-only". BPL-032 stays doing with the per-field scope (row reworded on #429). Per-field read-only may need an ADR-0051 amendment agreed by both founders before implementation; this PR does not implement it.

## Tokens or cost
Unknown.

## Next step
BPL-032: agree the ADR-0051 amendment for per-field read-only, then implement it with offline tests and bench proof. The bench still fails at step 57 (#391, BPL-033), so grants are not yet bench-proven.
