// WEB-029: the owner home renders from fixtures in both languages, scoped by role, with tokens only.
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { liveHome, simulatingHome } from '../../home/fixture';
import { shownTo } from '../../home/parts';
import type { Cash } from '../../home/practiceParts';
import { fixtureHomePort } from '../../home/port';
import type { HomeOverview } from '../../home/types';
import { HomeScreen, Sparkline } from './HomeScreen';

const render = (data: HomeOverview | null, locale: Locale = 'en', loading = false) =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <HomeScreen data={data} loading={loading} company="Sample Trading Co" person="Sample Person" />
      </NextIntlClientProvider>
    </div>,
  );
const text = (html: string) => html.replace(/<[^>]+>/g, '').replace(/&#x27;/g, "'");

describe('owner home (live)', () => {
  it('shows the greeting, company, date and live status', () => {
    const out = text(render(liveHome));
    expect(out).toContain('Welcome back, Sample Person');
    expect(out).toContain('Sample Trading Co');
    expect(out).toContain('Thursday, November 26, 2026');
    expect(out).toContain(messages.en.home.status.live);
    expect(out).toContain(messages.en.home.today.title);
    expect(out).not.toContain(messages.en.home.journey.title);
  });
  it('renders four KPI tiles with Western digits, the currency code and a word beside every change', () => {
    const out = text(render(liveHome));
    for (const k of ['sales_month', 'receivables', 'awaiting_approval', 'cash'] as const) expect(out).toContain(messages.en.home.kpis[k]);
    expect(out).toContain('SAR482,350.00');
    expect(out).toContain('Up 12.4%on last month');
    expect(out).toContain('Down 3.1%on last month');
    expect(out).toContain('3 overdue');
    expect(out).toContain('Oldest waiting 2 days');
  });
  it('lists each approval as drafted by the AI with a review action', () => {
    const html = render(liveHome);
    expect(html.match(/data-status="drafted"/g)).toHaveLength(liveHome.approvals.length);
    expect(html).toContain('aria-label="Review Purchase order PO\u20110142"');
    expect(text(html)).toContain('Nothing is entered until you approve.');
  });
  it('groups activity by day and isolates the Latin name', () => {
    const out = render(liveHome);
    expect(text(out)).toContain('Riyadh Home Market paid invoice INV\u20110459');
    expect(text(out)).toContain('Yesterday');
    expect(out).toContain('<bdi>Seshna</bdi> drafted 2 supplier payments');
  });
  it('uses one Coral mark, beside the Ask Seshna label', () => {
    const out = render(liveHome);
    expect(out.match(/_accent_/g)).toHaveLength(1);
    expect(out).toContain('role="search"');
  });
});

describe('owner home (not live, Arabic)', () => {
  it('shows the build journey instead of today, labels simulated figures and keeps Western digits', () => {
    const out = render(simulatingHome, 'ar');
    expect(out.startsWith('<div dir="rtl"')).toBe(true);
    expect(out).toContain(messages.ar.home.journey.title);
    expect(out).toContain('aria-current="step"');
    expect(out).toContain(messages.ar.home.kpis.simulated);
    expect(out).not.toContain('id="today-title"');
    expect(out).toContain('مؤسسة الخليج لمواد التغليف');
    expect(out).toContain('482,350');
    expect(out).not.toMatch(/[٠-٩]/);
  });
  it('keeps the header, Ask Seshna and shortcuts while loading', () => {
    const out = render(null, 'ar', true);
    expect(out).toContain(messages.ar.home.loading);
    expect(out).toContain('id="ask-input"');
    expect(out).not.toContain('id="kpi-title"');
  });
});

describe('review fixes (WEB-029 Lows)', () => {
  const older: HomeOverview = {
    ...liveHome,
    activity: [
      ...liveHome.activity,
      { id: 'ac-6', kind: 'approved', at: '2026-11-24T10:00:00Z', ref: 'PO-0130' },
      { id: 'ac-7', kind: 'drafted', at: '2026-11-23T10:00:00Z', count: 5 },
    ],
  };
  it('labels today and yesterday by word and earlier days by their date, once each', () => {
    const out = text(render(older));
    expect(out.match(/Yesterday/g)).toHaveLength(1);
    expect(out).toContain('Tuesday, November 24');
    expect(out).toContain('Monday, November 23');
  });
  it('draws no sparkline (and no NaN) for fewer than two points', () => {
    for (const values of [[5], []]) {
      const spark = renderToString(<Sparkline values={values} />);
      expect(spark).toBe('');
    }
    const one: HomeOverview = { ...liveHome, kpis: liveHome.kpis.map((k) => (k.trend ? { ...k, trend: [k.trend[0]] } : k)) };
    const html = render(one);
    expect(html).not.toContain('NaN');
    expect(html).not.toContain('<polyline');
  });
  it('gives the focusable KPI strip the token focus ring', () => {
    const sheet = readFileSync(join(__dirname, 'Home.module.css'), 'utf8');
    expect(sheet).toMatch(/\.tiles:focus-visible,?[^{]*\{[^}]*var\(--focus-ring-width\) solid var\(--color-primary\)/);
  });
  it('formats plural counts in the company number system, in both directions', () => {
    const fewAr: HomeOverview = { ...older, today: { ...liveHome.today!, payments: { ...liveHome.today!.payments, count: 3 } }, kpis: liveHome.kpis.map((k) => (k.oldestDays ? { ...k, oldestDays: 4 } : k)) };
    const western = text(render(fewAr, 'ar'));
    expect(western).toContain('3 دفعات');
    expect(western).toContain('أقدمها منذ 4 أيام');
    expect(western).toContain('5 دفعات موردين');
    expect(western).not.toMatch(/[٠-٩]/);
    const eastern = text(render({ ...fewAr, numberSystem: 'eastern_arabic' }, 'ar'));
    expect(eastern).toContain('٣ دفعات');
    expect(eastern).toContain('أقدمها منذ ٤ أيام');
    expect(eastern).toContain('٥ دفعات موردين');
    expect(eastern).toContain('٤٨٢٬٣٥٠');
    expect(text(render({ ...fewAr, numberSystem: 'eastern_arabic' }, 'en'))).toContain('٣ payments');
  });
});

describe('KPI detail', () => {
  it('draws sparklines for sales and cash only, decorative and unmirrored', () => {
    const html = render(liveHome);
    expect(html.match(/<polyline/g)).toHaveLength(2);
    const spark = renderToString(<Sparkline values={[1, 2, 3, 2, 4, 5]} />);
    expect(spark).toContain('aria-hidden="true"');
    expect(spark).toContain('points="0.0,30.0');
  });
  it('puts each change in a success or danger pill and Review as a small secondary button', () => {
    const html = render(liveHome);
    expect(html).toMatch(/_success_[^"]*"><span aria-hidden="true"[^>]*><svg[\s\S]*?Up 12\.4%/);
    expect(html).toMatch(/_danger_[^"]*"><span aria-hidden="true"[^>]*><svg[\s\S]*?Down 3\.1%/);
    expect(html.match(/class="_root_[^"]* _secondary_[^"]* _sm_[^"]*[^"]*" aria-label="Review/g)).toHaveLength(liveHome.approvals.length);
  });
});

describe('money and the approval list (WEB-062)', () => {
  const one = (amount: number | string, currency: string): HomeOverview => ({
    ...liveHome, today: null, activity: [], approvals: [], kpis: [{ id: 'sales_month', value: { amount, currency } }],
  });
  it('shows the exact amount with the decimals of its currency', () => {
    expect(text(render(one('9604.68', 'AED')))).toContain('9,604.68');
    expect(text(render(one(9604.68, 'AED')))).toContain('9,604.68');
    expect(text(render(one(12.5, 'SAR')))).toContain('SAR12.50');
    expect(text(render(one(1.5, 'KWD')))).toContain('1.500');
    expect(text(render(one('12345678901234.55', 'AED')))).toContain('12,345,678,901,234.55');
  });
  it('sets the currency before the figure in English and after it in Arabic', () => {
    expect(text(render(one('9604.68', 'AED')))).toContain('AED9,604.68');
    expect(text(render(one('9604.68', 'AED'), 'ar'))).toContain('9,604.68AED');
  });
  it('says nothing about what waits when that part is closed, and calls the practice figures entered so far', () => {
    const practice = { ...liveHome, practice: { state: 'ready' as const, period: '2026-11', vat: false, waiting: 3 }, cash: { value: { amount: '91.50', currency: 'SAR' } } as Cash };
    const tp = messages.en.practiceHome;
    const all = text(render(practice)), part = text(render(shownTo(['sales_month'], practice)));
    const count = /3 items wait/; // the notice above the figures
    expect(all).toMatch(count);
    expect(part).not.toMatch(count);
    for (const words of [tp.approvals.title, tp.kpis.waiting, tp.cash.title, 'Gulf Packaging']) expect(part).not.toContain(words);
    for (const words of [tp.approvals.title, tp.cash.title]) expect(all).toContain(words);
    // Also with nothing waiting: whether something does is not said, so the figure is not called complete.
    const none = { ...practice, practice: { ...practice.practice, waiting: 0 } };
    expect(text(render(none))).not.toContain(tp.entered);
    for (const o of [practice, none]) expect(text(render(shownTo(['sales_month'], o)))).toContain(tp.entered);
  });
  it('shows a kind it does not know as a plain waiting item', () => {
    const odd = { ...liveHome, approvals: [{ ...liveHome.approvals[0], kind: 'something_new', ref: 'X-1' }, { ...liveHome.approvals[1], kind: 'payment_in', ref: 'PAY-1' }] };
    const out = text(render(odd));
    expect(out).toContain('Waiting item X\u20111');
    expect(out).toContain('Payment received PAY\u20111');
  });
  it('says that nothing waits only when the count is zero', () => {
    const counted = (count: number): HomeOverview => ({ ...liveHome, approvals: [], kpis: [{ id: 'awaiting_approval', value: { count } }] });
    for (const locale of ['en', 'ar'] as const) {
      expect(text(render(counted(0), locale))).toContain(messages[locale].home.approvals.empty);
      expect(text(render(counted(3), locale))).not.toContain(messages[locale].home.approvals.empty);
    }
    expect(text(render(counted(3)))).toContain('3 items are waiting for you.');
    expect(text(render(counted(1)))).toContain('One item is waiting for you.');
  });
});

describe('home port', () => {
  it('knows only the overview of its own companies', async () => {
    const claims = { personId: 'p', tenantId: 'tenant-fixture-a', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    expect((await fixtureHomePort.overview(claims))?.buildState).toBe('live');
    expect(await fixtureHomePort.overview({ ...claims, tenantId: 'unknown' })).toBeNull();
  });
});

describe('home styles', () => {
  const sheet = readFileSync(join(__dirname, 'Home.module.css'), 'utf8');
  it('uses glass only on the Ask Seshna entry and tabular figures for numbers', () => {
    expect(sheet.match(/^\s+backdrop-filter: var\(--glass-filter\)/gm)).toHaveLength(1);
    expect(sheet).toMatch(/\.askField \{[^}]*var\(--glass-fill\)/);
    expect(sheet).toMatch(/\.figure \{[^}]*tabular-nums/);
    expect(sheet).not.toMatch(/\b\d+px\b/);
  });
});
