"""Stable reason codes for AI code drafting (BPL-017). Never renumber; add at the end."""
NOT_APPROVED = "FGN-001"      # the request is not a sealed, human-approved record (or its draft no longer holds up)
FORBIDDEN_SCOPE = "FGN-002"   # ledger, tax, e-invoicing, payroll or audit scope: human-built path only, no model call
NOT_PLAIN = "FGN-003"         # the approved draft is not provably plain (and has no human attestation)
MODEL_REFUSED = "FGN-004"     # the model-call contract returned a refusal; nothing was written
MODEL_FAILED = "FGN-005"      # the model port raised, or returned something that is not a contract reply
MALFORMED_OUTPUT = "FGN-006"  # the reply is not the closed file-set shape (never repaired)
BAD_PATH = "FGN-007"          # a file outside the allow-list, a duplicate, or an unsafe path
HOSTILE_OUTPUT = "FGN-008"    # control or bidi characters, an injection phrase, personal data or a secret in a file
FORBIDDEN_OUTPUT = "FGN-009"  # generated text reaches ledger, tax, e-invoicing, payroll or audit scope
ANALYSIS_BLOCK = "FGN-010"    # static analysis (SEC-010) found a high-severity issue in the generated files
INCOMPLETE = "FGN-011"        # a declared test file or the translations are missing from the reply
BAD_CALLER = "FGN-012"        # caller identity or sink is malformed
WRITE_FAILED = "FGN-013"      # the output folder is unusable (exists, parent missing) or the candidate could not be written
BAD_IDENTIFIER = "FGN-014"    # an identifier in the approved draft is not plain (free text would reach the model prompt)

REFUSED, DRAFTED = "refused", "drafted"
