"""The one definition of gap-report requirement kinds (BPL-075).

The gap analysis report is the contract between gap analysis (DSC-006, DSC-020), the quote (DSC-008), the owner approval
screen (DSC-009) and the component request pipeline (BPL-016). Each of them reads its kinds from here and defines no list
of its own (a test enforces this), so adding a kind here changes all four at once.

`RIGID_KINDS` are the statutory areas (RULES 21, 30): never priced as configurable, never drafted by the model, and a
`partial` one blocks production. Changing either set changes the gap-analysis contract: it needs an ADR and a security
review (Tier 3). This module has no imports so that services outside discovery can load it by path.
"""

# Report order (requirements sort by it). `vat`, `payroll`, `wps`, `integration` and `platform` come from DSC-020 (Q-340).
KINDS = ("compliance", "component", "entity", "workflow", "report", "vat", "payroll", "wps", "integration", "platform")
RIGID_KINDS = frozenset({"compliance", "vat", "payroll", "wps"})

if not RIGID_KINDS <= set(KINDS) or len(set(KINDS)) != len(KINDS):   # fail at import, also under -O
    raise ImportError("gap kinds: RIGID_KINDS must be a subset of KINDS and KINDS must not repeat")
