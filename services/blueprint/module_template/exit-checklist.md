# Module track exit checklist

A module track is done only when every line is ticked in its session log, with the command or file that proves it. Customer-visible text never names the engine (ADR-0016).

- [ ] **Load budget:** no screen load budget is approved in `docs/architecture/` yet. The module owner records the approved budget (figure and where it was approved) and the measured figure for each screen in the session log at exit; a module with no approved budget is not done.
- [ ] **String parity:** every key exists in `ar` and `en`, no empty strings, same placeholders (the template test pattern).
- [ ] **No engine names** in UI text, errors, emails, PDFs, API paths, titles or bundles.
- [ ] **Evals in Egyptian and Gulf Arabic:** at least the cases in `evals/sets/<module>/`, passing the set threshold; reviewed by a native speaker of each dialect.
- [ ] **Isolation tests:** tenant A never reads or writes tenant B's records through the module (tests named `isolation`).
- [ ] **Reconciliation:** where the module touches money or stock, totals reconcile to the ledger; unknown outcomes are reconciled before any retry.
- [ ] **Field-level permission tests:** each restricted field is hidden or read-only for a role that lacks it, in the screen and in the tool call.
- [ ] **Tokens only:** no hard-coded colours or fonts; light, dark and tenant themes checked.
- [ ] **Synthetic data only** in fixtures and evals.
