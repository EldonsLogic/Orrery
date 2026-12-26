# Provenance: public suffix list (DSC-026, ADR-0163)

| Item | Value |
|---|---|
| What | `public_suffix_list.dat`, the endings under which people register domains (`com`, `com.sa`, `co.uk`), kept by volunteers for Mozilla |
| Source | https://publicsuffix.org/list/public_suffix_list.dat, the only address its authors support |
| Accessed | 2026-12-25 |
| Version | `2026-12-23_14-22-00_UTC`, commit `fb7b2f6c14cfb03225337305b59adbc9a0fadc1e` of https://github.com/publicsuffix/list; compared with the file at that commit: equal but for the three added lines with version and commit |
| SHA-256 | `1e517643606d13f3eff2f0b10e76e2617a257784f0737cd1e75e11134b6b52c7` |
| Licence | MPL-2.0; text in `LICENSE-MPL-2.0.txt` (the `LICENSE` file of that commit, accessed 2026-12-25) |
| Kept | The whole file, byte for byte, both parts (the ICANN endings and the private ones such as `sa.com`). |
| Removed or changed | Nothing. The names and addresses in its comments are those its authors publish there. |
| Used by | `../registered_domain.py` (loader, pinned hash) |

## Rules
- **Never edit the file.** MPL-2.0 covers this file only: our own code around it keeps its own licence, and a changed copy would have to be published under MPL-2.0.
- The loader refuses to work with a file that is missing or differs from the pinned hash. There is no smaller list to fall back to.

## How to renew it
1. Download the file from the source above and compare it with `public_suffix_list.dat` at the commit it names.
2. Replace the file and, if it changed, the licence text. Change `LIST_SHA256` in `../registered_domain.py` and the version, commit, date and hash in the table above, in one reviewed pull request.
3. Run `python3 -m pytest connectors/email/tests/test_registered_domain.py`. Read the changes to `sa`, `ae`, `eg` and `qa`.
4. Compare the registered domain of every stored sender domain under the old and the new copy. Two cases: (a) the registered domain moves: invoices go on, and the company's campaigns from its names there wait 24 hours from the check that moves the name. The code at the old place counts, and the next check shows the company the record to add at the new place (`move_code`). It stops counting when another company proves the name at the new place. (b) The new copy no longer takes the name (it became an ending, or its ending is gone): the name fails at its next check and its mail stops. Agree on another name with that company before the release.

When: before a real email provider is connected, with every release that touches this connector, and at once when a company's real domain is refused as an unknown ending. An old copy is safe but strict: a new ending is refused, and companies under a new shared ending cannot prove their domain until the list is renewed.
