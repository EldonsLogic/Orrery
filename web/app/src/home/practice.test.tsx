// @vitest-environment jsdom
// WEB-062: Home, Reports and Departments of the judge's practice company. The fixture is a real answer of `figures()`
// (services/studio/practice/figures.py); the service is a fake and no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { BUSY_GAPS } from '../demo/patient';
import { messages, type Locale } from '../i18n';
import ReportsPage from '../app/(app)/reports/page';
import { DepartmentPage } from '../components/departments/DepartmentPage';
import { HomeView } from '../components/shell/HomeView';
import { SessionProvider } from '../components/shell/SessionProvider';
import { DepartmentsMessages, DepartmentsView } from '../components/departments/DepartmentsView';
import { ReportsMessages, ReportsView } from '../components/reports/ReportsView';
import { DEPARTMENTS_PATH } from '../departments/httpPort';
import { practiceFetch, practiceOn, readFigures, type Figures } from './practice';
import data from './practice.fixture.json';

const FIGURES_PATH = '/v1/demo/figures';
const pages = vi.hoisted(() => ({ group: 'practice' }));
vi.mock('../lib/demoPages', async (original) => {
  const real = await original<typeof import('../lib/demoPages')>();
  return { ...real, demoPageOf: (path: string) => (/^\/(home|reports|departments)\//.test(path) ? { path, group: pages.group, ready: true } : real.demoPageOf(path)) };
});
vi.mock('next/navigation', () => ({ usePathname: () => '/home/' }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const claims = { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 };
const session = { status: 'ready' as const, displayName: '', claims, memberships: [{ tenantId: 'demo', name: '', status: 'active' as const }] };
let root: Root | null = null;
let host: HTMLElement;
let fetched: ReturnType<typeof vi.fn>;
const replace = vi.fn();

const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const settle = () => act(async () => new Promise((r) => setTimeout(r, 30)));
async function mount(node: ReactNode, locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={session}>{node}</SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
  await settle();
  return host.textContent!;
}
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } })).violations.map((v) => v.id);
const shown = (value: string) => new Intl.NumberFormat('en', { minimumFractionDigits: 2 }).format(value as unknown as number);
const kpi = (id: string) => (data.home.kpis.find((k) => k.id === id)!.value as { amount: string }).amount;

