"""
Change engine Two-Axis Policy Compiler, Protected Invariant Registry & Phase 1 Additive Field Validator
Implements ADR-001 (Rev 2.3) Section 5 & Section 5.1:
- Axis 1 (Storage Impact): METADATA_ONLY, ONLINE_ADDITIVE_DDL, DATA_SEMANTIC, DESTRUCTIVE_DDL
- Axis 2 (Governance Tier):
  * TIER_0_IMMUTABLE_INVARIANT: Protected ERP invariants (parent + child DocTypes)
  * TIER_1_GOVERNED_POLICY: engine-created approval thresholds/policies (tightened or relaxed with authority)
  * TIER_2_ORDINARY_CONFIG: Safe optional fields and low-impact presentation changes
- Phase 1 Additive Restrictions (§5.1):
  * One new physical field per deployment unit; nullable, non-unique, no index creation,
    no `allow_on_submit` or `is_virtual`.
  * Candidate subset: `Data`, `Check`, `Int`, `Float`, `Date`, `Datetime`, `Select`, `Link`.
  * Validates `Select` choices (duplicates, defaults) and `Link` target resolution.
"""

import re
import unicodedata
from typing import Dict, Any, Iterable, Optional, Set


class ZoneSafetyViolation(Exception):
    """Raised when an AI proposal violates compiler, storage-impact, invariant, or authority rules."""
    pass


TIER_1_GOVERNANCE_ROLES: Set[str] = {
    "System Manager",
    "Finance Director",
    "Operations Director",
}

ZONE_2_LOCKED_DOCTYPES: Set[str] = {
    "GL Entry",
    "Payment Ledger Entry",
    "Journal Entry",
    "Journal Entry Account",
    "Fiscal Year",
    "Period Closing Voucher",
    "Chart of Accounts",
    "Account",
    "Mode of Payment",
    "Tax Rule",
    "Tax Category",
    "Sales Taxes and Charges Template",
    "Purchase Taxes and Charges Template",
    "Sales Taxes and Charges",
    "Purchase Taxes and Charges",
    "Customer Credit Limit",
    "Payment Schedule",
    "Version",
    "Activity Log",
    "Audit Trail",
    "Change Engine Audit Log",
    "Change Engine Deployment",
    "Change Engine Field Provenance",
    "DocShare",
    "DocPerm",
    "Custom DocPerm",
    "User",
    "Role",
    "System Settings",
    "Change Engine Settings",
}


RESTRICTED_LINK_DOCTYPES: Set[str] = {
    "GL Entry",
    "Payment Ledger Entry",
    "Change Engine Audit Log",
}


def _strip_format_and_nfkc(name: str) -> str:
    nfkc = unicodedata.normalize("NFKC", name)
    return "".join(ch for ch in nfkc if unicodedata.category(ch) != "Cf")


def _has_control_char(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in text)


def _has_non_ascii_letter_or_mark(text: str) -> bool:
    return any(not ch.isascii() and unicodedata.category(ch)[:1] in ("L", "M") for ch in text)


def _normalize_doctype_name(name: str) -> str:
    return re.sub(r"\s+", " ", _strip_format_and_nfkc(name).strip()).casefold()


def _matches_doctype_set(name: Any, doctypes: Iterable[str]) -> bool:
    if not isinstance(name, str):
        return True
    cleaned = _strip_format_and_nfkc(name)
    if _has_control_char(cleaned) or _has_non_ascii_letter_or_mark(cleaned):
        return True
    key = re.sub(r"\s+", " ", cleaned.strip()).casefold()
    return any(key == _normalize_doctype_name(d) for d in doctypes)


def is_locked_doctype(name: Any, extra_locked: Optional[Iterable[str]] = None) -> bool:
    """Fail-closed Tier 0 locked-DocType check: NFKC, drop Cf, fail closed on Cc control characters
    and non-ASCII letters/marks, collapse whitespace and casefold both sides."""
    if _matches_doctype_set(name, ZONE_2_LOCKED_DOCTYPES):
        return True
    if extra_locked:
        return _matches_doctype_set(name, extra_locked)
    return False


