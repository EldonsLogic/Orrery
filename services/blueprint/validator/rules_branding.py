"""Rules 10 to 13: colour contrast, brand assets, white label, SA e-invoicing."""
from __future__ import annotations

from tokens import codes as TC
from tokens.brand_tools import BrandToolsUnavailable, derive_colours, failing_pair

from .colour import HEX_RE
from .report import Report, ValidationContext, as_dict, as_list, ptr, sid

# Q-64 (ADR-0057): the token resolver's OKLCH derive is authoritative. Rule 10 calls the same pure function
# (tokens.brand_tools.derive_colours, themeAlgo 1) so a Blueprint that validates is never refused by the resolver.
# The pair list, thresholds (4.5:1 text, 3:1 graphics) and shift limits live in docs/brand/tools/derive_tenant_theme.py.
_ADJUSTED = {TC.ADJ_LIGHT_PRIMARY: "primaryColour", TC.ADJ_LIGHT_ACCENT: "accentColour"}
_KEY_OF_PATH = {"/branding/primaryColour": "primaryColour", "/branding/accentColour": "accentColour"}


def rule_contrast(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    """Rule 10. The resolver's derive decides: a refusal is an error (BP-BRAND-001); a colour it has to darken to
    reach AA is a warning plus a proposal in report.adjustments (BP-BRAND-002)."""
    branding = as_dict(bp.get("branding"))
    primary, accent = branding.get("primaryColour"), branding.get("accentColour")
    if not isinstance(primary, str):
        return  # the schema step reports it; without a primary the resolver emits no tenant tokens
    if not HEX_RE.fullmatch(primary):
        rep.error("BP-BRAND-001", ptr("branding", "primaryColour"), "primaryColour is not a #RRGGBB hex colour")
        return
    if "accentColour" in branding and not (isinstance(accent, str) and HEX_RE.fullmatch(accent)):
        rep.error("BP-BRAND-001", ptr("branding", "accentColour"), "accentColour is present but not a #RRGGBB hex colour")
        return
    try:
        derived = derive_colours(primary, accent)
    except BrandToolsUnavailable:
        rep.error("BP-BRAND-001", ptr("branding", "primaryColour"), "brand colours could not be checked: the token derive is unavailable")
        return
    for f in derived.findings:
        if f.severity == TC.REFUSAL:
            key = _KEY_OF_PATH.get(f.path, "primaryColour")
            colour = branding.get(key)
            rep.error("BP-BRAND-001", ptr("branding", key),
                      f"{key} {colour} is refused by the token derive ({f.code}) and cannot be adjusted")
        elif f.code in _ADJUSTED:
            key = _ADJUSTED[f.code]
            colour, fixed = f.params["from"], f.params["to"]
            pair = failing_pair(key, colour, fixed, derived.colours["light"]["primary"])
            if pair is None:  # the derive changed the colour but no pair fails: fail closed rather than invent a ratio
                rep.error("BP-BRAND-001", ptr("branding", key), f"{key} {colour}: the derive adjusted it but no failing pair was found")
                continue
            need, before, after = pair["min"], pair["before"], pair["after"]
            rep.warn("BP-BRAND-002", ptr("branding", key),
                     f"{key} {colour} fails {pair['id']} in the light theme with {before:.2f}:1 (needs {need}:1); proposed {fixed} gives {after:.2f}:1")
            rep.adjustments.append({
                "path": ptr("branding", key), "theme": "light", "original": colour.upper(), "proposed": fixed,
                "threshold": need, "pair": pair["id"], "ratioBefore": round(before, 2), "ratioAfter": round(after, 2),
            })


def _asset_refs(branding: dict):
    logo = as_dict(branding.get("logo"))
    yield ("branding", "logo", "onLight"), logo.get("onLight")
    yield ("branding", "logo", "onDark"), logo.get("onDark")
    yield ("branding", "favicon", "asset"), as_dict(branding.get("favicon")).get("asset")
    yield ("branding", "loginPage", "backgroundAsset"), as_dict(branding.get("loginPage")).get("backgroundAsset")


def rule_assets(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    """Rule 11. Each assetRef must equal its stored asset record; the record is authoritative."""
    refs = [(p, r) for p, r in _asset_refs(as_dict(bp.get("branding"))) if isinstance(r, dict)]
    if not refs:
        return
    if ctx is None or ctx.assets is None:
        rep.warn("BP-ASSET-003", ptr("branding"), "brand assets not checked: no asset records supplied")
        return
    for path, ref in refs:
        aid = sid(ref.get("assetId"))
        rec = ctx.assets.get(aid) if aid else None
        if not isinstance(rec, dict):
            rep.error("BP-ASSET-002", ptr(*path, "assetId"), f"no stored asset record for '{aid}'")
            continue
        for k in ("mediaType", "bytes", "sha256", "widthPx", "heightPx", "sanitised"):
            if k in ref and (k not in rec or rec[k] != ref[k] or type(rec[k]) is not type(ref[k])):
                rep.error("BP-ASSET-001", ptr(*path, k), f"{k} does not match the stored asset record")
        if rec.get("sanitised") is not True:
            rep.error("BP-ASSET-001", ptr(*path, "sanitised"), "stored asset record is not sanitised")


def rule_white_label(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    """Rule 12. poweredBy.show=false needs the white_label entitlement; no context means fail closed."""
    if as_dict(as_dict(bp.get("branding")).get("poweredBy")).get("show") is not False:
        return
    if ctx is None or ctx.entitlements is None or "white_label" not in ctx.entitlements:
        rep.error("BP-WL-001", ptr("branding", "poweredBy", "show"),
                  "poweredBy.show=false requires the white_label entitlement (none confirmed)")


SAUDI_E_INVOICING = "compliance.zatca_sa"


def rule_einvoicing(bp: dict, ctx: ValidationContext | None, rep: Report) -> None:
    """Rule 13. For country SA with e-invoicing on: 'ar' in documentLanguages and a VAT number. The Saudi modes and
    the Saudi component need country SA, so they never run on another country's number."""
    comp = as_dict(bp.get("compliance"))
    mode = as_dict(comp.get("eInvoicing")).get("mode")
    if comp.get("country") != "SA":
        if isinstance(mode, str) and mode.startswith("zatca_"):
            rep.error("BP-EINV-003", ptr("compliance", "eInvoicing", "mode"), "the Saudi e-invoicing modes need country SA")
        bound = [ptr("components", i, "id") for i, c in enumerate(as_list(bp.get("components"))) if as_dict(c).get("id") == SAUDI_E_INVOICING]
        if as_dict(comp.get("eInvoicing")).get("componentId") == SAUDI_E_INVOICING:
            bound.append(ptr("compliance", "eInvoicing", "componentId"))
        for where in bound:
            rep.error("BP-EINV-003", where, f"component '{SAUDI_E_INVOICING}' needs country SA")
    if comp.get("country") != "SA" or not isinstance(mode, str) or mode == "none":
        return
    if "ar" not in as_list(comp.get("documentLanguages")):
        rep.error("BP-EINV-001", ptr("compliance", "documentLanguages"),
                  "documentLanguages must contain 'ar' when SA e-invoicing is on")
    if not sid(as_dict(bp.get("company")).get("vatNumber")):
        rep.error("BP-EINV-002", ptr("company", "vatNumber"), "company.vatNumber must be set when SA e-invoicing is on")
