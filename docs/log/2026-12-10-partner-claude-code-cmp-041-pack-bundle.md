# Session log: cmp-041-pack-bundle

Date: 2026-12-10
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-041

## Summary
The country pack directory loader now reads each file of the chosen pack version once into an immutable in-memory bundle (ADR-0071 1.1, 1.2), and the go-live gate, certification and evidence checks read only that bundle; every existing message, refusal class and test is unchanged.

## Files touched
- components/compliance/country_pack/bundle.py (new): `read_file_once` (one `os.open` with no-follow, non-blocking and close-on-exec flags, then a regular-file check on the open descriptor), `PackBundle` (frozen; exact bytes in a read-only map; absent and unreadable files recorded, never raised; `parse` gives a fresh `loads_strict` result each call; text decoded exactly as `Path.read_text` did) and `read_bundle` over the closed set `pack.json`, `manifest.json`, `evidence.json`, `strings.json`.
- components/compliance/country_pack/loader.py: the unpinned candidate scan keeps the bytes it reads (line 327), so the chosen `pack.json` is not read twice; one bundle per load (line 341); `_check_go_live` takes the bundle (line 253, call at 359).
- components/compliance/country_pack/certification.py: `_read_record` parses from the bundle with the same three messages (line 68); new `bundle_certification_refusals(pack, bundle)` (line 235); `certification_refusals(pack, directory)` kept as a wrapper for direct callers (line 230); a present `strings.json` is parsed strictly in production and a bad one refuses as `strings.json: malformed JSON (...)` (line 325), the one new refusal.
- components/compliance/country_pack/tests/test_pack_bundle.py (new, 10 tests): opens counted by an audit hook (one open per file, pinned, unpinned and test-pack paths; none after the bundle is built); a file fixed or broken after the read changes no verdict; bundle immutability; missing companions refuse in production only; extra files never read and change no verdict; symlinked or FIFO companions refuse in production, symlinked `pack.json` fails closed everywhere; strict `strings.json`; directory wrapper equals the bundle check.

## Tests and checks
- Country pack suite: 218 tests OK (208 before, all unchanged, plus 10 new). Company calendar suite: 83 tests OK (read-only check; it loads packs through the loader).
- Mutation check: with the gate re-reading the directory instead of the bundle, 6 of the 10 new tests fail.
- `scripts/check_repo_hygiene.py` OK; `scripts/check_docs.py` 0 errors (1 pre-existing warning in an old log); `scripts/check_lanes.py --base addc90e4` OK.

## Decisions
- No ADR. Readings recorded as open points for the PR: trusted repo data (component contract, `scripts/lanes.json`, other components' manifests, the product-choice list, `pack.schema.json`) is still read from the repo during the gate; only pack-version files come from the bundle. Extra files did not refuse before and still do not (`file_set_invalid` is CMP-042's). The 1 MiB per-file limit of ADR-0071 1.1 is not added (a new refusal; CMP-042). ADR-0071 is still Proposed; its "no code until this ADR is reviewed" clause is read as met by the reviews on #344.
- Behaviour changes, both fail closed: a symlinked or non-regular pack file is no longer read (a symlinked `pack.json` raises `OSError` as an unreadable one always did; on an unpinned load without test packs, a symlinked `pack.json` in any candidate version folder now fails the whole load; a symlinked companion gives the existing "missing, unreadable or malformed JSON" refusal in production); a malformed `strings.json` refuses in production.
- The dotted-key defect in `loader.py` (separate founder card) is left exactly as it was.

## Advisor
Two advisor calls (before the approach, before done). Model claude-opus-5-5, reasoning effort setting 15.

## Tokens or cost
Unknown.

## Next step
CMP-042 (signed record verifier) builds on `PackBundle`; RULES 42 security review of this change.
