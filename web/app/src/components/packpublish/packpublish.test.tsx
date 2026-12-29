// WEB-050: server-render the screen in ltr and rtl (same approach as the factory screens, no jsdom).
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { messages, type Locale } from '../../i18n';
import { FIXTURE_NOW } from '../../console/fixture';
import type { StaffClaims } from '../../console/types';
import { fixtureDrafts, FIXTURE_ME } from '../../packpublish/fixture';
import { fixturePort } from '../../packpublish/port';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { PackDetail } from './PackDetail';
import { PackPublishScreen } from './PackPublishScreen';
import { OutcomeAlert } from './PackDetail';

const claims = (roles: string[]): StaffClaims => ({ realm: 'staff', staffId: 'staff-fixture-1', roles, mfaSatisfied: true, sessionVersion: 1 });
const wrap = (node: ReactElement, locale: Locale = 'en', roles = ['owner']) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <ConsoleProvider claims={claims(roles)} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}>{node}</ConsoleProvider>
      </NextIntlClientProvider>
    </div>,
  );
const detail = (id: string, locale: Locale = 'en') =>
  wrap(<PackDetail draft={fixtureDrafts.find((x) => x.id === id)!} me={FIXTURE_ME} port={fixturePort} locale={locale} onDone={() => undefined} />, locale);

describe('pack publishing screen', () => {
  it('shows evidence, diff, both sign-off slots and publish in both languages', () => {
    for (const l of ['en', 'ar'] as const) {
      const m = messages[l].console.packs;
      const out = detail('PD-sample-sa-240', l);
      for (const s of [m.evidence.title, m.diff.title, m.signoff.title, m.publish, m.roles.founder, m.roles.market_accountant]) expect(out).toContain(s);
      expect(out).toContain(m.sampleFields.standard);
      expect(out).toContain(m.sampleFiles.taxRates);
      expect(out).not.toContain('sampleRates.standard');
      expect(out).toContain(m.publishWhy.missing_signoff);
    }
  });
  it('shows a real field by its own name, also one that every object has', () => {
    const draft = fixtureDrafts.find((x) => x.id === 'PD-sample-sa-240')!;
    const real = { ...draft, changes: [{ ...draft.changes[0]!, field: 'constructor', path: 'toString' }] };
    const out = wrap(<PackDetail draft={real} me={FIXTURE_ME} port={fixturePort} locale="en" onDone={() => undefined} />);
    expect(out).toContain('>constructor<');
    expect(out).toContain('>toString<');
    expect(out).not.toContain('sampleFields');
  });
  it('shows the urgent path with its mandatory follow-up review', () => {
    const out = detail('PD-sample-eg-311');
    expect(out).toContain('review-sample-eg-014');
    expect(out).toContain(messages.en.console.packs.urgent.title);
  });
  it('turns off publish with a reason when it is already published', () => {
    expect(detail('PD-sample-qa-120')).toContain(messages.en.console.packs.publishWhy.published);
  });
  it('renders nothing for a session without the view permission, and a notice instead', () => {
    const out = wrap(<PackPublishScreen />, 'en', ['support']);
    expect(out).toContain(messages.en.console.packs.noAccess.title);
    expect(out).not.toContain('PD-sample');
  });
  it('shows a long value in full, a missing one in words, and says when there is nothing published to compare with', () => {
    for (const l of ['en', 'ar'] as const) {
      const long = `${'x'.repeat(5000)}END`;
      const first = { ...fixtureDrafts[0], basePublished: false, changes: [{ ...fixtureDrafts[0].changes[0], op: 'added' as const, before: null, after: long }] };
      const out = wrap(<PackDetail draft={first} me={FIXTURE_ME} port={fixturePort} locale={l} onDone={() => undefined} />, l);
      expect(out).toContain(long);
      expect(out).toContain(messages[l].console.packs.diff.none);
      expect(out).toContain(messages[l].console.packs.diff.firstVersion);
      expect(detail('PD-sample-sa-240', l)).not.toContain(messages[l].console.packs.diff.firstVersion);
    }
  });
  it('shows the id of the draft, which the code is bound to', () => {
    for (const l of ['en', 'ar'] as const) {
      const out = detail('PD-sample-sa-240', l);
      expect(out).toMatch(new RegExp(`${messages[l].console.packs.detail.id}</dt><dd><bdi[^>]*>PD-sample-sa-240</bdi>`));
    }
  });
  it('shows the fingerprints that are signed with the draft', () => {
    for (const l of ['en', 'ar'] as const) {
      const out = detail('PD-sample-sa-240', l);
      const d = fixtureDrafts.find((x) => x.id === 'PD-sample-sa-240')!;
      const all = [d.baseDigest, d.statementDigest, ...d.evidence.map((e) => e.sha256)];
      expect(new Set(all).size).toBe(all.length);
      for (const digest of all) expect(out).toContain(digest);
      expect(out).toContain(messages[l].console.packs.evidence.fingerprint);
    }
  });
  it('is seen by the owner only: the roles that see the component factory do not see a pack', () => {
    for (const role of ['tenant_admin_staff', 'security', 'support']) expect(wrap(<PackPublishScreen />, 'en', [role])).toContain(messages.en.console.packs.noAccess.title);
    expect(wrap(<PackPublishScreen />, 'en', ['owner'])).not.toContain(messages.en.console.packs.noAccess.title);
  });
  it('shows the sample note for the in-memory port only', () => {
    expect(wrap(<PackPublishScreen />)).toContain(messages.en.console.packs.sampleNote);
    expect(wrap(<PackPublishScreen port={{ ...fixturePort, live: true }} />)).not.toContain(messages.en.console.packs.sampleNote);
  });
  it('shows plain text only: a script in a value is escaped', () => {
    const evil = { ...fixtureDrafts[0], changes: [{ ...fixtureDrafts[0].changes[0], after: '<script>alert(1)</script>‮' }] };
    const out = wrap(<PackDetail draft={evil} me={FIXTURE_ME} port={fixturePort} locale="en" onDone={() => undefined} />);
    expect(out).not.toContain('<script>');
    expect(out).toContain('&lt;script&gt;');
    expect(out).toContain('&lt;U+202E&gt;');
  });
});

