# Session log: cmp-046-uae-vat-rate

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, coordinator 249), with an advisor
Plan IDs: CMP-046

## Summary
CMP-046 slice 3a: the one UAE VAT file and its reader. The AE pack's `tax.taxCodesRef` now names it, as both founders chose on 2026-12-24 (Q-945, option C). The pack holds no rate (Q-657). No print or posting code reads the file yet (slice 3b), so behaviour does not change.

## Files touched
- `apps/engine/compliance/uae/vat_treatments.json` (new): status draft, no sign-offs. One standard rate, `"0.05"` as text, valid from 2018-01-01 with no end.
  - Source: Decree-Law No. 8 of 2017, Art. 3 (p. 8) and Art. 85 (p. 40), English MoF consolidation at https://tax.gov.ae/Datafolder/Files/Legislation/2025/Federal%20Decree-Law%20No.%208%20of%202017%20and%20amendments%20-%20publishing%2028%2011%202025.pdf (SHA-256 `264ef500...f120`, accessed 2026-12-24).
  - The Arabic text was not read: one search found no link to its file.
- `print_formats/uae_vat_rates.py` (new, standard library only):
  - a closed list of allowed files, matched exactly;
  - strict reading: duplicate keys, unknown fields, any JSON number and overlapping periods are refused;
  - the rate is chosen by the date of supply;
  - a rate is usable only when the file is reviewed and both the accountant and the lawyer have signed;
  - a missing file, or a symlink out of its folder, is refused.
- AE pack 0.1.0, edited in place (it is `tested`, was never released and has no release checklist):
  - `taxCodesRef` names the file;
  - the evidence claim and its source are updated;
  - its pending reference is removed, and the `vat_treatments_component` blocker is kept;
  - the notes and the manifest description are updated.
- Tests: new `test_cmp_046_vat_rate_file.py`, and an AE reference test in `test_pack_sa_ae.py`. `tests.yml` names the new file.

## Decisions
- No founder decision was taken. The choices made here are listed in the coordinator's result.

## Tokens or cost
Unknown.

## Next step
- Slice 3b: the print and posting compare the posted rate with the file's rate.
- Ship the file to the engine (an infra mount or the package).
- Accountant and lawyer sign-off.

## Fix round 1
Builder Claude Opus 5.5 (coordinator 252) worked through review round 1 of PR #975 (reviewer Claude Sonnet 5.5). Each fix has a test that fails without it.
- **Medium, half-signed file.** A file marked `reviewed` with its treatment still `unreviewed` is refused. The test helper now signs the treatment too, and one test keeps a copy half-signed.
- **Medium, free-text sign-offs.**
  - A sign-off date or an `accessed` date after today is refused. Today comes from one replaceable clock, `_today()`, or is passed in.
  - The file's version and SHA-256 are pinned in `uae_vat_rates.py` (`PINNED_FILES`), and a file that differs from the pin gives no rate.
  - The pin sits in the reader because it is the smallest place: signing changes the file's bytes, so the same PR must change the pin, in front of the same reviewers. It needs no pack schema change.
  - The draft still gives no rate.
- **Low, the label.** The file's rate is now `UNVERIFIED`, because the English text calls itself not an official translation and the Arabic was not read. The reader refuses that label.
- **Low, the date of supply.** A `datetime`, a text or any other value that is not a `date` gives `uae_standard_rate_unavailable`, not a `TypeError`.
- **Low, `blockedBy`.** `evidence.json` now names two conditions, both from the partner's answers of 2026-12-24:
  - the VAT row: the accountant names the VAT account and the code reads the VAT from it (not built yet);
  - release: the file is on the engine and reviewed.
- Tests: `test_cmp_046_vat_rate_file.py` (22 tests) and `test_pack_sa_ae.py` (23 tests) pass. Eight deliberate breaks of the new rules were each caught by a named test (listed in the PR text).
