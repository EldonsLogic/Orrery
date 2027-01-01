// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it, vi } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import { consentRecords, consentState, coversMarketing, fieldLabels, marketing, maySee, sampleFor, segmentsFor, type ConsentRecord, type FilterOp } from './fixture';
import { CampaignList, CampaignRecord, Consent, SegmentList } from './MarketingViews';
import { MarketingScreen } from './MarketingScreens';
import { SessionProvider } from '../shell/SessionProvider';
import { readPlan } from '../../access/plan';
import { samplePlan } from '../../access/sample';
import { SideNav } from '../shell/SideNav';
import { fixtureSession } from '../../lib/session';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ marketing: locale === 'ar' ? ar.marketing : en.marketing }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** React reports a repeated key only on a client render. */
function mountedErrors(el: ReactElement) {
  const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
  const root = createRoot(document.createElement('div'));
  act(() => root.render(
    <NextIntlClientProvider locale="en" messages={{ marketing: en.marketing }} timeZone="UTC">
      {el}
    </NextIntlClientProvider>,
  ));
  const calls = [...spy.mock.calls];
  act(() => root.unmount());
  spy.mockRestore();
  return calls;
}

describe('marketing fixture follows the BPL-055 contract', () => {
  const m = contract.modules.marketing;
  it('mirrors the example roles, consent, tracking, segments and template names', () => {
    expect(marketing.roles).toEqual(m.roles);
    expect(marketing.consent).toEqual(m.consent);
    expect(marketing.tracking).toEqual(m.channels.email.tracking);
    expect(marketing.segments).toEqual(m.segments);
    expect(marketing.emailTemplates).toEqual(m.emailTemplates.map(({ id, labels }) => ({ id, labels })));
  });
  it('names filter fields as the example entities do', () => {
    const entity = (id: string) => contract.entities.find((e) => e.id === id)!;
    for (const [key, labels] of Object.entries(fieldLabels)) {
      const [owner, ...path] = key.split('.');
      const target = path.length > 1 ? path[0] : owner;
      expect(entity(target).fields.find((f) => f.id === path.at(-1))?.labels).toEqual(labels);
    }
  });
  it('lets only the module roles in, and shows a segment only to its own roles', () => {
    expect(maySee(['owner'])).toBe(true);
    expect(maySee(['sales_rep'])).toBe(false);
    expect(maySee([])).toBe(false);
    expect(segmentsFor(['owner'])).toHaveLength(marketing.segments.length);
    expect(segmentsFor(['sales_rep'])).toEqual([]);
    expect(segmentsFor(['owner'], [{ ...marketing.segments[0], visibleToRoles: [] }])).toEqual([]);
  });
});

describe('consent', () => {
  const base = consentRecords[0];
  const rec = (over: Partial<ConsentRecord>): ConsentRecord => ({ ...base, ...over });

  it('lets the latest recordedAt decide, whatever capturedAt says', () => {
    const grant = rec({ consentId: 'g', state: 'granted', recordedAt: '2026-11-01T00:00:00Z', capturedAt: '2026-12-31T00:00:00Z' });
    const stop = rec({ consentId: 's', state: 'revoked', recordedAt: '2026-11-02T00:00:00Z', capturedAt: '2026-01-01T00:00:00Z' });
    expect(consentState([grant, stop])).toEqual({ current: [stop], earlier: [grant] });
    expect(consentState([stop, grant]).current).toEqual([stop]);
  });
  it('keeps one deciding record per contact, channel, country and purpose', () => {
    const others = [rec({ consentId: 'a', channel: 'sms' }), rec({ consentId: 'b', country: 'AE' }), rec({ consentId: 'c', purpose: 'utility' }), rec({ consentId: 'd', contactRef: 'ct_x' })];
    expect(consentState([base, ...others]).current).toHaveLength(5);
  });
  it('never counts a service consent or an opt-out as marketing consent', () => {
    expect(coversMarketing(rec({ purpose: 'marketing', state: 'granted' }))).toBe(true);
    expect(coversMarketing(rec({ purpose: 'utility', state: 'granted' }))).toBe(false);
    expect(coversMarketing(rec({ purpose: 'marketing', state: 'revoked' }))).toBe(false);
  });
  it('shows the STOP in the sample data as opted out on both channels', () => {
    const rows = consentState(consentRecords).current.filter((r) => r.contactRef === 'ct_0042');
    expect(rows.map((r) => [r.channel, r.state]).sort()).toEqual([['sms', 'revoked'], ['whatsapp', 'revoked']]);
  });
});