def is_restricted_link_doctype(name: Any) -> bool:
    """Fail-closed direct-path restricted Link target check (ledger/audit tables only).

    Uses the same NFKC, Cf-stripping, Cc control-character and non-ASCII fail-closed, and
    whitespace/casefold matching as `is_locked_doctype`, scoped to `RESTRICTED_LINK_DOCTYPES`
    (kept at the three ledger/audit DocTypes by founder decision on PR #262, 2026-11-22, so
    ordinary links such as User keep working; the plan path stays stricter).
    """
    return _matches_doctype_set(name, RESTRICTED_LINK_DOCTYPES)

PROTECTED_STANDARD_FIELDS: Set[str] = {
    # Parent Financial & Tax Totals
    "total",
    "net_total",
    "grand_total",
    "base_total",
    "base_net_total",
    "base_grand_total",
    "rounded_total",
    "rounding_adjustment",
    "total_taxes_and_charges",
    "base_total_taxes_and_charges",
    "taxes",
    "taxes_and_charges",
    "item_tax_template",
    "additional_discount_percentage",
    "discount_amount",
    "apply_discount_on",

    # Child-Table Line-Item Pricing, Rate, Discount & Source Link Fields
    "rate",
    "amount",
    "base_rate",
    "base_amount",
    "net_rate",
    "net_amount",
    "price_list_rate",
    "margin_type",
    "margin_rate_or_amount",
    "rate_with_margin",
    "discount_percentage",
    "distributed_discount_amount",
    "item_tax_rate",
    "valuation_rate",
    "stock_qty",
    "conversion_factor",
    "sales_order",
    "so_detail",
    "delivery_note",
    "dn_detail",
    "prevdoc_docname",

    # Credit Limit & Accounting Controls
    "credit_limits",
    "credit_limit",
    "bypass_credit_limit_check",
    "is_frozen",
    "disabled",
    "debit_to",
    "credit_to",
    "cost_center",
    "party_account_currency",
    "conversion_rate",
    "plc_conversion_rate",

    # Document Lifecycle & Billing Invariants
    "docstatus",
    "status",
    "per_billed",
    "per_delivered",
    "billed_amt",
    "delivered_qty",
    "billing_status",
    "delivery_status",
    "amended_from",
}

RESERVED_FIELD_SUFFIXES: Set[str] = {
    "name",
    "owner",
    "creation",
    "modified",
    "modified_by",
    "docstatus",
    "idx",
    "parent",
    "parentfield",
    "parenttype",
}

# Phase 1 Explicitly Tested Simple FieldTypes (§5.1)
PHASE_1_ALLOWED_FIELDTYPES: Set[str] = {
    "Data",
    "Check",
    "Int",
    "Float",
    "Date",
    "Datetime",
    "Select",
    "Link",
}

VALID_FIELDNAME_RE = re.compile(r"^custom_[a-z][a-z0-9_]{1,50}$")

PROHIBITED_INTENTS: Set[str] = {
    "delete_doctype",
    "drop_table",
    "drop_column",
    "execute_raw_sql",
    "execute_server_script",
    "override_gl_posting",
    "delete_gl_entries",
    "modify_immutable_record",
}

PRESENTATION_ONLY_PROPERTIES: Set[str] = {
    "label",
    "description",
    "insert_after",
    "in_list_view",
    "in_standard_filter",
    "bold",
    "collapsible",
}

GOVERNED_SEMANTIC_PROPERTIES: Set[str] = {
    "default",
    "read_only",
    "reqd",
    "options",
    "hidden",
}

# Strict allowlist of field properties permitted via Property Setter mutations (§5)
ALLOWED_PROPERTY_SETTER_PROPERTIES: Set[str] = (
    PRESENTATION_ONLY_PROPERTIES | GOVERNED_SEMANTIC_PROPERTIES
)

ALLOWED_MUTATION_INTENTS: Set[str] = {
    "add_custom_fields",
    "set_property",
    "quarantine_custom_field",
    "update_field_property",
    "property_setter",
}

# Strict allowlist of keys accepted in add_custom_fields change items (§5.1)
ALLOWED_CUSTOM_FIELD_KEYS: Set[str] = {
    "fieldname",
    "label",
    "fieldtype",
    "options",
    "reqd",
    "read_only",
    "description",
    "insert_after",
    "default",
    "permlevel",
    "state_scoped_reqd",
    "unique",
    "search_index",
    "in_global_search",
    "is_virtual",
    "allow_on_submit",
    "hidden",
    "in_list_view",
    "in_standard_filter",
    "bold",
    "collapsible",
}

