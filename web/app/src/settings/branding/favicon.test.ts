import { describe, expect, it } from 'vitest';
import { FAVICON_WARNING_KEY, faviconPlan, monogramLetter } from './favicon';

describe('faviconPlan (BRD-008)', () => {
  it('uses the monogram and says so when there is no logo', () => {
    expect(faviconPlan({ displayName: 'Nile Foods', logo: null })).toEqual({ source: 'monogram', letter: 'N', warnings: ['monogram_fallback'] });
  });
  it('keeps the monogram while the logo is not yet scanned clean (SEC-006)', () => {
    const p = faviconPlan({ displayName: 'Nile', logo: { assetId: 'a', fileName: 'l.png', status: 'pending_scan' } });
    expect(p.source).toBe('monogram');
    // A logo was received, so never say "no logo is set" (PR 671 review M1).
    expect(p.warnings).toEqual(['logo_pending_scan']);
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
  it('takes the first letter or digit: skips bidi and zero-width controls, quotes and emoji; NFC first (PR 671 review M4)', () => {
    // Same cases as docs/brand/tools/test_tenant_icons.py item 18, so the preview matches the builder.
    const cases: Array<[string, string]> = [
      ['\u200fNile', 'N'], ['\u200b\u202eNile', 'N'], ['"Nile"', 'N'], ['\u{1F1EA}\u{1F1EC}Nile', 'N'],
      ['\u{1F600}', '?'], ['\u0627\u0654bc', '\u0623'], ['7 Seas', '7'], ['!!!', '?'],
    ];
    for (const [name, letter] of cases) expect(monogramLetter(name), JSON.stringify(name)).toBe(letter);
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
