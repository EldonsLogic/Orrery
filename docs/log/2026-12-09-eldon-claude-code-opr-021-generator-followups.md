# Session log: opr-021-generator-followups

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5 (coordinator-launched agent)
Plan IDs: OPR-021

## Summary
Next code slice of OPR-021 (Tier 3), stacked on #634 (OPR-028): Q-140 (signed stored tool sets, verified on every load, plus the generate.py split below 500 lines), Q-105 (resolved component version from the compiled artifact, null without it) and Q-108 (confirmations pinned by tests; the old fixture guard defect is gone). The row stays `doing`.

## Files touched
- services/operate/toolapi/generate.py: split (pure move) into gen_util.py, gen_transitions.py, gen_platform.py (585 to 391 lines); `compiled` argument (Q-105)
- services/operate/toolapi/provenance.py: new; compiled-artifact component resolution and the checker's source check (TAPI-COMPILED-001/002, TAPI-SOURCE-001/002)
- services/operate/toolapi/check.py: `compiled` argument; source check; docstrings point to ADR-0116
- services/operate/toolapi/__main__.py: `--compiled`
- services/operate/toolapi/signing.py: new; `sign_set`, `load_signed_set` through key-service ports (TAPI-SIG-001 to 007; 006 refuses an older revision, 007 a set that is not the tenant's live set digest)
- services/operate/tests/toolapi/test_compiled_source.py, test_signed_set.py, test_q108_confirmations.py: new
- docs/decisions/ADR-0116-signed-stored-tool-sets.md (Proposed), docs/decisions/INDEX.md

## Decisions
- ADR-0116 (Proposed): stored tool set as a detached signed record over a domain string and a header binding tenant, key id, revision and a digest of the whole set; trusted key ids from reviewed configuration; the loader also takes the tenant's live revision so an older signed record put back is refused (TAPI-SIG-006, advisor finding before push).
- Known limit: the checker's source check proves agreement with the compiled artifact it is given, not that it is the one the set was built from (the set records no artifact digest).
- Q-104 (split R4 transitions into own tools) not built here: it changes the tool shape that `contracts/tool-api.md` section 3 fixes (one `<entity>.transition` tool) and its consumers in `evals/`, `services/operate/runtime/` and `services/blueprint/`, all outside this slice's paths. The current max-risk rule stays (fail closed, as Q-104 allows).

## Tokens or cost
Unknown.

## Next step
OPR-021 still open: Q-104 (contract change first), Q-157/Q-162 (generator wired into publish and apply, needs OPR-004), Q-613 (durable dedupe store), Q-557 (2-decimal quantity input, partner to confirm, with ERP-041), the key service adapter and trusted key list for ADR-0116 (SEC-026), and a `contracts/tool-api.md` note for signed sets and `compiled`.