describe.each(['en', 'ar'] as const)('marketing screens (%s)', (locale) => {
  const t = (locale === 'ar' ? ar : en).marketing;
  const { campaigns, contactNames } = sampleFor(locale);
  const screens = (allowed: boolean) => [
    <CampaignList key="l" allowed={allowed} rows={campaigns} />,
    <CampaignRecord key="r" allowed={allowed} id="cmp-1" />,
    <SegmentList key="s" allowed={allowed} rows={marketing.segments} />,
    <Consent key="c" allowed={allowed} records={consentRecords} />,
  ];

  it('offers no control that writes or sends', () => {
    for (const el of screens(true)) expect(render(locale, el)).not.toMatch(/<(button|input|select|textarea|form)\b/);
  });
  it('shows nothing from the module to a role without access', () => {
    for (const el of screens(false)) {
      const out = render(locale, el);
      expect(out).toContain(t.denied);
      expect(out).not.toContain(campaigns[0].name);
      expect(out).not.toContain(marketing.segments[0].labels[locale]);
      expect(out).not.toContain(contactNames.ct_0041);
    }
  });
  it('lists campaigns as drafts that need approval', () => {
    const out = render(locale, <CampaignList allowed rows={campaigns} />);
    for (const c of campaigns) {
      expect(out).toContain(c.name);
      expect(out).toMatch(new RegExp(`href="/marketing/campaigns/${c.id}/?"`));
    }
    expect(out).toContain(t.campaigns.approvalNotice);
    // On a phone the status column stands inside the frame (WEB-029): the list takes the fitted table of the CRM screens.
    expect(out).toMatch(/class="[^"]*\bfit\b|class="[^"]*_fit_/);
  });
  it('shows a campaign with its templates, open tracking off, and says when it has no messages', () => {
    const both = render(locale, <CampaignRecord allowed id="cmp-1" />);
    expect(both).toContain(locale === 'ar' ? 'رسالة عرض الربيع' : 'Spring offer message');
    expect(both).not.toContain('spring_offer_v1');
    expect(both).toContain(marketing.emailTemplates[0].labels[locale]);
    expect(both).toContain(t.fields.openTracking);
    expect(both).toContain(t.off);
    expect(render(locale, <CampaignRecord allowed id="cmp-4" />)).toContain(t.campaigns.noMessages);
    expect(render(locale, <CampaignRecord allowed id="nope" />)).toContain(t.notFound);
  });
  it('marks the section tab, not as the current page, on a campaign record', () => {
    const record = render(locale, <CampaignRecord allowed id="cmp-1" />);
    expect(record).toMatch(/<a(?=[^>]*aria-current="true")(?=[^>]*href="\/marketing\/?")/);
    expect(record).not.toContain('aria-current="page"');
    expect(render(locale, <CampaignList allowed rows={campaigns} />)).toContain('aria-current="page"');
    const css = readFileSync(join(__dirname, '../crm/Crm.module.css'), 'utf8');
    expect(css).toContain('.tab[aria-current] {');
    expect(css).not.toContain('.tab[aria-current=');
  });
  it('shows each segment rule as a whole sentence, with no member count', () => {
    const out = render(locale, <SegmentList allowed rows={marketing.segments} />);
    for (const s of marketing.segments) expect(out).toContain(s.labels[locale]);
    const text = out.replace(/<[^>]+>/g, '');
    expect(text).toContain(locale === 'ar' ? 'توجد قيمة في حقل «الجوال»' : 'Mobile is filled in');
    expect(text).toContain(locale === 'ar' ? 'قيمة حقل «اسم الحملة» لا تساوي اختبار داخلي' : 'Campaign name is not Internal test');
    expect(out).toContain(locale === 'ar' ? '<bdi>اختبار داخلي</bdi>' : '<bdi>Internal test</bdi>');
    expect(render(locale, <SegmentList allowed rows={[]} />)).toContain(t.segments.empty);
  });
  it('words every operator, listing several values in the reader language', () => {
    const ops = Object.keys(t.op) as FilterOp[];
    const filters = ops.map((op) => ({ field: `f_${op}`, op, value: op.endsWith('in') ? ['a1', 'b2'] : op.startsWith('is_') ? undefined : 'a1' }));
    const out = render(locale, <SegmentList allowed rows={[{ ...marketing.segments[0], filters }]} />);
    for (const op of ops) expect(out).toContain(`<bdi>f_${op}</bdi>`);
    for (const v of ['a1', 'b2']) expect(out).toContain(`<bdi>${v}</bdi>`);
    expect(out.replace(/<[^>]+>/g, '')).toContain(new Intl.ListFormat(locale, { type: 'disjunction' }).format(['a1', 'b2']));
    expect(out).not.toMatch(/\{(field|value)\}/);
  });
  it('never shows a replaced record as current consent', () => {
    const out = render(locale, <Consent allowed records={consentRecords} />);
    const earlier = out.slice(out.indexOf(t.consent.earlier));
    // The sample contact opted out, so the two grants it replaced must not read "Agreed".
    expect(earlier).toContain(t.replaced.granted);
    expect(earlier).not.toContain(`>${t.state.granted}<`);
    expect(earlier).not.toMatch(/success|danger/);
  });
  it('does not show a replaced opt-out as the current state either', () => {
    const stop = consentRecords.find((r) => r.state === 'revoked')!;
    const again = { ...stop, consentId: 'again', state: 'granted' as const, recordedAt: '2026-12-09T00:00:00Z' };
    const out = render(locale, <Consent allowed records={[stop, again]} />);
    const earlier = out.slice(out.indexOf(t.consent.earlier));
    expect(earlier).toContain(t.replaced.revoked);
    expect(earlier).not.toContain(`>${t.state.revoked}<`);
  });
  it('never shows a service-only consent as marketing consent', () => {
    const service = { ...consentRecords[0]!, purpose: 'utility' as const, state: 'granted' as const };
    const cells = new DOMParser().parseFromString(render(locale, <Consent allowed records={[service]} />), 'text/html').querySelectorAll('tbody tr > *');
    expect(cells[4]!.textContent).toBe(t.no);
    // The sheet's wrapping rule reaches the table only through this class.
    expect(cells[5]!.querySelector('[class*="second"]')).not.toBeNull();
  });
  it('shows current consent apart from the records it replaced', () => {
    const out = render(locale, <Consent allowed records={consentRecords} />);
    expect(out).toContain(t.consent.current);
    expect(out).toContain(t.consent.earlier);
    expect(out).toContain(t.state.revoked);
    expect(render(locale, <Consent allowed records={[]} />)).toContain(t.consent.empty);
  });
});

