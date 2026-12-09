"""Personal data in AI and search (OPR-026, ADR-0076 items 8 and 11). Import the submodules directly:
`privacy.fields` (field-level filter on tool results), `privacy.mask` (identifier masking), `privacy.gate` (the
model-call gate: market check and masking). Kept import-free so the runtime can import `privacy.fields` without a
cycle."""
