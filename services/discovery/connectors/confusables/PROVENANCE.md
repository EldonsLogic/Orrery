# Provenance: Unicode confusables data (DSC-020, Q-93)

| Item | Value |
|---|---|
| What | `confusables.txt`, the data file of UTS #39 (Unicode Security Mechanisms) |
| Source | https://www.unicode.org/Public/security/latest/confusables.txt |
| Accessed | 2026-12-03 |
| Unicode version | 18.0.0 (file header date 2026-08-06) |
| SHA-256 | `6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92` |
| Licence | Unicode License V3, which covers data files; text in `LICENSE-UNICODE.txt` (fetched from https://www.unicode.org/license.txt, accessed 2026-12-03) |
| Kept | The whole file, byte for byte. |
| Removed or changed | Nothing. |
| Used by | `../confusables.py` (loader, pinned hash) and `../sanitise.py` (`skeleton`, `script_flags`) |

## Rules
- The loader refuses to run (coded `CON-020` missing, `CON-021` hash mismatch, `CON-022` malformed or wrong version) rather than fall back to a smaller table.
- To update: replace `confusables.txt` and `LICENSE-UNICODE.txt`, then change the hash and version in `../confusables.py`, this file and `tests/connectors/test_confusables.py` in one reviewed change.
- The data is used for detection only (flagging look-alike names and domains). Display text is never rewritten with it.
