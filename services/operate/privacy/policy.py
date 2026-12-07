"""Reviewed data for personal data in AI and search (OPR-026, ADR-0076 items 8 and 11). Data only, no behaviour.

Changing anything here is a Tier 3 change with a security review and test updates. Lists only ever widen what is
excluded; nothing here grants access (the Blueprint roles do that)."""
from __future__ import annotations

from types import MappingProxyType

# Field classes left out of search results and AI context. There is no opt-in in this version (no trusted source for
# one yet). `bank_details` and `access` (passwords, keys, privileges) reuse the Tool API classes (toolapi/policy.py);
# contact details are kept, but their
# identifier values are masked before a model call (mask.py). These lists differ in purpose from the Tool API's
# ledger lists (toolapi/policy.py), which decide risk, not visibility; only the tokeniser is shared.
EXCLUDED_BY_DEFAULT = ("salary", "identity_document", "bank_details", "access")

# Field names are split into words (toolapi.classify.tokens). A field is in a class when one of its words is in the
# class's word set or a run of its words is one of the class's phrases (any length, in order). The ALWAYS lists apply
# to every entity. The HR_ONLY lists hold words that are ordinary business words elsewhere (`tax_deduction`,
# `eid_holiday`, `visa_card`, `residence_country`, `bonus_points`) and apply only when the tool's entity is an HR
# entity (HR_ENTITY_TOKENS) or unknown (tools with no entity: fail closed).
FIELD_TOKENS = MappingProxyType({
    "salary": frozenset({"salary", "salaries", "wage", "wages", "payroll", "payslip", "payslips", "gratuity", "eosb",
                         "ctc", "gosi"}),
    "identity_document": frozenset({"iqama", "passport", "nid", "ssn", "qid", "emiratesid", "nationalid", "dob",
                                    "birthdate", "identity", "nationality"}),
    # credentials the Tool API's `access` word list does not hold
    "access": frozenset({"token", "tokens", "otp", "pin", "passwd", "pwd", "passphrase"}),
})
FIELD_PHRASES = MappingProxyType({
    "salary": frozenset({("basic", "pay"), ("net", "pay"), ("gross", "pay"), ("end", "of", "service"),
                         ("end", "service")}),
    "identity_document": frozenset({("national", "id"), ("national", "number"), ("emirates", "id"), ("civil", "id"),
                                    ("labour", "card"), ("labor", "card"), ("work", "permit"),
                                    ("date", "of", "birth")}),
    "access": frozenset({("private", "key"), ("signing", "key")}),
})
HR_ONLY_FIELD_TOKENS = MappingProxyType({
    "salary": frozenset({"allowance", "allowances", "deduction", "deductions", "bonus", "bonuses", "overtime",
                         "compensation", "remuneration", "commission", "commissions"}),
    "identity_document": frozenset({"visa", "eid", "residence", "residency", "birth"}),
})
HR_ONLY_FIELD_PHRASES = MappingProxyType({
    "salary": frozenset({("pay", "rate"), ("social", "insurance")}),
    "identity_document": frozenset({("id", "number"), ("id", "no"), ("id", "card"), ("id", "expiry")}),
})
HR_ENTITY_TOKENS = frozenset({"employee", "employees", "staff", "hr", "personnel", "applicant", "applicants",
                              "dependent", "dependents"})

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

# Tools with no entity that may take the key-only filter (fields.filter_result). Any other tool without an entity,
# or a definition with no `entity` key at all, is withheld.
ENTITYLESS_TOOLS = frozenset({"metric.query", "report.run", "approval.list_mine"})

# Document-number prefixes whose digits are kept by mask.py (`ACC-SINV-2026-00012`, `SO10420001`): the letters
# directly before the digits. Taken from the ids in this repo's fixtures and the engine's default naming series
# (UNVERIFIED against a live site). Any other prefix is masked (passports, IDs, prefixed phones).
DOC_PREFIXES = frozenset({"INV", "SINV", "PINV", "RET", "CN", "SO", "PO", "ORD", "QTN", "SQTN", "DN", "PRE", "JV",
                          "PAY", "MR", "RFQ", "STE"})

# AI on tenant data per market (ADR-0076 item 11). The gateway's region policy (partner's lane, model-call contract
# `region_policy_refused`) is the control on where a call goes; this is the Operate side, which fails closed first.
# The market comes from the host's resolver keyed on the verified tenant id, never from the request or the model; an
# unknown or missing market refuses. A market in GATED_MARKETS gets no model call at all until an approval is
# recorded here as a reviewed constant citing it (a PDPC transfer licence, UNVERIFIED as the required instrument, or
# an approved in-region model route; LEG-003). Empty means none approved. This is defence in depth: the partner's
# gateway region policy stays the control.
KNOWN_MARKETS = frozenset({"EG", "QA", "SA", "AE"})
GATED_MARKETS = frozenset({"EG"})
MARKET_APPROVALS: MappingProxyType = MappingProxyType({})
