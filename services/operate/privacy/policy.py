"""Reviewed data for personal data in AI and search (OPR-026, ADR-0076 items 8 and 11). Data only, no behaviour.

Changing anything here is a Tier 3 change with a security review and test updates. Lists only ever widen what is
excluded; nothing here grants access (the Blueprint roles do that)."""
from __future__ import annotations

from types import MappingProxyType

# Field classes left out of search results and AI context. There is no opt-in in this version (no trusted source for
# one yet). `bank_details` reuses the Tool API class (toolapi/policy.py); contact details are kept, but their
# identifier values are masked before a model call (mask.py). These lists differ in purpose from the Tool API's
# ledger lists (toolapi/policy.py), which decide risk, not visibility; only the tokeniser is shared.
EXCLUDED_BY_DEFAULT = ("salary", "identity_document", "bank_details")

FIELD_TOKENS = MappingProxyType({
    "salary": frozenset({"salary", "salaries", "wage", "wages", "payroll", "payslip", "payslips", "allowance",
                         "allowances", "gratuity", "deduction", "deductions", "compensation", "remuneration",
                         "overtime", "bonus", "eosb", "gosi"}),
    "identity_document": frozenset({"iqama", "passport", "nid", "ssn", "qid", "visa", "eid", "emiratesid",
                                    "nationalid", "residency", "residence", "birth", "dob"}),
})
FIELD_PHRASES = MappingProxyType({
    "salary": frozenset({("basic", "pay"), ("net", "pay"), ("gross", "pay"), ("pay", "rate"), ("end", "service"),
                         ("social", "insurance")}),
    "identity_document": frozenset({("national", "id"), ("national", "number"), ("emirates", "id"), ("id", "number"),
                                    ("id", "no"), ("civil", "id"), ("labour", "card"), ("labor", "card"),
                                    ("work", "permit"), ("id", "card"), ("id", "expiry")}),
})

# Whole entities (document types) left out: salary, identity and payroll documents. An entity whose id holds one of
# these tokens or phrases is a document of that class; its tool results never reach the model.
ENTITY_TOKENS = MappingProxyType({
    "payroll_document": frozenset({"payroll", "payslip", "payslips", "salary", "salaries", "wage", "wages",
                                   "gratuity", "wps"}),
    "identity_document": frozenset({"iqama", "passport", "visa", "nid", "qid", "residency"}),
})
ENTITY_PHRASES = MappingProxyType({
    "payroll_document": frozenset({("salary", "slip"), ("salary", "structure"), ("pay", "slip"), ("pay", "run")}),
    "identity_document": frozenset({("employee", "document"), ("employee", "documents"), ("identity", "document"),
                                    ("id", "document"), ("emirates", "id"), ("national", "id")}),
})
EXCLUDED_ENTITY_CLASSES = ("payroll_document", "identity_document")

# AI on tenant data per market (ADR-0076 item 11). The gateway's region policy (partner's lane, model-call contract
# `region_policy_refused`) is the control on where a call goes; this is the Operate side, which fails closed first.
# The market comes from the host's resolver keyed on the verified tenant id, never from the request or the model; an
# unknown or missing market refuses. A market in GATED_MARKETS gets no model call at all until an approval is
# recorded here as a reviewed constant citing it (a PDPC transfer licence, or an approved in-region model route;
# LEG-003). Empty means none approved. This is defence in depth: the partner's gateway region policy stays the control.
KNOWN_MARKETS = frozenset({"EG", "QA", "SA", "AE"})
GATED_MARKETS = frozenset({"EG"})
MARKET_APPROVALS: MappingProxyType = MappingProxyType({})
