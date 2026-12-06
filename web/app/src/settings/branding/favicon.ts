/**
 * Favicon plan for the Branding preview (BRD-008). The icons themselves are built server side by
 * docs/brand/tools/build_tenant_icons.py once the logo is clean (SEC-006); this module only decides what the
 * preview should say. Warnings are codes: the screen maps them to EN and AR strings (message catalogue entries
 * are a follow-up, not added here).
 */
import type { BrandingSettings } from './port';

export type FaviconWarning =
  | 'monogram_fallback'
  | 'logo_pending_scan'
  | 'mark_unreadable'
  | 'fine_detail_small'
  | 'label_low_contrast';

/** Message catalogue key per warning code (EN and AR entries under branding.favicon.warning are a follow-up, see the BRD-008 log). */
export const FAVICON_WARNING_KEY: Record<FaviconWarning, string> = {
  monogram_fallback: 'branding.favicon.warning.monogramFallback',
  logo_pending_scan: 'branding.favicon.warning.logoPendingScan',
  mark_unreadable: 'branding.favicon.warning.markUnreadable',
  fine_detail_small: 'branding.favicon.warning.fineDetailSmall',
  label_low_contrast: 'branding.favicon.warning.labelLowContrast',
};
export type FaviconPlan = { source: 'mark' | 'monogram'; letter: string; warnings: FaviconWarning[] };

/** First letter of the display name, upper-cased (Arabic letters unchanged); '?' for an empty name. Matches the Python builder.
 * toUpperCase() can return two characters (sharp s gives SS): keep the first one only. */
export function monogramLetter(displayName: string): string {
  const first = Array.from(displayName.trim())[0];
  return first ? Array.from(first.toUpperCase())[0] : '?';
}

/** What the server-side builder reported for one logo asset, once the server adapter supplies it; ignored for any other asset. */
export type FaviconBuildReport = { assetId: string; source: 'mark' | 'monogram'; warnings: FaviconWarning[] };

export function faviconPlan(input: { displayName: string; logo: BrandingSettings['logo']; report?: FaviconBuildReport }): FaviconPlan {
  const letter = monogramLetter(input.displayName);
  if (!input.logo) return { source: 'monogram', letter, warnings: ['monogram_fallback'] };
  if (input.logo.status !== 'clean') return { source: 'monogram', letter, warnings: ['monogram_fallback', 'logo_pending_scan'] };
  if (input.report && input.report.assetId === input.logo.assetId) return { source: input.report.source, letter, warnings: [...input.report.warnings] };
  // The logo upload takes PNG or JPEG, and the builder reads only an SVG mark: never promise the mark without its report.
  return { source: 'monogram', letter, warnings: ['mark_unreadable'] };
}
