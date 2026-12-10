# Session log: dsc-020-bare-rial-unset

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-020

## Summary
Built the last DSC-020 item, Q-117: document intake no longer reads a bare rial sign as SAR. `find_currency` returns no code for it (flagged ambiguous), so the `currency` value keeps its OCR text and `#meta` (needs_human_check=true, ambiguous_symbol) but has no `#norm`; a human chooses SAR or QAR. Explicit codes (SAR, QAR, ر.س, ر.ق and the others) still win. Tests written first and seen failing. DSC-020 set done: every item in the row is now on main (see the 2026-12-03 log for Q-93 to Q-423).

## Files touched
- services/discovery/connectors/intake/parse.py: bare rial sign returns code None (Q-117).
- services/discovery/connectors/intake/fields.py: currency with no code gets no `norm` and no `norm_kind`.
- services/discovery/tests/connectors/intake/test_intake_extract.py, test_intake_parse.py: expectations flipped from SAR to unset; new tests for the unset value, a same-line explicit code and the first-line-decides rule.
- docs/PLAN.md: DSC-020 done.
- Review round 1 (#642 comment, item 1 blocking): `parse.py` SR and QR count as a currency only next to an amount, so "QR Code", "رمز QR" and "Sr." no longer give a code beside a bare rial sign; `fields.py` flags an item line with a fourth number column `extra_number_column` (needs a human). Tests first, seen failing.
- Review round 2 (#642 comment, item 1 blocking): "next to any digit" was too loose (QR2024-001, Ref SR12345, 12345SR read as codes). SR and QR now count only as a whole token beside a money-shaped amount on a money line (subtotal, VAT, total, item), with no word, dot or hyphen after; every review probe is a test, seen failing first.
- Partner review (CHANGES at 4caa3171, H1, M1 to M5, L1 to L3): exactly one space between SR or QR and the amount (H1: `SR2024.11` was read as a code); item lines no longer count as money lines (M1, also removes the second ITEM run, L1); any digit in an item description is flagged extra_number_column (M4); after the code only line end, closing bracket or an amount (L2). Every probe is a test, seen failing first. M2, M3, M5 and L3 recorded on the Q-117 line; their plan row is a founder decision (no row added). Merged main (PLAN.md conflict: kept main's PLT-047 and PLT-048, this branch's DSC-020).
- Line-by-line round 4 (2026-12-10, item 1 blocking, partner M2): Arabic forms (ر.س, ر.ق, د.ا, ج.م, درهم, جنيه, ريال سعودي, ريال قطري) count only with no letter touching them, so header sentence ends no longer set a code above a bare sign; the SR/QR tail now needs a money amount, not any digit (item 6, L2). The probes and short-form positives are tests, seen failing first. Q-117 line marked PARTLY OPEN at the front and reworded (items 7 to 9, Latin full forms, Tax Invoice header).
- docs/open-questions.md: Q-117 line records what is built and what stays open (right-to-left order; review items 3 to 5).

## Decisions
- None new; applies the answered Q-117. Across lines the first currency found still wins, so a bare sign on an earlier line leaves the currency unset even if a later line names a code (safe side: a human chooses).

## Checks for the done flip
- No consumer of `field:currency` or its `#norm` exists outside intake (repo grep of services, web, contracts, apps), so nothing falls back to SAR.
- #464 merge commit 936bf370 is on main; confusables with PROVENANCE.md, hidden-style detection, Odoo allow-list, PRE-702 and PRE-901 to PRE-903, gap-analysis `not_analysed` are present. The gap-to-requests end-to-end test has no xfails now (#505 merged).
- #464 Lows 13 to 15 (size, advisory confusable false positives, held pointers in the engine importer) stay open as review notes, not row items.

## Tokens or cost
Unknown.

## Next step
- Not in the DSC-020 row and not built: right-to-left lines in logical order or flagged (Q-117), recorded on the Q-117 line; no new row.
- Q-137 audit sink becomes mandatory once persistence exists (waits for persistence).
- Tier 3 (money field, untrusted documents): needs a different-model review and Eldon's line-by-line before merge.
