// @vitest-environment jsdom
// WEB-006, WEB-025: what the two pages show on a refused list, a workspace switch and other live-mode cases.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import ReportsPage from '../app/(app)/reports/page';
import { DepartmentPage } from '../components/departments/DepartmentPage';
import { SessionProvider, useSession } from '../components/shell/SessionProvider';
import { fixtureHomes } from '../departments/fixture';
import { createHttpDepartmentsPort } from '../departments/httpPort';
import { departmentMessages } from '../departments/messages';
import { messages } from '../i18n';
import { fixtureData } from '../records/fixture/rows';
import { demoSave } from '../records/demoStore';
import { fakePort, fixtureDefinitions } from '../reports/fixture';
import { createHttpReportsPort } from '../reports/httpPort';
import { reportMessages } from '../reports/messages';
import { identityOf } from './liveData';
import { fixtureSession, type SessionState } from './session';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const params = { period: '2026-11', as_of: '2026-11-30', currency: 'SAR' };
const goodResult = async () => {
  const a = await fakePort().run('monthly_sales', params);
  if (!a.ok) throw new Error(a.code);
  return a.result;
};
const sales = fixtureHomes.find((h) => h.id === 'sales')!;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

let switchTo: (tenant: string) => Promise<void>;
function Switcher() {
  switchTo = useSession().switchWorkspace;
  return null;
}

async function mount(node: ReactElement, initial?: SessionState, locale: 'en' | 'ar' = 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={initial}>
          <Switcher />
          {node}
        </SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
}

const pages = [
  ['reports', () => <ReportsPage />, reportMessages],
  ['department', () => <DepartmentPage dept="sales" />, departmentMessages],
] as const;

describe('a refused list', () => {
  for (const [name, page, catalogue] of pages) {
    for (const locale of ['en', 'ar'] as const) {
      it(`${name} (${locale}): a signed-out person is asked to sign in again`, async () => {
        vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
        vi.stubGlobal('fetch', vi.fn(async () => json({}, 401)));
        await mount(page(), undefined, locale);
        const c = catalogue[locale];
        expect(host!.textContent).toContain(c.errors.denied);
        expect(host!.textContent).not.toContain(c.errors.network);
        expect(host!.textContent).not.toContain('list' in c ? c.list.error : c.listError);
        expect(host!.querySelector('button')).toBeNull();
        expect(host!.querySelector('[data-page-state]')?.getAttribute('data-page-state')).toBe('error'); // QA-014
      });
    }
    it(`${name}: a server fault still offers to try again`, async () => {
      vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
      vi.stubGlobal('fetch', vi.fn(async () => json({}, 500)));
      await mount(page());
      const c = catalogue.en;
      expect(host!.textContent).toContain('list' in c ? c.list.error : c.listError);
      expect(host!.textContent).not.toContain(c.errors.denied);
    });
  }
});

describe('reports in the local demo', () => {
  // The address alone, as the demo host's printed command sets it.
  const demo = (token: string) => {
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://127.0.0.1:8766');
    vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', token);
  };

  it('reads the demo host with the demo token and no cookie', async () => {
    demo('demo-token');
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => json({ reports: fixtureDefinitions }));
    vi.stubGlobal('fetch', fetch);
    await mount(<ReportsPage />);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe('http://127.0.0.1:8766/v1/reports');
    expect(init).toMatchObject({ credentials: 'omit', headers: { authorization: 'Bearer demo-token' } });
    expect(host!.textContent).toContain(messages.en.records.demo.liveReportsNote);
  });

  it('keeps the draft orders line beside the host figures, and names their source', async () => {
    demo('demo-token');
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-11-30T10:00:00Z'));
    const scope = fixtureSession.status === 'ready' ? fixtureSession.claims.tenantId : '';
    const customer = fixtureData.rows.customer![0]!.id;
    const item = fixtureData.rows.item![0]!.id;
    expect(demoSave(scope, 'sales_order', undefined, { customer, order_date: '2026-11-15', demo_item: item, demo_qty: '2' })).not.toBeNull();
    const result = await goodResult();
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url) => json(url.endsWith('/run') ? result : { reports: fixtureDefinitions }));
    vi.stubGlobal('fetch', fetch);
    await mount(<ReportsPage />);
    expect(fetch.mock.calls.map((c) => c[0])).toContain('http://127.0.0.1:8766/v1/reports/run');
    expect(host!.querySelector('[data-testid="draft-orders"]')?.textContent).toContain('Draft orders dated');
    expect(host!.textContent).toContain(messages.en.records.demo.liveReportsNote);
    sessionStorage.clear();
  });

  it('leaves department screens on sample data', async () => {
    demo('demo-token');
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    await mount(<DepartmentPage dept="sales" />);
    expect(fetch).not.toHaveBeenCalled();
    expect(host!.textContent).toContain(departmentMessages.en.sampleNotice);
  });

  it('shows an error, never sample data, when the host fails', async () => {
    demo('demo-token');
    vi.stubGlobal('fetch', vi.fn(async () => json({}, 500)));
    await mount(<ReportsPage />);
    expect(host!.textContent).toContain(reportMessages.en.list.error);
    expect(host!.textContent).not.toContain('Owner dashboard');
  });

  it('sends nothing without a token', async () => {
    demo('');
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    await mount(<ReportsPage />);
    expect(fetch).not.toHaveBeenCalled();
    expect(host!.textContent).toContain(reportMessages.en.list.error);
  });
});

