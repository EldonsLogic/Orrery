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
      expect(out).toContain('sampleRates.standard');
      expect(out).toContain(m.publishWhy.missing_signoff);
    }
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
  it('shows plain text only: a script in a value is escaped', () => {
    const evil = { ...fixtureDrafts[0], changes: [{ ...fixtureDrafts[0].changes[0], after: '<script>alert(1)</script>‮' }] };
    const out = wrap(<PackDetail draft={evil} me={FIXTURE_ME} port={fixturePort} locale="en" onDone={() => undefined} />);
    expect(out).not.toContain('<script>');
    expect(out).toContain('&lt;script&gt;');
    expect(out).toContain('&lt;U+202E&gt;');
  });
});
