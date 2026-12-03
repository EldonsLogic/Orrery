/**
 * Favicon plan for the Branding preview (BRD-008). The icons themselves are built server side by
 * docs/brand/tools/build_tenant_icons.py once the logo is clean (SEC-006); this module only decides what the
 * preview should say. Warnings are codes: the screen maps them to EN and AR strings (message catalogue entries
 * are a follow-up, not added here).
 */
import type { BrandingSettings } from './port';

export type FaviconWarning = 'monogram_fallback' | 'logo_pending_scan';
export type FaviconPlan = { source: 'mark' | 'monogram'; letter: string; warnings: FaviconWarning[] };

/** First letter of the display name, upper-cased (Arabic letters unchanged); '?' for an empty name. Matches the Python builder. */
export function monogramLetter(displayName: string): string {
  const first = Array.from(displayName.trim())[0];
  return first ? first.toUpperCase() : '?';
}

export function faviconPlan(input: { displayName: string; logo: BrandingSettings['logo'] }): FaviconPlan {
  const letter = monogramLetter(input.displayName);
  if (!input.logo) return { source: 'monogram', letter, warnings: ['monogram_fallback'] };
  if (input.logo.status !== 'clean') return { source: 'monogram', letter, warnings: ['monogram_fallback', 'logo_pending_scan'] };
  return { source: 'mark', letter, warnings: [] };
}
