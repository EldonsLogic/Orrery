// WEB-006: server-render the screens in rtl and ltr (same approach as shell.test.tsx; no jsdom) plus model checks.
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { messages } from '../i18n';
import { listReports, ReportsMessages, ReportsView, ResultView, runReport } from '../components/reports/ReportsView';
import { fakePort, fixtureCurrency, fixtureDefinitions, fixturePeriods, INJECTION } from './fixture';
import { figureText } from './format';
import { createHttpReportsPort } from './httpPort';
import { reportMessages } from './messages';
import type { ReportResult, ReportsPort } from './types';

const keys = (o: unknown, p = ''): string[] =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) => (typeof v === 'object' && v !== null ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
const at = (o: unknown, path: string) => path.split('.').reduce<unknown>((a, k) => (a as Record<string, unknown> | undefined)?.[k], o);

const render = (node: ReactElement, locale: 'ar' | 'en') =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <ReportsMessages>{node}</ReportsMessages>
      </NextIntlClientProvider>
    </div>,
  );

const params = { period: '2026-11', as_of: '2026-11-30', currency: fixtureCurrency };
const run = async (id: string, roles = ['owner']) => {
  const a = await fakePort(roles).run(id, params);
  if (!a.ok) throw new Error(a.code);
  return a.result;
};

describe('report catalogue', () => {
  it('has the same keys in ar and en and no empty strings', () => {
    expect(keys(reportMessages.ar).sort()).toEqual(keys(reportMessages.en).sort());
    for (const l of ['ar', 'en'] as const) expect(JSON.stringify(reportMessages[l])).not.toContain('""');
  });
  it('has a plain sentence for every builder refusal code and no code shown in it', () => {
    for (const c of ['RPT-001', 'RPT-002', 'RPT-003', 'RPT-004', 'RPT-005', 'RPT-007'])
      for (const l of ['ar', 'en'] as const) expect(String(at(reportMessages[l], `errors.${c}`))).not.toMatch(/RPT/);
  });
  it('labels every fixture figure in both languages and never names the engine', async () => {
    for (const d of fixtureDefinitions)
      for (const r of (await run(d.id)).rows) for (const l of ['ar', 'en'] as const) expect(typeof at(reportMessages[l], r.label_key)).toBe('string');
    const word = new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i');
    expect(JSON.stringify(reportMessages)).not.toMatch(word);
  });
});

describe('a report of one branch', () => {
  it('names the branch with the figures, as plain text, and no other report has the line', async () => {
    const whole = await run('monthly_sales');
    const branch = { ar: `فرع ${INJECTION}`, en: `Riyadh ${INJECTION}` };
    for (const [l, words] of [['en', 'Records without a branch, or of a branch that is no longer in the setup, count only in the figure for the whole company'], ['ar', 'أما السجلات من دون فرع، أو لفرع لم يعد ضمن إعداد الشركة']] as const) {
      const html = render(<ResultView result={{ ...whole, branch }} kind="report" />, l);
      expect(html).toContain(words);
      expect(html).toContain(l === 'ar' ? 'فرع' : 'Riyadh');
      expect(html).not.toContain(INJECTION);
      expect(render(<ResultView result={whole} kind="report" />, l)).not.toContain(words);
    }
  });
  it('is refused whole when the name of the branch cannot be read', async () => {
    const whole = await run('monthly_sales');
    for (const branch of [null, 'riyadh', {}, { en: 'Riyadh' }, { ar: 1, en: 'Riyadh' }]) {
      const fetch = (async () => new Response(JSON.stringify({ ...whole, branch }), { status: 200 })) as unknown as typeof globalThis.fetch;
      expect(await createHttpReportsPort({ fetch }).run('monthly_sales', params)).toEqual({ ok: false, code: 'other' });
    }
  });
});

describe('fake port', () => {
  it('lists only reports the caller role may see and refuses the rest', async () => {
    expect((await fakePort(['accountant']).list()).map((d) => d.id)).toEqual(['monthly_sales']);
    expect(await fakePort(['accountant']).run('owner_dashboard', params)).toEqual({ ok: false, code: 'RPT-005' });
    expect((await fakePort(['sales_rep']).list())).toEqual([]);
  });
  it('answers per period and keeps money as a string', async () => {
    const r = await run('monthly_sales');
    expect(r.rows[0].value).toBe('184250.50');
    expect(await fakePort().run('monthly_sales', { ...params, period: '2000-01' })).toEqual({ ok: false, code: 'RPT-007' });
  });
});

