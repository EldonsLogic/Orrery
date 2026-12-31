"""The writer that a module setting of the engine mapping names (contracts/engine-mapping.md rule 9 and Module settings;
BPL-047), checked against the Blueprint's component list and the registry for every module. Used by rigid.check_settings,
which reports a problem as CMP-MAP-011. Rigid zone: what is not proven fails closed."""
from __future__ import annotations

from ._deps import INVOICING_CAPABILITY_PREFIXES
from .components import touches_ledger_or_tax

# What is billed (Module settings, "Not mapped yet"): these settings are written by the invoicing component that the
# Blueprint names, and only they reach the billing selectors of a timesheet row.
BILLING_SETTINGS = frozenset({"projects.timesheets", "projects.timesheets.billable",
                              "projects.timesheets.invoicingComponent"})
BILLING_SELECTORS = frozenset({("Timesheet Detail", "is_billable"), ("Timesheet Detail", "billing_hours")})


def _invoices(manifest: dict) -> bool:
    """A rigid component that provides an invoicing capability, as the validator asks of it (BP-MOD-003)."""
    return manifest.get("kind") == "rigid" and any(
        isinstance(p, dict) and str(p.get("capability")).startswith(INVOICING_CAPABILITY_PREFIXES)
        for p in manifest.get("provides", []))


def writer_problem(setting: dict, blueprint: dict, resolved: dict[str, dict], rigid_target: str | None) -> str | None:
    """Why the writer that `setBy` names does not hold for this Blueprint, or None. `rigid_target`: a target of the
    setting that is a rigid engine field or on a record the rigid list does not know. A setting of a module that is off
    has no writer to check: nothing is written then, and the revision that switches the module on is checked itself."""
    path = setting["setting"]
    module, billing = path.split(".")[0], path in BILLING_SETTINGS
    if setting["setBy"] == "adapter":  # its targets are checked one by one in check_settings
        return "is written by the certified invoicing component, never by the adapter" if billing else None
    node = (blueprint.get("modules") or {}).get(module)
    if node is None:
        return None
    if billing:
        sheet = node.get("timesheets") or {}
        name = sheet.get("invoicingComponent")
        if name is None:
            # With nothing billed the selectors stay empty. Any other target needs a writer, and none is named.
            if sheet.get("billable") is not True and all(
                    (t["engineDocType"], t["engineField"]) in BILLING_SELECTORS for t in setting["engineTargets"]):
                return None
            return "is written by the certified invoicing component, and the Blueprint names none"
    else:
        name = node.get("component")
    if name not in {c.get("id") for c in blueprint.get("components", [])}:
        return f"is written by the certified component, and {name!r} is not in the Blueprint's component list"
    manifest = resolved.get(name)
    if manifest is None:
        return f"is written by the certified component, and the registry has no usable version of {name!r}"
    if billing and not _invoices(manifest):
        return f"is written by the certified invoicing component, and {name!r} is not one"
    # Manufacturing needs no such certificate: the contract names its component as the writer, and every step on that
    # module asks for the team review whatever the certificate says (engine-adapter.md 9.5).
    if rigid_target and module != "manufacturing" and not touches_ledger_or_tax(manifest):
        return (f"reaches {rigid_target}, a rigid engine field or a record the rigid list does not know, and its writer "
                f"{name!r} is not certified for ledger or tax")
    return None
