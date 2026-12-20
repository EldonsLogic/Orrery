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

## Fix round 1 on PR #889 (2026-12-20, claude-code / claude-opus-5-5; review by Claude Sonnet 5.5 at c0aff45b)
Corrections to the text above:
- "No product path or test makes a site without the accounting app" was wrong. The tenant isolation suite (SEC-004) made its prefix-twin site with our app only, so it could not build its sites at c0aff45b.
- Auto Repeat is off as shipped for invoices only. It is on for quotations, sales orders and delivery notes. A run undone by the failing e-mail also stops the other repeats that were due in it (M2 below).

| Finding | Answer |
|---|---|
| H1 isolation suite cannot build the twin site | Fixed: the twin gets `erpnext,change_engine`. Its purpose is the name (`<A's site>.sa`) with our hooks on both sides, and that is unchanged. Not `required_apps`: the provisioning script chooses the ledger settings from the list of apps it was asked for, so "our app alone" would install the accounting app silently and leave its stock valuation and ledger settings unset. An offline test checks the app list of every suite site. |
| M1 a failed install marks the patch done | The error names the repair, and the note in ADR-0135 describes the case. |
| M2 Auto Repeat effect | ADR note corrected, with the step for the operator before a migration. |
| L1 goods return | The ADR note says the question is open. |
| L2 a run over all sites | Stated in `hooks.py` and the ADR note. |
| L3 merge order | PR text corrected. PR #860 at 9f5f18da4 switches the rule off and on itself. |
| L4 cleanup | Both live cases that commit now register a cleanup that puts the rule and its patch record back. The injected failure now hits the last rule, not the first. |

Searched for other ways to install our app without the accounting app, in all tracked files except `docs/log/`: `install-app`, `install_app(`, `install_apps`, `new-site`, `new_site`, `reinstall`, `bench restore`, `--apps`, `"apps"`, `apps=[`, `after_install`, `required_apps`, `provision_tenant`. Every other caller (both bench READMEs, the phase 0, load, real-bench and headless runners, the provisioning script's default) installs the accounting app first.

Seen on a bench (frappe 15.131.0, erpnext 15.129.2, local image, own project):
- Site without the accounting app: installing our app stops with our error (exit 1). Installing again says "already installed" (exit 0) and a migration passes (exit 0), both without the rule. After installing the accounting app, the two commands in the error give 4 rules and 4 defaults; a later migration changes nothing.
- A site that failed while being created cannot be created again under its name until it is deleted.
- Auto Repeat through the engine's job runner, no mail account, three sales orders due today, the second with an old discount on the total: the run fails and nothing is made. The next day all three are picked up, none makes a document, all stay active. Saving one again gives it a new date.
- Live ERP-030 class: 14 OK. Each committing case made to fail midway: with the cleanup the site has 4 rules and 4 defaults, without it 0 and 0.

Tests on the final code:
- Tenant isolation suite (SEC-004), locally, all three sites made by the suite itself: 35 tests OK, none skipped. Only difference from CI: the local engine image was used instead of a new build (same pins).
- Offline: ERP-030 module 10 OK, isolation and Redis harness tests 40 OK, SEC-004 helper tests 45 OK, the whole `infra/dev/docker/tests` folder 177 tests OK (11 skipped: they need a bench or an image build), the QA-016 crawler tests 14 OK. Dry run of the twin's provisioning: accounting app first, then ours, with all three ledger settings.
- New guards broken one at a time in scratch copies: 6 of 6 caught offline (twin with our app only, wrong order, wrong twin name, repair text without `--force`, with a wrong patch name, without the migration). The cleanup was proven on the bench, as above.
- Not run: the SEC-004 workflow on GitHub and the full real-bench runner on this code.

## Fix after Eldon's line-by-line review of PR #889 (2026-12-20, claude-code / claude-opus-5-5; review at 3c917850)
- Request (item 15 of 19; the other 18 accepted): an open-question row for the credit note made from a goods return of an old delivery with a discount on the total, cited in the ADR-0135 note.
- Done: Q-931 added to `docs/open-questions.md` and cited in the note. The partner answered on 2026-12-20 ("6. A"): keep it refused, as built. Eldon's view is still open, so the row stays open.
- Q-931 was free: not used on main (1d6befcd) or at the head of any open PR; the highest in use is Q-930 (PR #882).
- Documents only, no code change. ADR-0135 stays Proposed.
