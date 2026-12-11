# Session log: opr-045-egypt-placeholders

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: OPR-045

## Summary
Eldon approved one new row, OPR-045 ("Yes, add it", 2026-12-10, over the 616-row cap for this row only). This session added it and built its service-side step in Eldon's Operate lane: before a model call, highly sensitive values are swapped for placeholders, and the real values are restored in the reply and in tool-call arguments. The step is not wired to any model call, and the Egypt market gate stays closed until the partner agrees to amend Q-881.

## Files touched
- docs/PLAN.md: new row OPR-045 (eldon, doing).
- services/operate/privacy/placeholder.py: new. `swap`, `restore`, `swap_value`, `restore_value` and the per-call `PlaceholderMap`, held in memory only. Its repr hides content, and pickling and copying refuse.
- services/operate/tests/privacy/test_privacy_placeholder.py: new, 34 tests. They use synthetic data in Arabic and English. They cover invented or altered placeholders, refusals when unsure, and that the map never shows its content. They also confirm no logging or network code, no call site, and that the Egypt gate is still closed.

## Decisions
- Eldon, 2026-12-10: only highly sensitive details are hidden (national id and passport numbers, bank details, salaries, legally sensitive categories). Names and ordinary business details pass through. This changes Q-881, so it needs the partner's agreement before anything is wired. Asked on the PR.
- Any leftover number of 8 or more digits, or any IBAN, is also swapped and then restored. Phone numbers are swapped too, which is conservative.

## Tokens or cost
Unknown.

## Next step
- Partner: agree or not to the Q-881 change on the PR; PLT-043 acceptance of placeholder items; PLT-010 Egypt-hosted endpoint.
- Then OPR-045 continues with an ADR amending ADR-0088, model-call 0.5.0 `placeholder` transform, and wiring in the chat runner behind the market gate.
- Security review by a different model; Tier 3 line-by-line by Eldon.

## Review round 1 (Claude Sonnet, head 0b387921, changes needed)
All six findings were fixed in this PR, each with tests written first (40 new cases failed before the fix):
- **Text matching:** text is now read through one canonical view with an index back to the original. The view drops format and control characters (bidi marks and zero-width characters included), applies NFKC (Arabic presentation forms), folds digits, drops Arabic diacritics and tatweel, and folds alef, yaa, Persian yeh and keheh, and taa marbuta.
- **Listed values:** found by plain substring search, with no per-value regex, so nothing is left in the `re` cache.
- **Salaries:** compared as numbers over runs of digit groups (`12,000,`, CSV, `EGP.12000`, `12 000`, `١٢،٠٠٠`).
- **Unlisted ids:** an id split by single separators is swapped.
- **Tool results:** `swap_value` refuses unknown leaf types.
- **Restore:** refuses any bracket pair or placeholder-like word left after exact substitution.
- **Call-site test:** now checks every import form.

Known limits: `12k` is not matched. A 100k-character adversarial input takes about 2 s.

The PR is now about 545 lines (over the ~400 guide), because review findings are fixed in the same PR (GOV-093).

## Review round 2 (Claude Sonnet, head acceadf9, changes needed)
Fixed in this PR, tests first (18 new cases failed before the fix):
- **Compatibility digits:** a footnote, superscript, fraction or circled digit is now a boundary, never part of a number.
- **Listed values:** must be a list, tuple, set or frozenset, so an iterator that would be used up is refused. `swap_value` now compiles them once per call.
- **Thousand words:** `12k`, `12 thousand`, `12 ألف` and `12 آلاف` are matched.
- **Size cap:** a total cap (`MAX_TOTAL_CHARS`) on `swap_value` and `restore_value` refuses an oversized call.

Remaining documented limits: a gap of 3 or more characters inside a number, and other multipliers (`1.2m`, `مليون`). Over-refusal of nested-bracket text and `employee_id_12` is left for the wiring step.

## Partner review round 1 (sayegh9, 281b34c5, CHANGES_REQUESTED) and partner decision
- **Partner decision:** the partner chose option C on #707 (comment 7587078901): all Egyptian customers. Recorded without editing any accepted ADR:
  - new ADR-0122 (Proposed), which amends Q-880 and Q-881 for Egypt;
  - new open question Q-891 (answered), with a short pointer added to Q-880 and Q-881;
  - the INDEX row and the OPR-045 row now name Q-880 as well (M2).
- **Code, tests first (27 new cases failed before the fix):**
  - H1: `ألفًا`, `ألفا`, `آلافا` and `thousands` are now matched, as are `12kEGP` and `12 ألف و500`.
  - M1: composed and decomposed letters now match (NFKD, combining marks dropped).
  - L4: Cyrillic and Greek look-alikes are read as Latin.
  - L1: an issued tag in capitals with an issued number (`ID-1`, `[ID:1]`, `**ID**_1`) refuses in restore, while `ID 1042` passes.
  - L2: a huge int refuses cleanly.
  - L3: a float salary is accepted.
  - L7: at most 5000 listed values.
  - Coordinator's leftovers: a salary written all in superscript is matched, because compatibility digits are a boundary only when they touch an ordinary digit.
- **M3, M4, L5, L6:** written into the module docstring and ADR-0122 as wiring rules and open items.
- **Founder decisions still open:**
  - how the gateway may accept a placeholder item (M3);
  - whether PLT-010 covers an Egypt-hosted endpoint;
  - updates to ADR-0053 and model-gateway.md (partner's documents).