describe('formatting', () => {
  it('keeps every digit of a decimal string and the grouping of the locale', () => {
    expect(figureText('184250.50', 'en', 'latn')).toBe('184,250.50');
    expect(figureText('1204000.00', 'ar', 'latn')).toBe('1,204,000.00');
    expect(figureText('9007199254740993.10', 'en', 'latn')).toBe('9,007,199,254,740,993.10');
    expect(figureText(42, 'en', 'latn')).toBe('42');
  });
});

describe('screens', () => {
  it('renders the loading state with a heading in Arabic (rtl) and English (ltr)', () => {
    const ar = render(<ReportsView port={fakePort()} />, 'ar');
    expect(ar).toContain(reportMessages.ar.title);
    expect(ar.startsWith('<div dir="rtl"')).toBe(true);
    expect(render(<ReportsView port={fakePort()} />, 'en')).toContain(reportMessages.en.title);
    for (const m of ar.matchAll(/style="([^"]*)"/g)) expect(m[1]).not.toMatch(/(?:^|[;\s-])(?:left|right)\s*:|text-align|float/i);
  });
  it('shows a report as a table with the computed figures and a dashboard as key figures', async () => {
    const rep = render(<ResultView result={await run('monthly_sales')} kind="report" />, 'en');
    expect(rep).toContain('<table');
    expect(rep).toContain('<caption');
    expect(rep).toContain('184,250.50');
    expect(rep).toContain('Sales revenue');
    expect(rep).toContain('Month of November 2026');
    const dash = render(<ResultView result={await run('owner_dashboard')} kind="dashboard" />, 'ar');
    expect(dash).not.toContain('<table');
    expect(dash).toContain('184,250.50');
    expect(dash).toContain(reportMessages.ar.kpi.group);
    expect(dash).toContain('SAR');
  });
  it('renders untrusted report names as plain text', async () => {
    const r: ReportResult = { ...(await run('monthly_sales')), labels: { ar: INJECTION, en: INJECTION } };
    const out = render(<ResultView result={r} kind="report" />, 'en');
    expect(out).not.toContain('<img');
    expect(out).not.toContain('<script');
    expect(out).toContain('&lt;img');
  });
  it('shows an unknown figure as a neutral label, never its key', async () => {
    const r = await run('monthly_sales');
    const out = render(<ResultView result={{ ...r, rows: [{ ...r.rows[0], label_key: 'metrics.nope' }] }} kind="report" />, 'en');
    expect(out).toContain(reportMessages.en.state.unknownLabel);
    expect(out).not.toContain('metrics.nope');
  });
  it('offers the periods of the fixture', () => {
    expect(fixturePeriods.length).toBeGreaterThan(1);
  });
});

describe('a failing port', () => {
  const broken: ReportsPort = { list: () => Promise.reject(new Error('offline')), run: () => Promise.reject(new Error('offline')) };
  it('turns a rejected run into the network error answer instead of staying on loading', async () => {
    expect(await runReport(broken, 'monthly_sales', params)).toEqual({ ok: false, code: 'network' });
  });
  it('turns a rejected list into null so the screen can show an error with Retry', async () => {
    expect(await listReports(broken)).toBeNull();
    expect((await listReports(fakePort()))?.length).toBeGreaterThan(0);
  });
  it('has plain messages in both languages, with a seconds count for the wait', () => {
    expect(reportMessages.en.errors.network).toMatch(/connection/);
    expect(reportMessages.en.errors.rate_limited).toMatch(/Too many requests/);
    expect(reportMessages.en.errors.bad_request).toMatch(/not accepted/);
    expect(reportMessages.ar.errors.rate_limited).toContain('الطلبات كثيرة');
    expect(reportMessages.ar.errors.bad_request).toContain('لم يُقبل');
    for (const l of ['ar', 'en'] as const) {
      expect(String(at(reportMessages[l], 'state.retryIn'))).toContain('{n, plural');
      expect(String(at(reportMessages[l], 'state.retryWait'))).toContain('{n, plural');
      expect(String(at(reportMessages[l], 'list.error')).length).toBeGreaterThan(0);
      expect(String(at(reportMessages[l], 'state.noPeriods')).length).toBeGreaterThan(0);
    }
  });
  it('does not throw when no periods are given', () => {
    expect(() => render(<ReportsView port={fakePort()} periods={[]} />, 'en')).not.toThrow();
  });
});
