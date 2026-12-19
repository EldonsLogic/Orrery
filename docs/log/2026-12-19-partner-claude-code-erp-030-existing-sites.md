# Session log: erp-030-existing-sites

Date: 2026-12-19
Author: partner
Tool and model: claude-code / claude-opus-5-5 (implementation sub-agent)
Plan IDs: ERP-030

## Summary
Sites that already exist, and sites made by the provisioning script, get the "sales discounts before VAT only" rule of ADR-0135; Eldon's four Low findings on PR #869 are answered.

## Files touched
- `patches/erp_030_net_total_discount.py`, `patches.txt`, `hooks.py`: the rule is set by a migration patch and at install. `never_skip_patches` names the patch.
- `adapter/frappe_backend.py`: a missing document table stops the setup before the first write (it was skipped); the limit on credit notes is stated in full. The conditions of the rule are unchanged.
- `proofs/phase0_bench_proof.py`: the discount variant uses "Net Total".
- `tests/test_erp_030_net_total_discount.py`: three offline and three live tests added.
- ADR-0135: a dated note. The decision is unchanged.

## Found while checking the handed-over patch
- `bench migrate --skip-failing` would have recorded a failure of the patch as skipped and gone on. The engine has a hook for patches that may not be skipped; the patch is now in it.
- The error was only "engine_unavailable". It now names the rule, the site and the cause.

## Bench results (erpnext 15.129.2, frappe 15.131.0, local image, own project)
A site made with the code from before PR #869, with 24 committed sales documents (with and without a discount on the total, drafts and posted):

| Step | Result |
|---|---|
| Migration with a fault put in, without and with `--skip-failing` | both stop with our message; no patch record, rule or property setting; documents identical |
| State after the failure | the four column defaults are already changed; every new field on the four types is refused; the rule is not active |
| Full `bench migrate` | passes; 4 rules, 4 settings, 1 patch record; every row of the sales, tax and ledger tables identical |
| Second migration; the patch run by hand; a migration that loads the four types again | nothing written |
| After it | new discount on the total refused on all four types; credit notes of old invoices and returns of old deliveries post with the same amounts; a new field is accepted |

- Fresh install with `scripts/provision_tenant_site.py` (SA and AE): the rule is there when read in a new process; a later migration writes nothing. With `--apps change_engine` only, the script stops with an error.
- Phase 0 proof E0-2 on a fresh site: passed, 135.00 for order and invoice, 4 ledger rows after the cancellation; the same on main's code. These documents carry no tax, so the basis does not change the figure.
- E0-4 and E0-5 report "not passed" and E0-6 stops with an error, on main's code in the same way. Not from this change and not touched.

## Eldon's Low findings
1. Comment and ADR note: a credit note can also be switched to a discount on the total when its original had one before VAT.
2. Confirmed on the bench: the credit note made from a goods return names no original and is refused when the old delivery had a discount on the total. The engine's own option "Issue Credit Note" then refuses the whole return. It stays refused: the rule reads only the document's own fields, and these look like a free-standing credit note with a new discount. The credit note made from the invoice posts, with the amounts of the invoice.
3. Confirmed on the bench: amending is refused until the discount is before VAT; cancelling works. Auto Repeat (off for invoices until a site switches it on) is refused. With an outgoing mail account the engine logs the refusal and switches that repeat off. Without one, its notice by e-mail fails: the whole run is then undone, the other repeats of that run included, and the repeat stays on (the failing e-mail was seen on the bench, the undo is read from the engine's source).
4. It stops now. No product path or test makes a site without the accounting app. Only the development script can, with its `--apps` option (our app alone, or before the accounting app); both now stop at the install, on purpose.

## Tests
- Full CI bench runner on the final code, every site carrying the rule from its installation: passed. Module list 83 tests, 10 skipped (the offline class), 222 s here against a limit of 300 s; ERP-046 6; ERP-014 7; ERP-015 10; BPL-027 10.
- ERP-030 module: offline 10 OK, live 14 OK (live ones also on the migrated old site: 13 OK; the amend and Auto Repeat case failed there on its test set-up, was corrected and passed on the fresh CI site).
- 48 offline engine test files that use the backend, the simulator, the hooks or the patches: all pass.
- Mutations, offline, in a scratch copy: 9 of 9 caught (hook entries, patch line, missing table, swallowed failure, error text, a wider exception).

## Decisions
- None new. ADR-0135 stays Proposed.

## Tokens or cost
Unknown.

## Next step
ERP-030: review by a different model, the RULES 42 security review and Eldon's line-by-line review. Open for the founders: the credit note from a goods return of an old delivery.
