// @vitest-environment jsdom
// WEB-006, WEB-025: the HTTP adapters and the flag that selects them over the fixtures.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, useState, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import ReportsPage from '../app/(app)/reports/page';
import { DepartmentPage } from '../components/departments/DepartmentPage';
import { SessionProvider } from '../components/shell/SessionProvider';
import { DepartmentsMessages, DepartmentsView } from '../components/departments/DepartmentsView';
import { createHttpDepartmentsPort } from '../departments/httpPort';
import { fixtureHomes } from '../departments/fixture';
import { departmentMessages } from '../departments/messages';
import { messages } from '../i18n';
import { createHttpReportsPort } from '../reports/httpPort';
import { fakePort, fixtureDefinitions } from '../reports/fixture';
import { figureText } from '../reports/format';
import { reportMessages } from '../reports/messages';
import { ListRefused, recentPeriods, useCooldown } from './liveData';
import type { DepartmentsPort, HomeAnswer } from '../departments/types';
import type { ReportsPort } from '../reports/types';
import { ReportsMessages, ReportsView } from '../components/reports/ReportsView';
import type { SessionState } from './session';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const reply = (body: unknown, status = 200) => vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
const params = { period: '2026-11', as_of: '2026-11-30', currency: 'SAR' };
const goodResult = async () => {
  const a = await fakePort().run('monthly_sales', params);
  if (!a.ok) throw new Error(a.code);
  return a.result;
};

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  vi.useRealTimers();
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('reports over HTTP', () => {
  it('asks a same-origin path with the cookie only: no token, role, tenant or currency', async () => {
    const fetch = reply(await goodResult());
    expect((await createHttpReportsPort({ fetch }).run('monthly_sales', params)).ok).toBe(true);
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/v1/reports/run');
    expect(init).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store' });
    expect(JSON.parse(String(init.body))).toEqual({ report_id: 'monthly_sales', period: '2026-11', as_of: '2026-11-30' });
    expect(Object.keys(init.headers as object).map((k) => k.toLowerCase())).not.toContain('authorization');
  });
  it('maps refusals to closed codes', async () => {
    const run = (status: number, body: unknown = {}) => createHttpReportsPort({ fetch: reply(body, status) }).run('monthly_sales', params);
    expect(await run(401)).toEqual({ ok: false, code: 'denied' });
    expect(await run(403)).toEqual({ ok: false, code: 'denied' });
    expect(await run(403, { code: 'RPT-005' })).toEqual({ ok: false, code: 'RPT-005' });
    expect(await run(500, { code: 'secret internal text' })).toEqual({ ok: false, code: 'other' });
  });
  it('keeps bad_request and rate_limited, with a Retry-After in whole seconds', async () => {
    const run = (status: number, body: unknown, headers: Record<string, string> = {}) =>
      createHttpReportsPort({ fetch: vi.fn(async () => new Response(JSON.stringify(body), { status, headers })) }).run('monthly_sales', params);
    expect(await run(400, { code: 'bad_request' })).toEqual({ ok: false, code: 'bad_request' });
    expect(await run(415, { code: 'bad_request' })).toEqual({ ok: false, code: 'bad_request' });
    expect(await run(429, { code: 'rate_limited' }, { 'retry-after': '30' })).toEqual({ ok: false, code: 'rate_limited', retryAfter: 30 });
    expect(await run(429, { code: 'rate_limited' })).toEqual({ ok: false, code: 'rate_limited' });
    // A date, a huge number or text is not a wait the screen can honour.
    expect(await run(429, { code: 'rate_limited' }, { 'retry-after': 'Wed, 21 Oct 2026 07:28:00 GMT' })).toEqual({ ok: false, code: 'rate_limited' });
    expect(await run(429, { code: 'rate_limited' }, { 'retry-after': '99999' })).toEqual({ ok: false, code: 'rate_limited', retryAfter: 300 });
    expect(await run(500, { code: 'rate_limited' }, { 'retry-after': '5' })).toEqual({ ok: false, code: 'rate_limited', retryAfter: 5 });
  });
  it('refuses a malformed or foreign body whole', async () => {
    const good = await goodResult();
    const bad = [
      null,
      { ...good, report_id: 'owner_dashboard' },
      { ...good, rows: [{ ...good.rows[0], value: 184250.5 }] },
      { ...good, rows: [{ ...good.rows[0], value: '12; drop' }] },
      { ...good, rows: [{ ...good.rows[0], display: 'html' }] },
      { ...good, rows: [{ ...good.rows[0], params: { period: 'x' } }] },
      { ...good, rows: [{ ...good.rows[0], params: { as_of: '2026-13-01' } }] },
    ];
    for (const b of bad) expect(await createHttpReportsPort({ fetch: reply(b) }).run('monthly_sales', params)).toEqual({ ok: false, code: 'other' });
  });
  it('lists definitions, and rejects when the list cannot be trusted', async () => {
    const list = await createHttpReportsPort({ fetch: reply({ reports: fixtureDefinitions }) }).list();
    expect(list.map((d) => d.id)).toEqual(['monthly_sales', 'owner_dashboard']);
    await expect(createHttpReportsPort({ fetch: reply({ reports: [{ id: '../x' }] }) }).list()).rejects.toThrow();
    await expect(createHttpReportsPort({ fetch: reply({}, 401) }).list()).rejects.toThrow();
  });
  it('says that the list is cut only when the server says so', async () => {
    const cut = vi.fn();
    await createHttpReportsPort({ fetch: reply({ reports: fixtureDefinitions }) }).list(cut);
    expect(cut).not.toHaveBeenCalled();
    await createHttpReportsPort({ fetch: reply({ reports: fixtureDefinitions, more: true }) }).list(cut);
    expect(cut).toHaveBeenCalledTimes(1);
    await expect(createHttpReportsPort({ fetch: reply({ reports: fixtureDefinitions, more: 'yes' }) }).list()).rejects.toThrow();
  });
});

