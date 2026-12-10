// BRD-008: the Branding preview shows the browser tab icon plan and its warnings in EN and AR (server render, no jsdom).
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import data from '../../../settings/branding/colour.data.json';
import { DEFAULT_PRIMARY } from '../../../settings/branding/colour';
import { messages } from '../../../i18n';
import { fixtureSession, type SessionState } from '../../../lib/session';
import { SessionProvider } from '../../shell/SessionProvider';
import { createFakeBrandingPort, type BrandingSettings } from '../../../settings/branding/port';
import { FAVICON_WARNING_KEY, type FaviconWarning } from '../../../settings/branding/favicon';
import { BrandingEditor, BrandingScreen } from './BrandingScreen';

type Locale = 'ar' | 'en';
const fav = (l: Locale) => messages[l].branding.favicon;
const view = (locale: Locale, logo: BrandingSettings['logo'], workspaceName = 'Nile Foods', primary = DEFAULT_PRIMARY) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <BrandingEditor port={createFakeBrandingPort()} initial={{ primary, logo }} workspaceName={workspaceName} />
      </NextIntlClientProvider>
    </div>,
  );
// renderToString escapes text; compare against the escaped catalogue string.
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;');
// The letter sits in a <bdi> (PR 671 partner review L1): the catalogue marks it with <l>{letter}</l>.
const sentence = (l: Locale, letter: string) => fav(l).letter.split('<l>{letter}</l>').map(esc).join(`<bdi>${letter}</bdi>`);
const warningText = (l: Locale, w: FaviconWarning) => {
  const key = FAVICON_WARNING_KEY[w].split('.').pop() as string;
  return (fav(l).warning as Record<string, string>)[key];
};

describe('favicon warning catalogue (BRD-008)', () => {
  it.each(['ar', 'en'] as const)('has a non-empty %s string for every builder warning code, under the key the module names', (l) => {
    for (const [code, key] of Object.entries(FAVICON_WARNING_KEY)) {
      expect(key.startsWith('branding.favicon.warning.')).toBe(true);
      const text = warningText(l, code as FaviconWarning);
      expect(typeof text, `${l} ${key}`).toBe('string');
      expect(text.trim().length, `${l} ${key}`).toBeGreaterThan(0);
    }
  });
});

describe('favicon copy (PR 671 review M2, M3)', () => {
  it('speaks of the icon in the future: no tenant icon is applied yet', () => {
    expect(messages.en.branding.favicon.letter).toMatch(/^Your browser tab icon will show /);
    expect(messages.en.branding.favicon.mark).toMatch(/^Your browser tab icon will show /);
    expect(messages.ar.branding.favicon.letter).toMatch(/^ستعرض /);
    expect(messages.ar.branding.favicon.mark).toMatch(/^ستعرض /);
  });
  it.each(['ar', 'en'] as const)('the pending-scan text does not promise a PNG or JPEG logo as the icon (%s)', (l) => {
    const text = warningText(l, 'logo_pending_scan');
    expect(text).toContain('PNG');
    expect(text).toContain('JPEG');
  });
});

describe('branding preview: browser tab icon (BRD-008)', () => {
  it.each(['ar', 'en'] as const)('no logo: the letter tile and the monogram warning (%s)', (l) => {
    const out = view(l, null);
    expect(out).toContain(esc(fav(l).title));
    expect(out).toMatch(/data-favicon-tile="true"[^>]*aria-hidden="true"[^>]*>N</);
    expect(out).toContain(esc(warningText(l, 'monogram_fallback')));
    expect(out).not.toContain(esc(warningText(l, 'mark_unreadable')));
    expect(out).not.toContain('<img');
  });
  it.each(['ar', 'en'] as const)('logo waiting for the scan: letter kept, scan warning shown (%s)', (l) => {
    const out = view(l, { assetId: 'a', fileName: 'logo.png', status: 'pending_scan' });
    expect(out).toContain(esc(warningText(l, 'logo_pending_scan')));
    // A logo was received: never say none is set (PR 671 review M1).
    expect(out).not.toContain(esc(warningText(l, 'monogram_fallback')));
  });
  it.each(['ar', 'en'] as const)('clean PNG logo: never promises the logo as the icon (%s)', (l) => {
    const out = view(l, { assetId: 'a', fileName: 'logo.png', status: 'clean' });
    expect(out).toContain(esc(warningText(l, 'mark_unreadable')));
    expect(out).not.toContain(esc(warningText(l, 'monogram_fallback')));
    expect(out).not.toContain('<img');
  });
  it('takes the first letter of an Arabic workspace name', () => {
    expect(view('ar', null, 'مطعم النيل')).toMatch(/data-favicon-tile="true"[^>]*>م</);
  });
  it('the tile has a text description naming the letter for assistive technology', () => {
    const out = view('en', null);
    expect(fav('en').letter).toContain('<l>{letter}</l>');
    expect(fav('ar').letter).toContain('<l>{letter}</l>');
    expect(out).toContain(sentence('en', 'N'));
    expect(view('ar', null)).toContain(sentence('ar', 'N'));
  });
  it.each(['ar', 'en'] as const)('a name with no letter or digit says so instead of "the letter ?" (PR 671 partner review L2) (%s)', (l) => {
    for (const name of ['', '\u{1F600}']) {
      const out = view(l, null, name);
      expect(out).toContain(esc(fav(l).noLetter));
      expect(out).not.toContain(sentence(l, '?'));
    }
  });
  it('the tile carries only the two colour variables it reads (PR 671 partner review L4)', () => {
    const tile = view('en', null).match(/<span[^>]*data-favicon-tile="true"[^>]*>/)?.[0] ?? '';
    expect(tile).toContain('--color-primary:');
    expect(tile).toContain('--color-primary-label:');
    expect(tile.match(/--color-/g)).toHaveLength(2);
  });
  it('shows no tile while the colour is rejected (the preview shows the rejection instead)', () => {
    expect(view('en', null, 'Nile Foods', data.samples.grey)).not.toContain('data-favicon-tile');
  });
  it('the screen uses the current workspace name, not the person name', () => {
    // Workspace b is "Example Foods" (E); the person is "Sample Person" (S).
    const asB: SessionState =
      fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, tenantId: 'tenant-fixture-b', roles: ['owner'] } } : fixtureSession;
    const out = renderToString(
      <NextIntlClientProvider locale="en" messages={messages.en}>
        <SessionProvider initial={asB}>
          <BrandingScreen portFor={() => createFakeBrandingPort()} />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
    expect(out).toContain(sentence('en', 'E'));
    expect(out).not.toContain(sentence('en', 'S'));
  });
});