beforeEach(() => {
  pages.group = 'practice';
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('scrollTo', () => undefined);
  Element.prototype.scrollIntoView = () => undefined; // jsdom has none
  fetched = vi.fn(async () => answer(data));
  vi.stubGlobal('fetch', fetched);
  replace.mockReset();
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

const onlyFigures = () => expect(fetched.mock.calls.map((c) => c[0])).toEqual(fetched.mock.calls.map(() => FIGURES_PATH));

describe('the three pages of the practice company', () => {
  it.each(['en', 'ar'] as const)('home shows the exact figures and what waits (%s)', async (locale) => {
    const out = await mount(<HomeView />, locale);
    const p = messages[locale].practiceHome;
    expect(out).toContain(p.line);
    expect(out).toContain(p.kpis.salesNet);
    expect(out).toContain(p.approvals.title);
    expect(out).toContain(p.kpis.receivablesVat);
    expect(out).toContain(p.approvals.vat);
    expect(host.querySelector('h1')!.textContent).toBe(p.welcome);
    if (locale === 'en') {
      expect(out).toContain(shown(kpi('sales_month')));
      expect(out).toContain(shown(kpi('receivables')));
      expect(out).toContain('Practice month: October 2026');
    }
    expect(host.querySelectorAll('ul[role="list"] li').length).toBe(data.home.kpis.length + Math.min(5, data.home.approvals.length));
    for (const never of [messages[locale].home.journey.title, messages[locale].home.status.live, messages[locale].home.approvals.empty, messages[locale].home.kpis.simulated]) {
      expect(out).not.toContain(never);
    }
    expect(host.querySelector('[data-status="drafted"]')).toBeNull();
    onlyFigures();
    expect(await axeClean()).toEqual([]);
  });

  it('names no VAT in a company without it', async () => {
    fetched.mockImplementation(async () => answer({ ...data, vatRegistered: false }));
    const out = await mount(<HomeView />);
    expect(out).toContain(messages.en.practiceHome.kpis.receivables);
    expect(out).not.toContain('VAT');
  });

  it('a first visit, with nothing approved, shows what waits beside the sales', async () => {
    const kpis = data.home.kpis.map((k) => (k.id === 'sales_month' ? { ...k, value: { amount: '0.00', currency: 'AED' }, waiting: { amount: '9604.68', currency: 'AED' } } : k));
    fetched.mockImplementation(async () => answer({ ...data, home: { ...data.home, kpis } }));
    const out = await mount(<HomeView />);
    // the same size as the zero, and again with the way to the decision
    const tile = [...host.querySelectorAll('li')].find((li) => li.textContent!.startsWith(messages.en.practiceHome.kpis.salesNet))!;
    const amounts = [...tile.querySelectorAll('[class*="kpiValue"]')];
    expect(amounts.map((a) => a.textContent)).toEqual([expect.stringContaining('0.00'), expect.stringContaining('9,604.68')]);
    expect(new Set(amounts.map((a) => a.className)).size).toBe(1);
    expect(tile.textContent).toContain(messages.en.practiceHome.entered);
    const call = host.querySelector('section[aria-labelledby="waiting-call"]')!;
    expect(call.textContent).toContain(`${data.waiting} items wait for your decision`);
    expect(call.textContent).toContain('9,604.68 AED of sales, before VAT, is not counted yet.');
    expect(call.querySelector('a[href^="/approvals"]')!.textContent).toBe('Approve what is waiting');
    expect(call.compareDocumentPosition(tile)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(out).not.toContain('NaN');
  });

  it.each([['home', () => <HomeView />], ['reports', () => <ReportsPage />], ['sales', () => <DepartmentPage dept="sales" />]] as Array<[string, () => ReactNode]>)(
    '%s says what waits with the way to approve it, and stops saying it when nothing does', async (_, page) => {
      for (const locale of ['en', 'ar'] as const) {
        fetched.mockImplementation(async () => answer(data));
        await mount(page(), locale);
        const p = messages[locale].practiceHome;
        const go = () => [...host.querySelectorAll('a')].find((a) => a.textContent === p.call.go);
        expect(go()!.getAttribute('href')).toMatch(/^\/approvals\/?$/);
        expect(go()!.closest('section')!.textContent).toContain(locale === 'en' ? `${data.waiting} items wait` : String(new Intl.NumberFormat('ar-u-nu-latn').format(data.waiting)));
        expect(await axeClean()).toEqual([]);
        fetched.mockImplementation(async () => answer({ ...data, waiting: 0, home: { ...data.home, approvals: [] } }));
        const out = await mount(page(), locale);
        expect(go()).toBeUndefined();
        expect(out).toContain(p.line);
      }
    });

  it('Refresh reads the figures again, and says so when it cannot', async () => {
    await mount(<DepartmentPage dept="sales" />);
    const press = async () => {
      await act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent === 'Refresh figures')!.click());
      await settle();
    };
    const homes = data.departments.homes;
    const changed = { ...homes.sales, figures: homes.sales.figures.map((f) => (f.unit === 'money' ? { ...f, value: '1234.56' } : f)) };
    fetched.mockImplementation(async () => answer({ ...data, waiting: 0, home: { ...data.home, approvals: [] }, departments: { ...data.departments, homes: { ...homes, sales: changed } } }));
    const before = fetched.mock.calls.length;
    await press();
    expect(fetched.mock.calls.length).toBe(before + 1);
    expect(host.textContent).toContain('1,234.56');
    expect(host.textContent).toContain(messages.en.practiceHome.line);
    expect(host.textContent).not.toContain(messages.en.practiceHome.call.go);
    fetched.mockImplementation(async () => answer({}, 500));
    await press();
    expect(host.querySelector('[role="alert"], [role="status"]')).toBeTruthy();
    expect(host.textContent).not.toContain('1,234.56');
  });

  it.each(['en', 'ar'] as const)('home and reports lead to the questions and the reminders, and say one thing about due dates (%s)', async (locale) => {
    const to = (href: string) => [...host.querySelectorAll('a')].filter((a) => a.getAttribute('href')!.replace(/\/?$/, '/') === href).map((a) => a.textContent);
    await mount(<HomeView />, locale);
    expect(to('/ask/')).toEqual([messages[locale].practiceHome.go.ask]); // one way there, not two
    expect(to('/reminders/')).toEqual([messages[locale].practiceHome.go.reminders]);
    for (const [url, block] of [['remind', messages[locale].practiceHome.remind], ['approvals', messages[locale].approvals.reminders]] as const) {
      expect(block.match(/<link>(.*)<\/link>/)![1], url).toBe(messages[locale].practiceReminders.title); // the name of the page
    }
    expect(messages[locale].practiceHome.aging).toMatch(locale === 'en' ? /Each invoice has its own due date/ : /لكل فاتورة تاريخ استحقاقها/);
  });

  it.each(['en', 'ar'] as const)('reports show the plan’s own reports for the practice month (%s)', async (locale) => {
    const out = await mount(<ReportsPage />, locale);
    const p = messages[locale].practiceHome;
    expect(out).toContain(p.line);
    expect(out).toContain(data.reports.reports[0]!.labels[locale]);
    expect(out).toContain(p.metrics.sales.revenue_net);
    expect(out).toContain(p.metrics.sales.order_count);
    if (locale === 'en') expect(out).toContain(shown(kpi('sales_month')));
    expect(host.querySelectorAll('select option')).toHaveLength(1);
    expect(out).toContain(p.everyReport);
    onlyFigures();
    expect(await axeClean()).toEqual([]);
  });

  it.each(['en', 'ar'] as const)('says which reports these are, and never that they are all of the plan’s (%s)', async (locale) => {
    expect(messages[locale].practiceHome.everyReport).not.toMatch(/every report|كل التقارير/);
    const out = await mount(<ReportsPage />, locale);
    expect(out).toContain(locale === 'en' ? 'Your plan can have more, such as stock on hand.' : 'قد تحتوي خطتك على تقارير أخرى، مثل المخزون المتوفر.');
    const owed = data.reports.reports.find((r) => r.id.includes('receivable'))!;
    await act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent!.includes(owed.labels[locale]))!.click());
    await settle();
    expect(host.textContent).toContain(messages[locale].practiceHome.aging);
    const link = host.querySelector<HTMLAnchorElement>('a[href^="/reminders"]')!;
    expect(link.textContent).toBe(messages[locale].practiceReminders.title);
    expect(link.className).toContain('inlineLink'); // our link colour, also in the dark theme
  });

  it('a report that cannot be read again names no other period, because there is none', async () => {
    await mount(<ReportsPage />);
    fetched.mockImplementation(async () => answer({}, 500));
    await act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent === 'Refresh figures')!.click());
    await settle();
    expect(host.textContent).toContain(messages.en.practiceHome.failedBody);
    expect(host.textContent).not.toContain('another period');
  });

  it.each(['en', 'ar'] as const)('a department shows its figures, queues and documents (%s)', async (locale) => {
    const p = messages[locale].practiceHome;
    const out = await mount(<DepartmentPage dept="sales" />, locale);
    expect(out).toContain(p.line);
    expect(out).toContain(p.metrics.sales.revenue_net);
    expect(out).toContain(p.queues.sales_invoices_waiting);
    const said = [...host.querySelectorAll('table tbody tr')].map((r) => r.lastElementChild!.textContent);
    expect(said).toEqual(data.departments.homes.sales.recent.map((r) => p.states[r.state_key as keyof typeof p.states])); // each document in its own words
    if (locale === 'en') expect(out).toContain(shown(kpi('sales_month')));
    expect(host.querySelector('section[aria-labelledby$="-attention"] a, table a')).toBeNull(); // only the quick links lead to lists
    onlyFigures();
    expect(await axeClean()).toEqual([]);
    const buying = await mount(<DepartmentPage dept="purchasing" />, locale);
    expect(buying).toContain(p.metrics.purchasing.spend_vat);
    expect(buying).toContain(p.metrics.finance.payables_outstanding_vat);
    expect(buying).not.toContain(messages[locale].practiceHome.metrics.sales.revenue_net);
    expect(await mount(<DepartmentPage dept="inventory" />, locale)).toContain(p.stock);
  });

  it('a department the plan lacks says so, in plain words', async () => {
    fetched.mockImplementation(async () => answer({ ...data, departments: { departments: ['sales'], homes: {} } }));
    const out = await mount(<DepartmentPage dept="purchasing" />);
    expect(out).toContain('Your plan has nothing for this department: Purchasing.');
    expect(out).not.toContain('role');
  });
});