const mountAt = async (el: ReactElement) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(el));
  await act(async () => { await vi.advanceTimersByTimeAsync(10); });
};
const inReports = (port: ReportsPort, locale: 'en' | 'ar' = 'en') => (
  <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><ReportsMessages><ReportsView port={port} /></ReportsMessages></NextIntlClientProvider>
);
const inDepartments = (port: DepartmentsPort, locale: 'en' | 'ar' = 'en') => (
  <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><DepartmentsMessages><DepartmentsView port={port} department="sales" /></DepartmentsMessages></NextIntlClientProvider>
);
const retryBtn = (label: RegExp) => [...host!.querySelectorAll('button')].find((b) => label.test(b.textContent ?? ''))!;
const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

describe('a cut list of reports', () => {
  it.each([['en', 'This list shows the first 2 reports; there are more.'], ['ar', 'تعرض هذه القائمة أول 2 من التقارير، وهناك تقارير أخرى.']] as const)('is said above the list in %s, and only then', async (locale, words) => {
    vi.useFakeTimers();
    const run = async () => ({ ok: false as const, code: 'other' });
    await mountAt(inReports({ list: async (onCut) => { onCut?.(); return fixtureDefinitions; }, run }, locale));
    expect(host!.querySelector('nav')?.textContent).toContain(words);
    await act(async () => root!.unmount());
    host!.remove();
    await mountAt(inReports({ list: async () => fixtureDefinitions, run }, locale));
    expect(host!.querySelectorAll('nav li')).toHaveLength(2);
    expect(host!.querySelector('nav')?.textContent).not.toContain(words);
  });
});