# Strict allowlist of keys accepted in set_property change items (§5)
ALLOWED_PROPERTY_CHANGE_KEYS: Set[str] = {
    "fieldname",
    "property",
    "property_name",
    "value",
    "property_type",
}

# Properties that execute or evaluate dynamic code / expressions (strictly prohibited by PRD-001 "no generated code" rule)
PROHIBITED_CODE_PROPERTIES: Set[str] = {
    "depends_on",
    "mandatory_depends_on",
    "read_only_depends_on",
    "collapsible_depends_on",
    "fetch_from",
    "fetch_if_empty",
    "client_script",
    "server_script",
    "options_script",
}

PROHIBITED_EXPRESSION_PATTERNS = re.compile(
    r"(^\s*eval\s*:|\beval\s*:|javascript\s*:|<\s*script\b)",
    re.IGNORECASE,
)


def is_flag_set(value: Any) -> bool:
    """Whether a check-box flag (`is_virtual`, `unique`, ...) is on, failing closed.

    The runtime stores any non-zero number as on (`2`, `"2"`, `"1.0"`, `True`), so only a value that reads as
    zero, or is empty, counts as off. A value that does not read as a number counts as on (SEC-021 round 8).
    """
    if value is None or value == "":
        return False
    if isinstance(value, bool):
        return value
    try:
        return int(float(str(value).strip())) != 0
    except (TypeError, ValueError, OverflowError):
        return True