/** The old tenant's lists answer, its figures are held back, and nothing answers after the switch. */
function heldFetch(list: unknown) {
  let switched = false;
  const held: Array<(r: Response) => void> = [];
  const fetch = vi.fn((url: string) => {
    if (!switched && (url === '/v1/reports' || url === '/v1/departments')) return Promise.resolve(json(list));
    return new Promise<Response>((done) => held.push(done));
  });
  return { fetch, switchNow: () => { switched = true; return [...held]; } };
}

describe('a workspace switch while calls are pending', () => {
  it('reports: drops the old names and ignores the old figures', async () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-11-30T10:00:00Z'));
    const { fetch, switchNow } = heldFetch({ reports: fixtureDefinitions });
    vi.stubGlobal('fetch', fetch);
    await mount(<ReportsPage />);
    expect(host!.textContent).toContain('Owner dashboard');
    const old = switchNow();
    expect(old).toHaveLength(1);
    await act(() => switchTo('tenant-fixture-b'));
    const result = await goodResult();
    await act(async () => old[0](json(result)));
    expect(host!.textContent).not.toContain('Monthly sales report');
    expect(host!.textContent).not.toContain('Owner dashboard');
    expect(host!.textContent).not.toContain('184,250');
  });
  it('department: drops the old tabs and ignores the old figures', async () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
    const { fetch, switchNow } = heldFetch({ departments: ['sales', 'purchasing'] });
    vi.stubGlobal('fetch', fetch);
    await mount(<DepartmentPage dept="sales" />);
    const tabs = () => host!.querySelectorAll('nav a').length;
    expect(tabs()).toBe(2);
    const old = switchNow();
    expect(old).toHaveLength(1);
    await act(() => switchTo('tenant-fixture-b'));
    await act(async () => old[0](json(sales)));
    expect(tabs()).toBe(0);
    expect(host!.textContent).not.toContain('184,250');
    expect(host!.querySelector('table')).toBeNull();
  });
});

describe('sample data', () => {
  it('follows the roles of the session', async () => {
    if (fixtureSession.status !== 'ready') throw new Error('fixture');
    const accountant: SessionState = { ...fixtureSession, claims: { ...fixtureSession.claims, roles: ['accountant'] } };
    await mount(<ReportsPage />, accountant);
    expect(host!.textContent).toContain('Monthly sales report');
    expect(host!.textContent).not.toContain('Owner dashboard');
  });
});

describe('live mode', () => {
  it.each([['en', 'This list shows the first 2 reports; there are more.'], ['ar', 'تعرض هذه القائمة أول 2 من التقارير، وهناك تقارير أخرى.']] as const)('says on the page in %s that the list is cut, only when the server says so', async (locale, words) => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
    vi.stubGlobal('fetch', heldFetch({ reports: fixtureDefinitions, more: true }).fetch);
    await mount(<ReportsPage />, undefined, locale);
    expect(host!.querySelector('nav')?.textContent).toContain(words);
    await act(async () => root!.unmount());
    host!.remove();
    vi.stubGlobal('fetch', heldFetch({ reports: fixtureDefinitions }).fetch);
    await mount(<ReportsPage />, undefined, locale);
    expect(host!.querySelectorAll('nav li')).toHaveLength(2);
    expect(host!.querySelector('nav')?.textContent).not.toContain(words);
  });
  it('offers the months counted from the day it is opened', async () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2027-03-15T10:00:00Z'));
    vi.stubGlobal('fetch', heldFetch({ reports: fixtureDefinitions }).fetch);
    await mount(<ReportsPage />);
    const values = [...host!.querySelectorAll('option')].map((o) => o.value);
    expect(values).toHaveLength(12);
    expect(values[0]).toBe('2027-03');
    expect(values[11]).toBe('2026-04');
  });
  it('has no links to the sample record screens', async () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_DATA', '1');
    vi.stubGlobal('fetch', vi.fn(async (url: string) => json(url === '/v1/departments' ? { departments: ['sales'] } : sales)));
    await mount(<DepartmentPage dept="sales" />);
    expect(host!.querySelector('table')).not.toBeNull();
    expect(host!.querySelector('a[href^="/records/"]')).toBeNull();
  });
  it('tells two people in one workspace apart', () => {
    const c = { personId: 'a', tenantId: 't', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    expect(identityOf(c)).not.toBe(identityOf({ ...c, personId: 'b' }));
  });
});

describe('answers that must be refused', () => {
  it('a figure for another month or day than the one asked for', async () => {
    const good = await goodResult();
    for (const p of [{ period: '2026-10' }, { as_of: '2026-10-31' }]) {
      const body = { ...good, rows: [{ ...good.rows[0], params: p }] };
      const port = createHttpReportsPort({ fetch: vi.fn(async () => json(body)) });
      expect(await port.run('monthly_sales', params)).toEqual({ ok: false, code: 'other' });
    }
  });
  it('a label key that names a group of messages', async () => {
    const good = await goodResult();
    const report = createHttpReportsPort({ fetch: vi.fn(async () => json({ ...good, rows: [{ ...good.rows[0], label_key: 'metrics.sales' }] })) });
    expect(await report.run('monthly_sales', params)).toEqual({ ok: false, code: 'other' });
    const home = createHttpDepartmentsPort({ fetch: vi.fn(async () => json({ ...sales, figures: [{ ...sales.figures[0], label_key: 'metrics.sales' }] })) });
    expect(await home.home('sales')).toEqual({ ok: false, code: 'other' });
  });
  it('an answer cut off halfway is a network error', async () => {
    const cut = () => new Response(new ReadableStream({ start: (c) => c.error(new TypeError('terminated')) }), { status: 200 });
    const port = createHttpReportsPort({ fetch: vi.fn(async () => cut()) });
    expect(await port.run('monthly_sales', params)).toEqual({ ok: false, code: 'network' });
  });
});
