# ADR-0140: Printed document labels, tax-invoice wording included, live in one JSON catalogue with a reviewed flag

Status: Proposed
Owner: partner
Approved by: pending. The partner chose the outcome on PR #709 (question 2, answer A, 2026-12-10, posted by the coordinator). Needs Eldon's line-by-line review (Tier 3, ADR-0031) and the security review (RULES 42)

Plan ID: ERP-030.

## Context
The labels of the plain bilingual tax invoice (ERP-007) and of the branded documents (ERP-016, ERP-025, CMP-046) were Python dicts in `print_formats/`. The native Arabic review of ADR-0033 needs a place where each label says whether a native reader has approved it. On PR #709 the partner chose, for question 2, answer A: "One JSON catalogue in the engine's `i18n/` folder with a 'reviewed' flag per label; the existing refusal reads that flag."

That catalogue also holds legally required wording: the invoice titles ("Tax Invoice", "Simplified Tax Invoice", credit and debit notes), the VAT number label and the VAT category names. Until now that wording could change only by a code change.

## Decision
- One catalogue, `apps/engine/change_engine/change_engine/i18n/document_labels.json`, with five groups: `invoice`, `invoice_titles`, `invoice_fallbacks`, `vat_categories` (printed by the plain invoice without the review gate) and `documents` (printed through `label_pair`, which refuses an unreviewed label outside dev and test).
- Each label has `ar`, `en` and `reviewed`. Approving a `documents` label is its flag set to true, with its key named in the test's approved list in the same PR. The PR that approves a label gives the date of the native review and where the reader's sign-off is kept.
- While the four groups print without the gate, they must hold `reviewed: true`. That records how the code has treated them since ERP-007, not a native review. RULES 32 and ADR-0033 decision 3 ask for that review. Whether these labels are blocked until it is on record is [Q-933](../open-questions.md), which is open and not decided by this record. If the answer is a block, the PR that builds it puts these groups behind the gate and ends this rule.
- Legally required wording may live in data only with these guards:
  - The loader pins the exact keys, in order, of the four ungated groups, so a renamed title or a missing VAT category is refused at import instead of printing a fallback title or a bare code.
  - The loader refuses a duplicate key, a missing or extra field, a blank or non-text label, a non-boolean flag, an invisible format or control character, and a key in both label groups. It never repairs a file.
  - A test pins the Arabic and English text of every label and the HTML of 12 rendered documents by hash, and runs in CI (`tests.yml`, ERP-030 step). A JSON-only edit triggers it.
  - Any edit of the catalogue, a flag included, is a legal-wording change: Tier 3, with the line-by-line review and the security review.
- The catalogue path is fixed next to the loader. No environment variable, tenant setting or request reaches it.
- The Arabic UAE title, TRN and supply-date labels take their words from Article 59 of Cabinet Decision 52 of 2017 (Arabic text, accessed 2026-12-16); the link is in [uae-tax-invoice.md](../compliance/uae-tax-invoice.md).
- A file the loader refuses stops every print and every other Jinja render on the site until it is fixed (read in Frappe 15.126.0; see the loader's docstring). A wrong word in a well-formed file still loads: the CI test and the review catch it, not the loader.

## Answers after review

2026-12-24, on this record. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Eldon's side: yes (general word); partner: pending. [Q-933](../open-questions.md) is answered: option (a), with one check by a native Arabic reader before the first real invoice.

## Consequences
- A wording change needs no code change but renews the pinned hashes it moves, in a reviewed PR.
- An approval also renews the ERP-016 tests that name an unreviewed key (`test_erp_016_branded_templates.py`).
- Open, and not decided by this record: whether plain invoices are blocked until their labels have a native review ([Q-933](../open-questions.md)). This PR changes no flag, so plain invoices print as on main.
