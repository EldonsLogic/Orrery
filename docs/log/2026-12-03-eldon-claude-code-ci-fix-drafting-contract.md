# Session log: ci-fix-drafting-contract

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-017

## Summary
Main's Tests run fails: after PLT-026 (contract 0.3.0) the BPL-017 drafter sent contract_version 0.2.1 and no token_id for a user actor, so every draft was refused. Drafter now sends 0.3.0 and the caller token_id; test principal carries token_id.

## Files touched
- services/blueprint/factory/drafting.py: contract_version 0.3.0, token_id in caller
- services/blueprint/tests/factory/test_drafting.py: principal token_id

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
What the next session should pick up, with plan IDs.
