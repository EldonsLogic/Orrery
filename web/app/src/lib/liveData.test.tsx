// @vitest-environment jsdom
// WEB-006, WEB-025: the HTTP adapters and the flag that selects them over the fixtures.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import ReportsPage from '../app/(app)/reports/page';
import { DepartmentPage } from '../components/departments/DepartmentPage';
import { SessionProvider } from '../components/shell/SessionProvider';
import { createHttpDepartmentsPort } from '../departments/httpPort';
import { fixtureHomes } from '../departments/fixture';
import { departmentMessages } from '../departments/messages';
import { messages } from '../i18n';
import { createHttpReportsPort } from '../reports/httpPort';
import { fakePort, fixtureDefinitions } from '../reports/fixture';
import { reportMessages } from '../reports/messages';
import { recentPeriods } from './liveData';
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
});

describe('retry button after a rate limit', () => {
  it('shows the countdown disabled, then enabled after the wait', async () => {
    vi.useFakeTimers();
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    const rate = { ok: false as const, code: 'rate_limited', retryAfter: 3 };
    const port = { list: async () => fixtureDefinitions, run: async () => rate };
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><ReportsMessages><ReportsView port={port} /></ReportsMessages></NextIntlClientProvider>));
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    const btn = () => [...host!.querySelectorAll('button')].find((b) => /Try again/.test(b.textContent ?? ''))!;
    expect(btn().disabled).toBe(true);
    expect(btn().textContent).toMatch(/Try again in 3 seconds/);
    expect(host!.querySelector('[role="status"]')?.textContent).toMatch(/3 seconds/);
    await act(async () => { await vi.advanceTimersByTimeAsync(3500); });
    expect(btn().disabled).toBe(false);
    expect(btn().textContent).toBe('Try again');
  });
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