describe('marketing repeated rules', () => {
  it('renders a repeated segment rule without a key clash', () => {
    const rule = { field: 'mobile', op: 'is_set' as const };
    const rows = [{ ...marketing.segments[0], filters: [rule, rule] }];
    expect(mountedErrors(<SegmentList allowed rows={rows} />)).toEqual([]);
  });
});

describe.each(['en', 'ar'] as const)('marketing review findings (%s)', (locale) => {
  const all = locale === 'ar' ? ar : en;
  const t = all.marketing;
  const stop = consentRecords.find((r) => r.state === 'revoked')!;

  it('words a replaced record after its own state, also when the same state replaced it', () => {
    const again = { ...stop, consentId: 'again', recordedAt: '2026-12-09T00:00:00Z' };
    const out = render(locale, <Consent allowed records={[stop, again]} />);
    expect(out.slice(out.indexOf(t.consent.earlier))).toContain(t.replaced.revoked);
    for (const state of ['granted', 'revoked'] as const) expect(t.replaced[state].toLowerCase()).toContain(t.state[state].toLowerCase());
  });
  it('gives the live state an icon beside its word', () => {
    expect(render(locale, <Consent allowed records={[stop]} />)).toMatch(/data-tone="danger"[^>]*><span aria-hidden="true"[^>]*><svg/);
  });
  it('names a channel the contract allows', () => {
    const out = render(locale, <Consent allowed records={[{ ...stop, channel: 'instagram' }]} />);
    expect(out).toContain(t.channel.instagram);
  });
  it('shows a yes or no value in words, alone and in a list', () => {
    const rows = [{ ...marketing.segments[0], filters: [{ field: 'a', op: 'eq' as const, value: false }, { field: 'a', op: 'eq' as const, value: true }, { field: 'b', op: 'in' as const, value: [true, false] }] }];
    const out = render(locale, <SegmentList allowed rows={rows} />);
    expect(out).not.toMatch(/true|false/);
    for (const w of [t.yes, t.no]) expect(out).toContain(`<bdi>${w}</bdi>`);
  });
  it('links to marketing only for the module roles, and titles the page', () => {
    const nav = (roles: string[]) => {
      if (fixtureSession.status !== 'ready') throw new Error('fixture session');
      return renderToStaticMarkup(
        <NextIntlClientProvider locale={locale} messages={{ shell: all.shell, marks: all.marks }} timeZone="UTC">
          <SideNav access={{ status: 'ready', plan: readPlan(samplePlan)! }} claims={{ ...fixtureSession.claims, roles }} onNavigate={() => {}} />
        </NextIntlClientProvider>,
      );
    };
    expect(nav(['owner'])).toMatch(/href="\/marketing\/?"/);
    expect(nav(['accountant'])).not.toMatch(/href="\/marketing/);
    expect(all.pwa.pageTitle.marketing).toBeTruthy();
    expect(readFileSync(join(__dirname, '../RouteTitle.tsx'), 'utf8')).toMatch(/ROUTES = \[[^\]]*'marketing'/);
  });
});

describe('marketing host screen', () => {
  const host = (roles: string[]) => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture session');
    return renderToStaticMarkup(
      <NextIntlClientProvider locale="en" messages={{ marketing: en.marketing }} timeZone="UTC">
        <SessionProvider initial={{ ...fixtureSession, claims: { ...fixtureSession.claims, roles } }}>
          <MarketingScreen view="consent" />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
  };
  it('takes the caller roles from the session', () => {
    expect(host(['owner'])).toContain('Sample Buyer');
    expect(host(['sales_rep'])).toContain(en.marketing.denied);
    expect(host(['sales_rep'])).not.toContain('Sample Buyer');
  });
});