describe('amounts while something waits', () => {
  it.each(['en', 'ar'] as const)('are each called entered, and only then (%s)', async (locale) => {
    const p = messages[locale].practiceHome;
    const tile = () => [...host.querySelectorAll('li')].find((li) => li.textContent!.startsWith(p.kpis.receivablesVat))!.textContent!;
    await mount(<HomeView />, locale);
    expect(tile()).toContain(p.entered);
    fetched.mockImplementation(async () => answer({ ...data, waiting: 0, home: { ...data.home, approvals: [] } }));
    await mount(<HomeView />, locale);
    expect(tile()).not.toContain(p.entered);
  });
});

describe('what customers owe in the end', () => {
  const after = { sum: '10084.92', less: '6722.02', rest: '3362.90' };
  const home = (part: unknown) => ({ ...data, home: { ...data.home, kpis: data.home.kpis.map((k) => (k.id === 'receivables' ? { ...k, after: part } : k)) } });
  const tile = (locale: Locale) => [...host.querySelectorAll('li')].find((li) => li.textContent!.startsWith(messages[locale].practiceHome.kpis.receivablesVat))!;
  const said = { en: 'Once you approve everything, customers owe 3,362.90: 10,084.92 less 6,722.02 of payments that wait.', ar: 'بعد موافقتك على كل شيء يبقى على العملاء 3,362.90: 10,084.92 ناقص 6,722.02 من الدفعات المنتظرة.' };
  const plain = (text: string) => text.replace(/[\u200e\u200f]/g, '');
  it.each(['en', 'ar'] as const)('is said beside the figure, as a sum (%s)', async (locale) => {
    fetched.mockImplementation(async () => answer(home(after)));
    await mount(<HomeView />, locale);
    expect(plain(tile(locale).textContent!)).toContain(said[locale]);
    expect([...tile(locale).querySelectorAll('p bdi')].map((b) => b.textContent)).toEqual(['3,362.90', '10,084.92', '6,722.02']);
    fetched.mockImplementation(async () => answer(home(undefined)));
    await mount(<HomeView />, locale);
    expect(tile(locale).querySelector('p')).toBeNull();
  });
  it('is not drawn from a sum that is no amount', async () => {
    fetched.mockImplementation(async () => answer(home({ ...after, less: 'much' })));
    expect(await mount(<HomeView />)).not.toContain('Once you approve everything');
    expect(tile('en').textContent).toContain(messages.en.practiceHome.partFailed);
  });
});

