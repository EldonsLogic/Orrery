# ADR-0100: Business-operations 0.2.0 refuses every default-ignorable code point in untrusted text

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review and the partner's review on the DSC-031 PR)

## Context
Business-operations 0.1.0 ([ADR-0089](ADR-0089-business-operations-contract.md), DSC-027) refuses control, bidi and format characters and the Tags block in untrusted bank, provider and operator text. Review N2 on PR #513 found that other invisible code points still pass: variation selectors (U+FE00 to U+FE0F, U+E0100 to U+E01EF), U+034F and the Hangul fillers U+115F, U+1160, U+3164 and U+FFA0. They can hide text from a reviewer or split one reference into two spellings. The partner accepted deferring the fix to plan row DSC-031 on 2026-12-06. Changing a pattern is a minor version (contract section 4.1).

## Decision
1. Untrusted text refuses every code point with the Unicode Default_Ignorable_Code_Point property, pinned to Unicode 18.0.0 `DerivedCoreProperties.txt` (https://www.unicode.org/Public/18.0.0/ucd/DerivedCoreProperties.txt, accessed 2026-12-07), assigned or not, with no exception. UNVERIFIED until a pilot bank feed is checked: no bank or operator text needs one (a soft hyphen U+00AD in a bank export or U+FE0F after an emoji in an operator note is plausible). Arabic text needs none beyond what was already refused (ZWJ and ZWNJ were refused in 0.1.0).
2. The schema pattern refuses the ones in the Basic Multilingual Plane. The engine side refuses all of them and is the only refusal for U+1BCA0 to U+1BCA3, U+1D173 to U+1D17A and U+E0000 to U+E0FFF: a JSON Schema pattern without the `u` flag sees UTF-16 code units, so a supplementary range is not portable across validators.
3. The contract becomes 0.2.0; callers on 0.1.0 get `unsupported_contract_version`. New vector BO-C-050, eight invalid examples and a test over every code point in the pinned table.

## Alternatives rejected
- Read the property from the runtime's Unicode tables: Python has no such property, and the Unicode version moves with the interpreter.
- Surrogate-pair ranges in the schema pattern: Python's `re` and ECMA-262 without `u` read them differently, so one schema would accept in one validator and refuse in another.
- A patch version: the contract says a pattern change is at least a minor.

## Consequences
Every caller moves to 0.2.0 together; there are no callers in production yet. A statement or note carrying one is refused whole (`invalid_request`, not retryable); whether a connector removes and records such characters before the call is for the connector contract to decide. The format (Cf) category the engine side checks is read at Unicode 18.0.0 too, not from the runtime's tables. A later Unicode version that adds default-ignorable or format (Cf) code points needs a minor version that updates the pinned table. BPL-084 in the same PR adds a test only; its contract text and decision are [ADR-0098](ADR-0098-production-eligibility-precondition-for-go-live.md).

## Supersedes
None (extends ADR-0089 decision item on untrusted text).
