# ADR-0177: A posted UAE Sales Invoice carries a server-written stamp of the rule files its tax check read (CMP-046 slice 3e)

Status: Proposed
Owner: partner
Approved by: pending. Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on the PR of this slice.

Plan ID: CMP-046.

## Context
- **What posting reads today.** The posting check of a UAE Sales Invoice (`check_before_posting`, the `before_submit` hook) reads the AE pack file from the code (`components/compliance/country_pack/packs/ae/0.1.0/pack.json`), not a company's registry pin. It reads the UAE VAT rate file and the VAT account file, both pinned in code by version and SHA-256 ([ADR-0142](ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) point 3, [ADR-0148](ADR-0148-uae-vat-output-account.md)). The pack store's `contentDigest` does not cover the rate file (`contracts/country-pack-store.md`). Today both files are unsigned, so the rate is not checked and posting goes on ("EE: A").
- **The gap.** Nothing on a posted invoice says which rules its check used, or that it did not check. Copying a company's pin onto the invoice would name rules the check never opened.
- **Decision taken.** The partner, in chat, 2026-12-26 about 10:52Z: "go on, proceed with the recommendations". That is option A on the card "rules stamp": the UAE Sales Invoice now in CMP-046, honest about the draft state; the other documents and the real registry pin later, in one new row. Eldon has not answered this card.

## Decision
1. **One field.** `custom_uae_rules_stamp` on Sales Invoice: long text, hidden, read-only, not copied, not editable after posting (`allow_on_submit: 0`). It is installed like the six facts and checked by the same install check, which refuses it when it is editable. Existing sites get it through a second line of the CMP-046 patch in `patches.txt` (` #rules-stamp`), which a migration cannot skip either. The engine adapter refuses a Blueprint step that names it (the `custom_uae_` prefix).
2. **What it holds.** Canonical JSON (sorted keys, no spaces, `stampVersion` 1): `source` (`repo` today), `packId`, `version`, `contentDigest`, `publishId` and `pinSeq` (all three null today), `packFileSha256` (the SHA-256 of the pack file's bytes, never called a content digest: a repo draft is edited in place), `rateCheck`, `rateFile {version, sha256, signed}` and `accountFile {state, version, sha256, signed}`.
3. **The words.** `rateCheck`: `checked` (a VAT rate other than 0 was compared with the file's rate), `checked_no_rate_on_invoice` (the file gave a rate, but the invoice has no VAT rate other than 0 to compare), `not_checked_rate_file_unsigned` (the pinned file was read, and it is not signed), `pack_unreadable`, `rate_file_unusable` (the file is missing, changed, refused or wrongly referenced, signed pin or not) or `no_rate_in_force`. The word comes from the read itself, never from the pin alone. `accountFile.state`: `read`, `not_read` (not needed in this call), `not_found`, `unreadable` or `changed_during_check`. A version shows only when the bytes are the pinned file. `signed` is true only when those bytes say reviewed and the pin says signed.
4. **The same read.** The read functions put the identity of the bytes they read into one record made for that posting call (`seen`). `rules_stamp.build` turns it into JSON and reads no file. The pack is read once per process and cached; the stamp names the bytes of that cached read, which is what the check used.
5. **Who writes it.** Only posting writes it, and every posting overwrites it. A draft save empties it. So does posting a credit or debit note or an invoice of a company outside the UAE: no check runs there. A cancel puts back the stored stamp (a `before_cancel` hook), because the engine saves a cancel without checking locked fields. A refused posting saves nothing.
6. **The one new refusal.** Posting is refused when the stamp cannot be written: a site without the field (`uae_invoice_facts_not_installed`), or a stamp that cannot be built from what was seen (`uae_rules_stamp_not_written`). Every other answer of posting and print is unchanged.
7. **Nothing else in it.** No path, file name, sign-off, staff name or secret. Every value is checked against a fixed form, and a stamp over 1,024 characters or holding `<` or `>` is refused, never cut.

## What it does not prove
- It names files by SHA-256 only. Proof needs those bytes: the repo files are found by SHA in git history, and a pin's bytes in the pack store (`PackFiles.files` also returns withdrawn versions).
- It does not name the company's registry pin, and it does not compare the read pack with that pin. That waits for CMP-044 and the new row.
- It does not say which rate period was used. The rate file and the account file each hold all their periods. The invoice's own date of supply picks the period, and that date is stored on the invoice.
- Not proved on a real bench: that a value set in `before_submit` reaches the database unchanged (read in the engine source, 15.131.0: no reload between `before_submit` and `db_update`, and HTML cleaning skips text without `<` or `>`); that an update after posting cannot change it (the engine refuses a change to a field with `allow_on_submit: 0`); that a cancel keeps it. A direct database write is not stopped. Neither is a later change of the field's settings through the screen, which the install check sees only when the patch runs.

## Consequences
- Proof starts with the first posted UAE invoice. While the files are unsigned, the stamp says plainly that the rate was not checked: `not_checked_rate_file_unsigned` where the pinned file is read, `rate_file_unusable` on an installed engine, which today does not find the file at all (`uae-tax-invoice.md`, "On the engine").
- The same hole stays for the six facts: a cancel saves the caller's values for them too. It was there before this change (pre-existing) and is not fixed here.
- Notes, Saudi, Egypt and Qatar invoices, purchase invoices, payments with advance VAT, journal entries with tax and payroll runs get no stamp until the new row. So does the switch to the registry pin.
- A later stamp version adds keys under a new `stampVersion`. A reader must refuse a version it does not know.
