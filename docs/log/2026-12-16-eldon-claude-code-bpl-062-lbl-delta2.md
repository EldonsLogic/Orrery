# Session log: bpl-062-lbl-delta2

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-062

## Summary
PR #747 line-by-line by Eldon at 9ade9d81, items 3, 5 and 14, plus the Fable check's last point: rule 10 states the `engineMethod` forms, the rigid list refuses more ledger records plus the repost and engine configuration records on one code path, and each refusal carries a hint that fits the problem.

## Files touched
- contracts/engine-rigid-fields.json: `ledgerRecords` adds Advance Payment Ledger Entry, Bin and Account Closing Balance; new `ledgerRepostRecords` (Repost Item Valuation, Repost Accounting Ledger, Repost Payment Ledger, Ledger Merge, Transaction Deletion Record) and `engineConfigRecords` (Property Setter, Custom Field, Client Script, Server Script, DocType, DocPerm, Custom DocPerm, User, Has Role, Role, Role Profile, User Permission, plus DocField, Customize Form, Data Import, Bulk Update and DocShare from the security review), each with a note citing the doctype paths at the pinned tags (GitHub contents API, read 2026-12-16). Version stays 0.3.0 (unmerged).
- contracts/engine-mapping.md: rule 10 names the three lists, the four `engineMethod` forms (Title Case records only, entry records the mapping maps, `make a` or `make an`) and the hint by problem. Version stays 0.4.0 (unmerged).
- contracts/README.md: the two rows name the new keys and the forms.
- docs/decisions/ADR-0121 (Proposed): Consequences state rule 10, the lists and the forms; the stale "still owed" line now says what the compiler refuses.
- services/blueprint/compiler/rigid.py: `refused_record` reads every key in `REFUSED_KEYS` with its own reason and replaces `is_ledger_record` in all four callers (entry loop, targets, settings, methods); hints `HINT_REMOVE` > `HINT_NAME` > `HINT_SETTING`, chosen per field and on the entry-level message; `METHOD_HINT` shows both articles.
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py, test_cmp_operation_method.py: tests written first (48 failed before the change).
- docs/open-questions.md: Q-895, the two fail-open defaults left (unknown records outside rule 8's scope; `ledgerEffect` as the mapping's own claim).

## Decisions
- Engine configuration records refused on the same path: no example, fixture or eval maps any of them (git grep over contracts, services, evals, connectors, components; the hits in apps/engine are the adapter's own calls, not mappings). A link field may still point at one.
- Loyalty Point Entry left out: Eldon's item 5 named three records.
- RULES 42 security review (Sonnet, different model): no High. Medium fixed: DocField, Customize Form, Data Import, Bulk Update and DocShare write configuration or any record, now in `engineConfigRecords` (names read at the frappe tag; their behaviour is UNVERIFIED on a bench). Lows fixed: rule 10 says child entries count for a method record and which refusals carry a hint; `HINT_REMOVE` no longer says the engine writes repost or configuration records.

## Tokens or cost
Unknown.

## Next step
- Checks: services/blueprint/tests 4313 passed; contracts/tests plus evals/tests 1920 passed, 22 xfailed; repo hygiene OK. Python 3.12 scratch venv.
- Q-895 for Eldon. Human line-by-line review of this delta still needed (Tier 3).