def validate_mutation_safety(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validates a declarative proposal under ADR-001 Rev 2.3 (§5 & §5.1).
    """
    intent = payload.get("intent")
    target_doctype = payload.get("target_doctype")
    changes = payload.get("changes", [])
    user_roles: Set[str] = set(payload.get("user_roles", ["Operator"]))
    existing_fields_lower: Set[str] = {f.lower() for f in payload.get("existing_fieldnames", [])}
    allowed_link_doctypes: Set[str] = set(payload.get("allowed_link_doctypes", []))

    if not intent:
        raise ZoneSafetyViolation("Missing 'intent' in mutation payload.")

    if intent in PROHIBITED_INTENTS:
        raise ZoneSafetyViolation(
            f"Prohibited intent '{intent}' (DESTRUCTIVE_DDL / Arbitrary Code Execution blocked)."
        )

    if intent not in ALLOWED_MUTATION_INTENTS:
        raise ZoneSafetyViolation(
            f"Unapproved Mutation Intent Violation (§5): Intent '{intent}' is not in the allowlist {sorted(ALLOWED_MUTATION_INTENTS)}."
        )

    if is_locked_doctype(target_doctype):
        raise ZoneSafetyViolation(
            f"Zone 2 Compliance Lock Violation (Tier 0 Invariant): DocType '{target_doctype}' is protected."
        )

    if intent == "add_custom_fields" and len(changes) > 1:
        raise ZoneSafetyViolation(
            "Phase 1 Single-Field Unit Rule (§5.1): Only one physical field is permitted per deployment unit."
        )

    highest_storage_impact = "METADATA_ONLY"
    highest_governance_tier = "TIER_2_ORDINARY_CONFIG"

    for change in changes:
        if not isinstance(change, dict):
            raise ZoneSafetyViolation("Invalid change item in proposal: expected dictionary.")

        raw_fieldname = change.get("fieldname", "")
        fieldname_lower = raw_fieldname.lower() if isinstance(raw_fieldname, str) else ""
        property_name = change.get("property") if "property" in change else change.get("property_name")
        is_new_custom_field = intent == "add_custom_fields"
        is_custom_field = fieldname_lower.startswith("custom_")

        # Enforce PRD-001 / ADR-001 "No Generated Code" rule: block depends_on and eval:/script expressions
        for key, val in change.items():
            key_lower = str(key).strip().lower()
            if key_lower in PROHIBITED_CODE_PROPERTIES:
                raise ZoneSafetyViolation(
                    f"No-Generated-Code Rule Violation (PRD-001 / ADR-001 §5): Property '{key}' "
                    f"(executable/dynamic expression property) is strictly prohibited."
                )
            if isinstance(val, str) and PROHIBITED_EXPRESSION_PATTERNS.search(val):
                raise ZoneSafetyViolation(
                    f"No-Generated-Code Rule Violation (PRD-001 / ADR-001 §5): Executable expression or 'eval:' "
                    f"payload in '{key}' ('{val}') is strictly prohibited."
                )

        if isinstance(property_name, str) and property_name.strip().lower() in PROHIBITED_CODE_PROPERTIES:
            raise ZoneSafetyViolation(
                f"No-Generated-Code Rule Violation (PRD-001 / ADR-001 §5): Setting property '{property_name}' "
                f"(such as 'depends_on' with 'eval:' JavaScript) is strictly prohibited."
            )

        if is_new_custom_field:
            highest_storage_impact = "ONLINE_ADDITIVE_DDL"

            disallowed_keys = set(change.keys()) - ALLOWED_CUSTOM_FIELD_KEYS
            if disallowed_keys:
                raise ZoneSafetyViolation(
                    f"Unapproved Field Property Violation (§5.1): Disallowed extra keys {sorted(disallowed_keys)} "
                    f"in custom field proposal. Only {sorted(ALLOWED_CUSTOM_FIELD_KEYS)} are permitted."
                )

            if not VALID_FIELDNAME_RE.fullmatch(raw_fieldname):
                raise ZoneSafetyViolation(
                    f"Canonical Fieldname Violation (§5.1): '{raw_fieldname}' must match '^custom_[a-z][a-z0-9_]{{1,50}}$'."
                )

            stripped_name = fieldname_lower[len("custom_"):]
            if fieldname_lower in PROTECTED_STANDARD_FIELDS or stripped_name in RESERVED_FIELD_SUFFIXES:
                raise ZoneSafetyViolation(
                    f"Tier 0 Invariant Violation: Cannot shadow protected or reserved field '{raw_fieldname}'."
                )

            if fieldname_lower in existing_fields_lower:
                raise ZoneSafetyViolation(
                    f"Case-Normalized Collision Violation: Field '{raw_fieldname}' collides with an existing field on '{target_doctype}'."
                )

            fieldtype = change.get("fieldtype", "")
            if fieldtype not in PHASE_1_ALLOWED_FIELDTYPES:
                raise ZoneSafetyViolation(
                    f"Phase 1 FieldType Restriction (§5.1): FieldType '{fieldtype}' is excluded in Phase 1."
                )

            # Block index creation, virtual fields, and allow_on_submit in Phase 1 (§5.1). Any non-zero value is on
            # (SEC-021 round 8: `is_virtual=2` was let through by an `== 1` test).
            for forbidden_flag in ("unique", "search_index", "in_global_search", "is_virtual", "allow_on_submit"):
                if is_flag_set(change.get(forbidden_flag)):
                    raise ZoneSafetyViolation(
                        f"Phase 1 Additive Restriction (§5.1): '{forbidden_flag}=1' is not permitted on '{raw_fieldname}'."
                    )

            # Validate Select choices, duplicates, and default (§5.1)
            if fieldtype == "Select":
                raw_opts = str(change.get("options", "")).strip()
                if not raw_opts:
                    raise ZoneSafetyViolation(f"Invalid Select Options: '{raw_fieldname}' requires non-empty options.")
                choices = [c.strip() for c in raw_opts.split("\n") if c.strip()]
                if len(choices) != len(set(choices)):
                    raise ZoneSafetyViolation(f"Duplicate Select Options: '{raw_fieldname}' contains duplicate choices.")
                default_val = change.get("default")
                if default_val not in (None, "") and default_val not in choices:
                    raise ZoneSafetyViolation(
                        f"Invalid Select Default: Default '{default_val}' is not in choices for '{raw_fieldname}'."
                    )

            # Validate Link target resolution (§5.1)
            if fieldtype == "Link":
                raw_options = change.get("options")
                if not isinstance(raw_options, str) or not raw_options.strip():
                    raise ZoneSafetyViolation(f"Invalid Link Target: '{raw_fieldname}' requires a target DocType in 'options'.")
                link_target = raw_options.strip()
                if is_restricted_link_doctype(link_target):
                    raise ZoneSafetyViolation(f"Restricted Link Target: Cannot link directly to ledger/audit table '{link_target}'.")
                if allowed_link_doctypes and link_target not in allowed_link_doctypes:
                    raise ZoneSafetyViolation(f"Unresolved Link Target: DocType '{link_target}' is not in allowed targets.")

            if int(change.get("permlevel", 0) or 0) > 0:
                highest_governance_tier = "TIER_1_GOVERNED_POLICY"

            if change.get("reqd") == 1 and change.get("default") in (None, "") and not change.get("state_scoped_reqd"):
                raise ZoneSafetyViolation(
                    f"Data-Semantic Restriction (§5.1): New field '{raw_fieldname}' must be nullable/optional in Phase 1."
                )

            if change.get("default") not in (None, "") or change.get("state_scoped_reqd"):
                highest_governance_tier = "TIER_1_GOVERNED_POLICY"
            continue

        # Existing field mutation (Property Setter)
        disallowed_prop_keys = set(change.keys()) - ALLOWED_PROPERTY_CHANGE_KEYS
        if disallowed_prop_keys:
            raise ZoneSafetyViolation(
                f"Unapproved Property Change Keys (§5): Disallowed extra keys {sorted(disallowed_prop_keys)} "
                f"in property mutation. Only {sorted(ALLOWED_PROPERTY_CHANGE_KEYS)} are permitted."
            )

        if not raw_fieldname or not isinstance(raw_fieldname, str) or not raw_fieldname.strip():
            raise ZoneSafetyViolation(
                f"Invalid Property Setter Target (§5): 'fieldname' must be a non-empty string on '{target_doctype}'."
            )

        if not is_custom_field and fieldname_lower in PROTECTED_STANDARD_FIELDS:
            if property_name not in PRESENTATION_ONLY_PROPERTIES:
                raise ZoneSafetyViolation(
                    f"Tier 0 Invariant Protection Violation: Cannot modify '{property_name}' on protected "
                    f"ERPNext field '{target_doctype}.{raw_fieldname}'."
                )

        if not property_name or not isinstance(property_name, str) or property_name not in ALLOWED_PROPERTY_SETTER_PROPERTIES:
            raise ZoneSafetyViolation(
                f"Unapproved Field Property Violation (§5): Property '{property_name}' on '{target_doctype}.{raw_fieldname}' "
                f"is not in the approved property allowlist {sorted(ALLOWED_PROPERTY_SETTER_PROPERTIES)}."
            )

        if not is_custom_field:
            if property_name == "reqd" and int(change.get("value", 1)) == 0:
                raise ZoneSafetyViolation(
                    f"Tier 0 Constraint Weakening Violation: Cannot relax mandatory requirement on standard field '{target_doctype}.{raw_fieldname}'."
                )
            if property_name == "read_only" and int(change.get("value", 1)) == 0:
                raise ZoneSafetyViolation(
                    f"Tier 0 Constraint Weakening Violation: Cannot unlock read_only constraint on standard field '{target_doctype}.{raw_fieldname}'."
                )
            if property_name in GOVERNED_SEMANTIC_PROPERTIES:
                highest_storage_impact = "DATA_SEMANTIC"
                highest_governance_tier = "TIER_1_GOVERNED_POLICY"
        else:
            if property_name in GOVERNED_SEMANTIC_PROPERTIES:
                highest_storage_impact = "DATA_SEMANTIC"
                highest_governance_tier = "TIER_1_GOVERNED_POLICY"

    if highest_governance_tier == "TIER_1_GOVERNED_POLICY":
        if not user_roles.intersection(TIER_1_GOVERNANCE_ROLES) and "user_roles" in payload:
            raise ZoneSafetyViolation(
                f"Governance Authority Violation: Modifying Tier 1 governed configuration on '{target_doctype}' "
                f"requires one of {sorted(TIER_1_GOVERNANCE_ROLES)}."
            )

    return {
        "status": "approved",
        "zone": "zone_1_customizable",
        "target_doctype": target_doctype,
        "intent": intent,
        "storage_impact": highest_storage_impact,
        "governance_tier": highest_governance_tier,
        "policy_engine_version": "2.3",
    }
