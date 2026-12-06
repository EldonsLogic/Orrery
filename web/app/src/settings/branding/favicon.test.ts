import { describe, expect, it } from 'vitest';
import { FAVICON_WARNING_KEY, faviconPlan, monogramLetter } from './favicon';

describe('faviconPlan (BRD-008)', () => {
  it('uses the monogram and says so when there is no logo', () => {
    expect(faviconPlan({ displayName: 'Nile Foods', logo: null })).toEqual({ source: 'monogram', letter: 'N', warnings: ['monogram_fallback'] });
  });
  it('keeps the monogram while the logo is not yet scanned clean (SEC-006)', () => {
    const p = faviconPlan({ displayName: 'Nile', logo: { assetId: 'a', fileName: 'l.png', status: 'pending_scan' } });
    expect(p.source).toBe('monogram');
    expect(p.warnings).toEqual(['monogram_fallback', 'logo_pending_scan']);
  });
  it('does not promise the logo for a clean PNG or JPEG: the builder reads only an SVG mark', () => {
    expect(faviconPlan({ displayName: 'Nile', logo: { assetId: 'a', fileName: 'l.png', status: 'clean' } })).toEqual({ source: 'monogram', letter: 'N', warnings: ['mark_unreadable'] });
  });
  it("uses the builder's own report once the server supplies it", () => {
    const logo = { assetId: 'a', fileName: 'l.png', status: 'clean' as const };
    expect(faviconPlan({ displayName: 'Nile', logo, report: { assetId: 'a', source: 'mark', warnings: ['fine_detail_small'] } })).toEqual({ source: 'mark', letter: 'N', warnings: ['fine_detail_small'] });
    expect(faviconPlan({ displayName: 'Nile', logo, report: { assetId: 'older', source: 'mark', warnings: [] } })).toEqual({ source: 'monogram', letter: 'N', warnings: ['mark_unreadable'] });
  });
  it('takes the first letter, Arabic included, and falls back to ?', () => {
    expect(monogramLetter('  nile')).toBe('N');
    expect(monogramLetter('مطعم النيل')).toBe('م');
    expect(monogramLetter('')).toBe('?');
  });
  it('keeps one character when upper-casing expands it (sharp s)', () => {
    expect(monogramLetter('\u00dfeta')).toBe('S');
  });
  it('has a message key for every builder warning code', () => {
    expect(Object.keys(FAVICON_WARNING_KEY).sort()).toEqual(
      ['fine_detail_small', 'label_low_contrast', 'logo_pending_scan', 'mark_unreadable', 'monogram_fallback'],
    );
  });
});