describe('retry button after a rate limit', () => {
  const rate = { ok: false as const, code: 'rate_limited', retryAfter: 3 };
  it('keeps the button label fixed, ticks only in a timer that is not announced, and clears the line after the wait', async () => {
    vi.useFakeTimers();
    await mountAt(inReports({ list: async () => fixtureDefinitions, run: async () => rate }));
    expect(retryBtn(/Try again/).disabled).toBe(true);
    expect(retryBtn(/Try again/).textContent).toBe('Try again');
    const status = () => host!.querySelector('[role="alert"] [role="status"]');
    const timer = () => host!.querySelector('[role="timer"]');
    expect(status()?.textContent).toMatch(/in 3 seconds/);
    expect(timer()?.getAttribute('aria-live')).toBe('off');
    expect(timer()?.textContent).toMatch(/Try again in 3 seconds/);
    // Nothing in the live regions (alert, status) changes while the seconds tick.
    const live = () => [...host!.querySelectorAll('[role="alert"], [role="status"]')].map((n) => (n.querySelector('[role="timer"]') ? n.textContent!.replace(timer()!.textContent!, '') : n.textContent));
    const before = live();
    await tick(1100);
    expect(timer()?.textContent).toMatch(/Try again in 2 seconds/);
    expect(live()).toEqual(before);
    await tick(2500);
    expect(retryBtn(/Try again/).disabled).toBe(false);
    expect(status()).toBeNull();
    expect(timer()).toBeNull();
  });
  it('waits on the reports list too, and sends no request while waiting', async () => {
    vi.useFakeTimers();
    const fetch = vi.fn(async () => new Response(JSON.stringify({ code: 'rate_limited' }), { status: 429, headers: { 'retry-after': '30' } }));
    const port = createHttpReportsPort({ fetch });
    await mountAt(inReports(port));
    expect(host!.textContent).toMatch(/Too many requests/);
    expect(host!.textContent).not.toMatch(/Check your connection/);
    expect(retryBtn(/Try again/).disabled).toBe(true);
    for (let i = 0; i < 3; i++) await act(async () => retryBtn(/Try again/).click());
    expect(fetch).toHaveBeenCalledTimes(1);
    await tick(30_500);
    await act(async () => retryBtn(/Try again/).click());
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it('a 429 in the gateway shape is still a rate limit; a long Retry-After is capped', async () => {
    const run = (headers: Record<string, string>) =>
      createHttpReportsPort({ fetch: vi.fn(async () => new Response(JSON.stringify({ error: { message: 'x' } }), { status: 429, headers })) }).run('monthly_sales', params);
    expect(await run({ 'retry-after': '9999999999' })).toEqual({ ok: false, code: 'rate_limited', retryAfter: 300 });
    expect(await run({})).toEqual({ ok: false, code: 'rate_limited' });
  });
  it('shows the departments list and home failures in plain Arabic and English, with the wait', async () => {
    vi.useFakeTimers();
    for (const locale of ['en', 'ar'] as const) {
      const m = departmentMessages[locale].errors;
      const home = (r: HomeAnswer): DepartmentsPort => ({ list: async () => ['sales'], home: async () => r });
      await mountAt(inDepartments(home({ ok: false, code: 'rate_limited', retryAfter: 4 }), locale));
      expect(host!.textContent).toContain(m.rate_limited);
      expect(host!.querySelector('[role="timer"]')).not.toBeNull();
      expect(host!.querySelector('button[disabled]')).not.toBeNull();
      act(() => root!.unmount()); host!.remove();
      for (const code of ['bad_request', 'DEP-003'] as const) {
        await mountAt(inDepartments(home({ ok: false, code }), locale));
        expect(host!.textContent).toContain(m[code]);
        expect(host!.textContent).not.toContain(m.other);
        expect(host!.querySelector('button[disabled]')).toBeNull();
        act(() => root!.unmount()); host!.remove();
      }
      const listFail: DepartmentsPort = { list: () => Promise.reject(new ListRefused('rate_limited', 5)), home: async () => ({ ok: false, code: 'other' }) };
      await mountAt(inDepartments(listFail, locale));
      expect(host!.textContent).toContain(m.rate_limited);
      expect(host!.querySelector('button[disabled]')).not.toBeNull();
      act(() => root!.unmount()); host!.remove();
    }
  });
  it('the department adapter keeps DEP-003 and passes Retry-After on a list', async () => {
    expect(await createHttpDepartmentsPort({ fetch: reply({ code: 'DEP-003' }, 503) }).home('sales')).toEqual({ ok: false, code: 'DEP-003' });
    const f = vi.fn(async () => new Response(JSON.stringify({ code: 'rate_limited' }), { status: 429, headers: { 'retry-after': '7' } }));
    await expect(createHttpDepartmentsPort({ fetch: f }).list()).rejects.toMatchObject({ code: 'rate_limited', retryAfter: 7 });
  });
});

it('a last tick of the old wait does not bring it back after the wait ends early', async () => {
  const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  const real = globalThis.setInterval;
  let oldTick = () => {};
  const timers = vi.spyOn(globalThis, 'setInterval').mockImplementation(((f: () => void, ms: number) => { oldTick = f; return real(f, ms); }) as never);
  let end = () => {};
  const Probe = () => {
    const [seconds, setSeconds] = useState<number | undefined>(5);
    end = () => setSeconds(undefined);
    return <p>{useCooldown(seconds)}</p>;
  };
  const box = document.createElement('div');
  const r = createRoot(box);
  await act(async () => r.render(<Probe />));
  env.IS_REACT_ACT_ENVIRONMENT = false; // act() would run the effects before the tick
  try {
    await new Promise<void>((done) => {
      const seen = new MutationObserver(() => { seen.disconnect(); oldTick(); done(); });
      seen.observe(box, { childList: true, subtree: true, characterData: true });
      end();
    });
    await new Promise((ok) => setTimeout(ok, 20));
  } finally {
    env.IS_REACT_ACT_ENVIRONMENT = true;
    timers.mockRestore();
  }
  expect(box.textContent).toBe('0');
  await act(async () => r.unmount());
});

describe('departments over HTTP', () => {
  const sales = fixtureHomes.find((h) => h.id === 'sales')!;
  it('reads the list and one home', async () => {
    expect(await createHttpDepartmentsPort({ fetch: reply({ departments: ['sales'] }) }).list()).toEqual(['sales']);
    const fetch = reply(sales);
    const a = await createHttpDepartmentsPort({ fetch }).home('sales');
    expect(a.ok && a.home.figures).toEqual(sales.figures);
    expect((fetch.mock.calls[0] as unknown as [string])[0]).toBe('/v1/departments/sales');
  });
  it('fails closed on refusals and bad bodies', async () => {
    const home = (b: unknown, s = 200) => createHttpDepartmentsPort({ fetch: reply(b, s) }).home('sales');
    expect(await home({}, 403)).toEqual({ ok: false, code: 'denied' });
    expect(await home({ ...sales, id: 'purchasing' })).toEqual({ ok: false, code: 'other' });
    expect(await home({ ...sales, attention: [{ key: 'x', entity: '../../login', count: 1 }] })).toEqual({ ok: false, code: 'other' });
    expect(await home({ ...sales, figures: [{ ...sales.figures[0], basis: { period: 123, as_of: '2026-11-30' } }] })).toEqual({ ok: false, code: 'other' });
    await expect(createHttpDepartmentsPort({ fetch: reply({ departments: ['payroll'] }) }).list()).rejects.toThrow();
  });
  it('turns a request that never answers into the network error', async () => {
    const fetch = vi.fn((_u: unknown, init?: RequestInit) => new Promise<Response>((_, no) => init!.signal!.addEventListener('abort', () => no(new Error('aborted')))));
    expect(await createHttpDepartmentsPort({ fetch, timeoutMs: 5 }).home('sales')).toEqual({ ok: false, code: 'network' });
  });
});

describe('money decimals', () => {
  const run = async (value: string) => {
    const result = await goodResult();
    const row = { ...result.rows.find((r) => r.unit === 'money')!, value };
    return createHttpReportsPort({ fetch: reply({ ...result, rows: [row] }) }).run('monthly_sales', params);
  };
  it.each(['12.50', '12.1234', '12.12345', '-12.123456'])('accepts %s and shows every digit', async (value) => {
    expect(await run(value)).toMatchObject({ ok: true, result: { rows: [{ value }] } });
    expect(figureText(value, 'en', 'latn')).toBe(value);
  });
  it('refuses a seventh decimal', async () => {
    expect(await run('12.1234567')).toEqual({ ok: false, code: 'other' });
  });
});

describe('periods', () => {
  it('offers the last twelve months, the current one as of today', () => {
    const p = recentPeriods(new Date('2027-01-15T10:00:00Z'));
    expect(p).toHaveLength(12);
    expect(p[0]).toEqual({ period: '2027-01', as_of: '2027-01-15' });
    expect(p[1]).toEqual({ period: '2026-12', as_of: '2026-12-31' });
  });
});

async function mount(node: ReactElement, initial?: SessionState) {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <SessionProvider initial={initial}>{node}</SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
}

describe('page data source', () => {
  for (const [name, node, catalogue] of [
    ['reports', <ReportsPage key="r" />, reportMessages.en],
    ['department', <DepartmentPage key="d" dept="sales" />, departmentMessages.en],
  ] as const) {
    it(`${name}: shows sample data by default and calls nothing`, async () => {
      const fetch = reply({});
      vi.stubGlobal('fetch', fetch);
      await mount(node);
      expect(host!.textContent).toContain(catalogue.sampleNotice);
      expect(fetch).not.toHaveBeenCalled();
    });
    it(`${name}: with the flag on, calls the server and shows no sample data when it refuses`, async () => {
      vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
      const fetch = reply({}, 401);
      vi.stubGlobal('fetch', fetch);
      await mount(node);
      expect(fetch).toHaveBeenCalled();
      expect(host!.textContent).not.toContain(catalogue.sampleNotice);
      expect(host!.querySelector('table')).toBeNull();
    });
    it(`${name}: fetches nothing without a signed-in session`, async () => {
      vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
      const fetch = reply({});
      vi.stubGlobal('fetch', fetch);
      await mount(node, { status: 'signedOut' });
      expect(fetch).not.toHaveBeenCalled();
    });
  }
});