describe('outcome of a confirmed action (partner review of PR 504)', () => {
  it.each(['en', 'ar'] as const)('shows the PP-012 refusal as a sentence, not a code, in %s', (l) => {
    const m = messages[l].console.packs;
    const out = wrap(<OutcomeAlert outcome={{ kind: 'error', code: 'PP-012' }} />, l);
    expect(out).toContain(m.refusedTitle);
    expect(out).toContain(m.errors['PP-012'].replace(/'/g, '&#x27;'));
    expect(out).not.toContain('PP-012');
  });
  it.each(['en', 'ar'] as const)('shows an unreachable service as "unavailable" in %s and a success only for success', (l) => {
    const m = messages[l].console.packs;
    expect(wrap(<OutcomeAlert outcome={{ kind: 'error', code: 'unavailable' }} />, l)).toContain(m.errors.unavailable);
    expect(wrap(<OutcomeAlert outcome={{ kind: 'published' }} />, l)).toContain(m.done.published);
    expect(wrap(<OutcomeAlert outcome={{ kind: 'signed' }} />, l)).toContain(m.done.signed);
    expect(wrap(<OutcomeAlert outcome={{ kind: 'error', code: 'published' }} />, l)).not.toContain(m.done.published);
  });
  it('the range arrow is a decorative mirrored element, not a literal arrow character', () => {
    const out = detail('PD-sample-sa-240', 'ar');
    expect(out).toMatch(/<span aria-hidden="true" class="[^"]*arrow[^"]*">→<\/span>/);
  });
  it('status badges carry an icon as well as text', () => {
    const out = detail('PD-sample-qa-120');
    expect(out).toMatch(/<span aria-hidden="true"[^>]*>✓<\/span>/);
  });
});