describe('a read that takes too long', () => {
  it('is given up when the page gives up on it', async () => {
    const serve = practiceFetch(data as unknown as Figures);
    const path = `${DEPARTMENTS_PATH}/sales`;
    expect((await serve(path)).status).toBe(200); // the figures the page loaded with
    fetched.mockImplementation((_path: string, init: RequestInit) => new Promise((_, stop) => init.signal?.addEventListener('abort', () => stop(init.signal!.reason))));
    const abort = new AbortController();
    const again = serve(path, { signal: abort.signal });
    abort.abort();
    expect((await again).status).toBe(503);
  });
});

describe('two reads of the figures at once', () => {
  it('never puts an older answer over a newer one', async () => {
    const fresh: number[] = [];
    const serve = practiceFetch(data as unknown as Figures, (d) => fresh.push(d.waiting));
    const paths = [`${DEPARTMENTS_PATH}/sales`, `${DEPARTMENTS_PATH}/sales`];
    await serve(paths[0]!); // the figures the page loaded with
    const sent: Array<(r: Response) => void> = [];
    fetched.mockImplementation(() => new Promise<Response>((done) => sent.push(done)));
    const older = serve(paths[0]!);
    const newer = serve(paths[1]!);
    const waiting = (n: number) => answer({ ...data, waiting: n, home: { ...data.home, approvals: data.home.approvals.slice(0, n) } });
    sent[1]!(waiting(1));
    await newer;
    sent[0]!(waiting(2));
    expect((await older).status).toBe(200);
    expect(fresh).toEqual([1]);
  });
});

