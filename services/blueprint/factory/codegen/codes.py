"""Stable reason codes for drafting tests and translations (BPL-017). Never renumber; add at the end.
Retired, because the shared gate in `drafting.py` answers with its own code now: FGN-004 (FDR-005), FGN-005 (FDR-005,
FDR-006), FGN-010 (FDR-013), FGN-012 (FDR-001, FDR-015), FGN-013 (FDR-009). Never use those numbers again."""
BAD_DRAFT = "FGN-001"         # the approved draft does not have the shape this step can build from
FORBIDDEN_SCOPE = "FGN-002"   # ledger, tax, e-invoicing, payroll, audit or access scope: human-built path only, no model call
NOT_PLAIN = "FGN-003"         # the approved draft is not provably plain
MALFORMED_OUTPUT = "FGN-006"  # the reply is not the closed file-set shape (never repaired)
BAD_PATH = "FGN-007"          # a file outside the allow-list, a duplicate, or an unsafe path
HOSTILE_OUTPUT = "FGN-008"    # control or bidi characters, an injection phrase, personal data or a secret in a file
FORBIDDEN_OUTPUT = "FGN-009"  # generated text reaches ledger, tax, e-invoicing, payroll, audit or access scope
INCOMPLETE = "FGN-011"        # a declared test file or the translations are missing from the reply
BAD_IDENTIFIER = "FGN-014"    # an identifier in the approved draft is not plain (free text would reach the model prompt)
