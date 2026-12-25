# Session log: dsc-026-sender-domain

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: DSC-026

## Summary
A company can name its own sender domain. A pinned public suffix list says which domain is the registered one, a code of the company at that domain proves it, and one company has each name (`EML-019`). Draft PR #1070, Tier 3, stacked on #1051.

## Files touched
- `connectors/email/email_connector/suffix_list/`: the public suffix list, unchanged, with its MPL-2.0 text and `PROVENANCE.md`; rows in `docs/legal/licence-register.md` and `NOTICE.md`; `.pre-commit-config.yaml` leaves the folder byte for byte, as it does for the look-alike list.
- `connectors/email/email_connector/registered_domain.py`, `sender_domain.py`, `sender_domain_labels.json` (English and Arabic), `memory_store.py` (`settle_domain`, `domain_codes`), two test files, `README.md`.
- `contracts/connector-email.md` and `.schema.json` 0.3.0, `contracts/README.md`, one contract test.
- `docs/decisions/ADR-0163-sender-domain-proved-at-the-registered-domain.md` (Proposed), the index, `docs/open-questions.md` (Q-976), `docs/PLAN.md`.

## Decisions
- ADR-0163, Proposed, pending on both sides. Q-976 has three points for the founders; the code does the stricter thing until they are answered.
- The list is a pinned file, not a package: no new dependency, and a renewal is a reviewed change.
- No DNS is read in this slice. The row asks for the DNS checks, so they stand behind a port with a fake.

## Test runs
- 1,613 connector tests and 1,377 contract tests passed on this machine, each with only the packages that its GitHub step installs.
- At `7c4dfcaf6` the connector step on GitHub was red: the new test file imported `jsonschema`, which that step does not install and this machine had. The connector tests now check the fields without it, and a contract test holds the records the connector writes to the whole schema.
- 67 guards were taken out of a copy one at a time, from a green start; each turned a test red. A first run showed four that did not: two got a test case, one a test, and one branch was not needed and is gone.
- The expected results for the list are the public tests of its authors at the pinned commit, plus the endings of our four countries.
- `check_contracts.py`, `check_docs.py`, repo hygiene, secret scan, plan independence and licences: OK.

## Tokens or cost
Unknown.

## Next step
DSC-026: the real DNS reader of a sender domain and the job that repeats its check, or connect staging (`EML-011`, `EML-015`). The full list is "Not yet built" in `connectors/email/README.md`.