describe('an empty notice', () => {
  const none = new Promise<never>(() => undefined); // the frame of the page is enough
  it.each([
    ['reports', (notice?: string) => <ReportsMessages><ReportsView port={{ list: () => none, run: () => none }} notice={notice} /></ReportsMessages>],
    ['departments', (notice?: string) => <DepartmentsMessages><DepartmentsView port={{ list: () => none, home: () => none }} notice={notice} /></DepartmentsMessages>],
  ] as const)('draws nothing on %s', async (_name, page) => {
    await mount(page());
    const without = host.innerHTML.replace(/(id|for|aria-[a-z]+by)="[^"]*"/g, '');
    await mount(page(''));
    expect(host.innerHTML.replace(/(id|for|aria-[a-z]+by)="[^"]*"/g, '')).toBe(without);
  });
});

describe('when there are no figures', () => {
  const pageList: Array<[string, () => ReactNode]> = [['home', () => <HomeView />], ['reports', () => <ReportsPage />], ['sales', () => <DepartmentPage dept="sales" />]];
  it.each(pageList)('%s: signed out goes to the sign-in page', async (_, page) => {
    vi.stubGlobal('location', { ...window.location, replace });
    fetched.mockImplementation(async () => answer({ error: { code: 'signed_out' } }, 401));
    await mount(page());
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
  it.each(pageList)('%s: before the approval it leads to Approval and shows no figure', async (_, page) => {
    fetched.mockImplementation(async () => answer({ error: { code: 'not_approved' } }, 409));
    const out = await mount(page());
    expect(out).toContain(messages.en.practiceHome.notApproved);
    expect(host.querySelector('a[href^="/approval"]')).toBeTruthy();
    expect(out).not.toContain('482,350');
    expect(out).not.toContain('184,250');
  });
  it.each(pageList)('%s: a refusal shows its own words, anything else offers to try again', async (_, page) => {
    fetched.mockImplementation(async () => answer({ error: { code: 'PRACTICE-PLAN', message: { en: 'This plan cannot be built.', ar: 'لا يمكن' } } }, 422));
    expect(await mount(page())).toContain('This plan cannot be built.');
    fetched.mockImplementation(async () => answer({ standIn: true }));
    expect(await mount(page())).toContain(messages.en.practiceHome.failed);
  });
  it.each(pageList)('%s: a busy service is asked again by itself, then its words and Try again are shown', async (_, page) => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    vi.spyOn(Math, 'random').mockReturnValue(0); // each wait is its gap, without the spread
    const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    host = document.body.appendChild(document.createElement('div'));
    root = createRoot(host);
    for (const [locale, words] of [['en', 'Many people are here now.'], ['ar', 'العرض مشغول الآن.']] as const) {
      fetched.mockReset().mockImplementation(async () => answer({ error: { code: 'busy', message: { en: 'Many people are here now.', ar: 'العرض مشغول الآن.' } } }, 429));
      await act(async () => root!.render(<NextIntlClientProvider key={locale} locale={locale} messages={messages[locale]} timeZone="UTC"><SessionProvider initial={session}>{page()}</SessionProvider></NextIntlClientProvider>));
      await pass(2100);
      expect(fetched).toHaveBeenCalledTimes(2);
      expect(host.textContent).not.toContain(words);
      for (const gap of BUSY_GAPS.slice(1)) await pass(gap);
      expect(fetched).toHaveBeenCalledTimes(BUSY_GAPS.length + 1);
      expect(host.textContent).toContain(words);
      expect(host.textContent).not.toContain(messages[locale].practiceHome.refused);
      expect([...host.querySelectorAll('button')].map((b) => b.textContent)).toContain(messages[locale].practiceHome.retry);
    }
    vi.useRealTimers();
  });
  it('refuses an answer that does not call itself a stand-in', async () => {
    for (const bad of [{ ...data, standIn: false }, { ...data, realSystemBuilt: true }, { ...data, currency: 'x' }, { ...data, waiting: data.waiting + 1 }]) {
      fetched.mockImplementation(async () => answer(bad));
      expect((await readFigures()).kind).toBe('error');
    }
  });
});

describe('everywhere else nothing changes', () => {
  const sample = async () => {
    await mount(<HomeView />);
    await mount(<ReportsPage />);
    await mount(<DepartmentPage dept="sales" />);
    expect(fetched.mock.calls.filter((c) => c[0] === FIGURES_PATH)).toEqual([]);
    expect(document.body.textContent).not.toContain(messages.en.practiceHome.line);
  };
  it('online while the page list still calls these pages a sample', async () => {
    pages.group = 'more';
    expect(practiceOn('/home/')).toBe(false);
    await sample();
  });
  it('in the local and live builds, whatever the page list says', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(practiceOn('/reports/')).toBe(false);
    await sample();
  });
});
