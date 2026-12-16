import type { ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import { describe, expect, it } from 'vitest';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import contract from '../../../../../contracts/examples/blueprint-modules-minimal.json';
import { campaigns, consentRecords, consentState, coversMarketing, fieldLabels, marketing, maySee, segmentsFor, type ConsentRecord, type FilterOp } from './fixture';
import { CampaignList, CampaignRecord, Consent, SegmentList } from './MarketingViews';

const render = (locale: 'ar' | 'en', el: ReactElement) =>
  renderToStaticMarkup(
    <NextIntlClientProvider locale={locale} messages={{ marketing: locale === 'ar' ? ar.marketing : en.marketing }} timeZone="UTC" onError={(e) => { throw e; }}>
      {el}
    </NextIntlClientProvider>,
  );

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
      expect(out).not.toContain('Sample Buyer');
    }
  });
  it('lists campaigns as drafts that need approval', () => {
    const out = render(locale, <CampaignList allowed rows={campaigns} />);
    for (const c of campaigns) {
      expect(out).toContain(c.name);
      expect(out).toMatch(new RegExp(`href="/marketing/campaigns/${c.id}/?"`));
    }
    expect(out).toContain(t.campaigns.approvalNotice);
  });
  it('shows a campaign with its templates, open tracking off, and says when it has no messages', () => {
    const both = render(locale, <CampaignRecord allowed id="cmp-1" />);
    expect(both).toContain('spring_offer_v1');
    expect(both).toContain(marketing.emailTemplates[0].labels[locale]);
    expect(both).toContain(t.fields.openTracking);
    expect(both).toContain(t.off);
    expect(render(locale, <CampaignRecord allowed id="cmp-4" />)).toContain(t.campaigns.noMessages);
    expect(render(locale, <CampaignRecord allowed id="nope" />)).toContain(t.notFound);
  });
  it('shows each segment rule as a whole sentence, with no member count', () => {
    const out = render(locale, <SegmentList allowed rows={marketing.segments} />);
    for (const s of marketing.segments) expect(out).toContain(s.labels[locale]);
    const text = out.replace(/<[^>]+>/g, '');
    expect(text).toContain(locale === 'ar' ? 'توجد قيمة في حقل «الجوال»' : 'Mobile is filled in');
    expect(text).toContain(locale === 'ar' ? 'قيمة حقل «اسم الحملة» لا تساوي internal_test' : 'Campaign name is not internal_test');
    expect(out).toContain('<bdi>internal_test</bdi>');
    expect(render(locale, <SegmentList allowed rows={[]} />)).toContain(t.segments.empty);
  });
  it('words every operator, listing several values in the reader language', () => {
    const ops = Object.keys(t.op) as FilterOp[];
    const filters = ops.map((op) => ({ field: `f_${op}`, op, value: op.endsWith('in') ? ['a1', 'b2'] : op.startsWith('is_') ? undefined : 'a1' }));
    const out = render(locale, <SegmentList allowed rows={[{ ...marketing.segments[0], filters }]} />);
    for (const op of ops) expect(out).toContain(`<bdi>f_${op}</bdi>`);
    expect(out).toContain(`<bdi>${new Intl.ListFormat(locale, { type: 'disjunction' }).format(['a1', 'b2'])}</bdi>`);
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
  it('shows current consent apart from the records it replaced', () => {
    const out = render(locale, <Consent allowed records={consentRecords} />);
    expect(out).toContain(t.consent.current);
    expect(out).toContain(t.consent.earlier);
    expect(out).toContain(t.state.revoked);
    expect(render(locale, <Consent allowed records={[]} />)).toContain(t.consent.empty);
  });
});
