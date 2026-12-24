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
