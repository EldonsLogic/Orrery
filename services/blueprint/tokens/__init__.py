"""services/blueprint/tokens: BRD-004 token resolver (pure, deterministic). Layers per docs/brand/12-tenant-theming.md section 1.

    from tokens import resolve_tokens, layer_from_css
    result = resolve_tokens(base, product_theme, blueprint["branding"], "system", algo_version=1, tenant_slug="al-waha")

Layers: 0 base tokens, 1 product theme (light or dark), 2 tenant overrides (primary, optional accent), 3 user preference (theme mode only).
The result holds the resolved token sets for both themes, the layer-2 CSS (`:root[data-tenant="slug"]`, plus the same under
`prefers-color-scheme: dark` and `[data-theme="dark"]`, to be loaded after layer 1), the `themeAlgo` used, and findings: structured
refusals, adjustments, warnings and notices with stable codes (no English; text comes from i18n later).

Finding codes (severity in brackets)
  Colours (refusal): TKN-COLOUR-INVALID-HEX, -GREY, -NEAR-CRIMSON, -TOO-LIGHT, -TOO-DARK, -NO-AA, -DARK-GREY, -DARK-NEAR-TEXT,
    -REJECTED (unrecognised derive rejection, fail closed); TKN-ACCENT-GREY, -NEAR-CRIMSON, -TOO-LIGHT, -NO-AA, -TOO-CLOSE-PRIMARY;
    TKN-CONTRAST-INTERNAL.
  Structure (refusal): TKN-TOKEN-LOCKED, -DERIVED-ONLY, -UNKNOWN, -BAD-NAME; TKN-FIELD-LOCKED, -UNKNOWN, -TYPE;
    TKN-SLUG-INVALID, -MISSING; TKN-NAME-INVALID; TKN-PREF-FIELD, -MODE; TKN-ALGO-UNSUPPORTED, -INVALID;
    TKN-BASE-MISMATCH; TKN-LAYER-INVALID; TKN-OUTPUT-REJECTED.
  Adjustments: TKN-ADJ-LIGHT-PRIMARY-DARKENED, -DARK-PRIMARY-DERIVED, -LIGHT-ACCENT-DARKENED, -DARK-ACCENT-DERIVED,
    -ACCENT-FALLBACK-TEXT, -OTHER.   Warnings: TKN-WARN-NEAR-STATUS, -OTHER.   Notices: TKN-NOTICE-ALGO-PINNED, -RESOLVED-DISCARDED.

Behaviour notes
  * Any colour refusal drops ALL tenant colour tokens (the tenant gets exactly the product theme). A refused locked-token override,
    unknown field or bad display name is dropped and logged; valid colours in the same branding are still applied.
  * Branding uses the Blueprint contract names only (Q-63): primaryColour, accentColour, logo.onLight/onDark. Other spellings
    (primary, accent) are refused as unknown fields. A supplied `resolved` block is server output, never author input: it is
    ignored and recomputed (TKN-NOTICE-RESOLVED-DISCARDED). `themeAlgo` is not a contract field yet; when present it pins the
    algorithm (TKN-NOTICE-ALGO-PINNED), otherwise the caller's algo_version is used.
  * The brand tools and tokens.json run from the pinned copy in tokens/vendor (brand_tools.py, Q-65), loaded by path; nothing is
    imported from sys.path and nothing under docs/ is read at runtime. A drift test keeps the copy byte-identical to docs/brand.

Open questions (tracked in docs/open-questions.md as Q-63 to Q-75; numbering kept for reference)
  1. Names: settled by Q-63 (contract spellings only; see Behaviour notes). Open: `themeAlgo` is read from branding although the
     contract (additionalProperties false) has no such field; Q-63 adds it only by a contract minor version once a second algorithm exists.
  2. Two guardrail implementations disagree: validator rule 10 (BP-BRAND-001/002) searches HSL lightness; derive_tenant_theme uses
     OKLCH and stricter rules (grey, Crimson, 0.20 shift limit, 100 pairs). A Blueprint can validate yet be refused here. Which wins?
  3. Resolved (Q-65): the tools and tokens.json are vendored into tokens/vendor with a drift test against docs/brand.
  4. derive measures contrast against the v1 base colours. The resolver refuses (TKN-BASE-MISMATCH) when the merged layers carry
     different background, surface, text, success, warning or danger values, instead of re-deriving against them.
  5. "Focus ring colour" in the may-override table has no token of its own; it is taken to follow --color-primary.
  6. Slug rule: the docs say lowercase letters, digits and hyphen. Assumed 1 to 63 characters, no leading or trailing hyphen.
  7. Display name "1 to 40 characters" is counted in Unicode code points; control characters (Cc, Cs) and blank text are refused.
  8. Layer 1 (tokens.proposed.*) is ACCEPTED as the active token set (Q-70, 2026-11-22); the resolver takes any token set, so acceptance changed data, not code.
  9. A tenant accent that is absent leaves --color-accent alone unless derive falls back to the text colour (then it is overridden).
 10. `tokens` (direct overrides) is not a Blueprint field; it exists only as the channel through which attempts are refused and logged.
 11. Resolved (Q-73): a supplied `resolved` block is never trusted; it is ignored and recomputed from primaryColour.
 12. Where the slug comes from (tenant record vs Blueprint) is not specified; it is a keyword argument.
 13. User preference persistence and the theme engine are BRD-005; this layer only validates the mode and emits data-theme.
"""
from .brand_tools import BrandToolsUnavailable
from .layers import layer_from_css, merge, validate_layer
from .resolver import TENANT_TOKENS, ResolvedTokens, default_algorithms, resolve_tokens

__all__ = ["resolve_tokens", "ResolvedTokens", "TENANT_TOKENS", "default_algorithms", "layer_from_css", "merge", "validate_layer", "BrandToolsUnavailable"]
