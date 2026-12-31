// @vitest-environment jsdom
// WEB-062: stock, bank and cash, who owes how long and the rest of Home and Departments of the judge's practice company.
// The fixtures are real answers of `figures()` of services/studio/practice, written with the code of the commit they stand in,
// for the sample plan of the United Arab Emirates: `before` (nothing approved), `ordered` (only the waiting purchase order
// PO-0001 approved), `after` (all approved), `novat`, `one` and `fifty` branches, and `late` (payment terms of 7 days). The
// service is a fake. When an answer changes, write the fixture again, from the root of the repo:
//   PYTHONPATH=.:services:services/studio/tests:services/discovery:services/discovery/templates \
//   uv run --no-project --python 3.11 --with-requirements services/blueprint/requirements.txt --with 'pydantic>=2' --with pytest \
//   python -c "import sys, test_practice_stock as t; sys.stdout.write(t.pages_fixture_text())" > web/app/src/home/practiceParts.fixture.json
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../i18n';
import ReportsPage from '../app/(app)/reports/page';
import { DepartmentPage } from '../components/departments/DepartmentPage';
import { HomeView } from '../components/shell/HomeView';
import { SessionProvider, type PlanPort } from '../components/shell/SessionProvider';
import { samplePlan } from '../access/sample';
import type { DepartmentId } from '../departments/types';
import { PHONE_QUERY } from '../lib/useMedia';
import { dayText } from '../reports/format';
import { reportMessages } from '../reports/messages';
import { liveHome } from './fixture';
import { tablesOf } from './practiceParts';
import answers from './practiceParts.fixture.json';

type Answer = (typeof answers)['after'];
// The answers differ in which names they carry; the pages read each as one shape.
const data = answers as unknown as Record<keyof typeof answers, Answer>;
const pages = vi.hoisted(() => ({ group: 'practice', extra: [] as string[], missing: [] as string[], samples: [] as string[] }));
vi.mock('../lib/demoPages', async (original) => {
  const real = await original<typeof import('../lib/demoPages')>();
  const mine = /^\/(home|reports|departments)\//;
  return {
    ...real,
    demoPageOf: (path: string) =>
      pages.missing.includes(path) ? undefined :
      pages.samples.includes(path) ? { path, group: 'more', ready: true } :
      mine.test(path) || pages.extra.includes(path) ? { path, group: pages.group, ready: true } : real.demoPageOf(path),
  };
});
vi.mock('next/navigation', () => ({ usePathname: () => '/home/' }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const claims = { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 };
const session = { status: 'ready' as const, displayName: '', claims, memberships: [{ tenantId: 'demo', name: '', status: 'active' as const }] };
let root: Root | null = null;
let host: HTMLElement;
let fetched: ReturnType<typeof vi.fn>;
let moved: Mock<(to: string | null, how: unknown) => void>; // the element the page moved to, and how

// A copy of an answer that a test cuts or spoils on purpose.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = any;
const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
const serve = (body: unknown) => fetched.mockImplementation(async () => answer(body));
const settle = () => act(async () => new Promise((r) => setTimeout(r, 30)));
async function mount(node: ReactNode, locale: Locale = 'en', who = session, planPort?: PlanPort) {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={who} planPort={planPort}>{node}</SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
  await settle();
  return host.textContent!;
}
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } })).violations.map((v) => v.id);

/** Opens a report of the list by its own name, and returns what stands beside the list. */
async function report(id: string, from: Answer, locale: Locale = 'en') {
  const name = from.reports.reports.find((r) => r.id === id)!.labels[locale];
  const pick = [...host.querySelectorAll<HTMLButtonElement>('nav button')].find((b) => b.textContent!.includes(name))!;
  await act(async () => void pick.click());
  await settle();
  return host.textContent!;
}
const tables = () => [...host.querySelectorAll('table')];
const titles = () => tables().map((t) => t.querySelector('caption')!.textContent);
const rowsOf = (from: Answer) => from.reports.tables.stock_on_hand.find((t) => t.id === 'by_warehouse')!.rows;
const table = (title: string) => tables().find((t) => t.querySelector('caption')!.textContent === title)!;
const rows = (title: string) => [...table(title).querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => c.textContent));
/** The tables of the new parts: every one but the report's own figures. */
const mine = () => titles().filter((t) => (Object.values(messages.en.practiceHome.tables) as string[]).concat(Object.values(messages.ar.practiceHome.tables)).includes(t!));
const links = () => [...host.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/?(\?.*)?$/, '/$1')); // an address ends its path with a slash; a query stays behind it
const dept = (d: DepartmentId) => <DepartmentPage dept={d} />;
const PAGES: Array<[string, () => ReactNode]> = [['home', () => <HomeView />], ['reports', () => <ReportsPage />], ['inventory', () => dept('inventory')], ['accounting', () => dept('accounting')], ['sales', () => dept('sales')], ['purchasing', () => dept('purchasing')]];

beforeEach(() => {
  pages.group = 'practice';
  pages.missing = [];
  pages.samples = [];
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('scrollTo', () => undefined);
  moved = vi.fn<(to: string | null, how: unknown) => void>();
  Element.prototype.scrollIntoView = function (this: Element, how) { moved(this.textContent, how); };
  fetched = vi.fn(async () => answer(data.after));
  vi.stubGlobal('fetch', fetched);
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe.each(['en', 'ar'] as const)('the new parts (%s)', (locale) => {
  const p = messages[locale].practiceHome;

  it.each(PAGES)('%s: waiting and approved, accessible, reachable by keyboard', async (_, page) => {
    for (const from of [data.before, data.after]) {
      serve(from);
      const out = await mount(page(), locale);
      expect(out).not.toMatch(/NaN|undefined|null|\bpracticeHome\.|metrics\./);
      expect(out).not.toContain(p.partFailed);
      expect(await axeClean()).toEqual([]);
      // every control and every table that can scroll takes the keyboard
      for (const el of host.querySelectorAll<HTMLElement>('a[href], button, [role="region"]')) expect(el.tabIndex).toBeGreaterThanOrEqual(0);
    }
  });

  it.each(PAGES)('%s says once that the figures are made up, and has no box when nothing waits', async (_, page) => {
    for (const from of [data.before, data.after]) {
      serve(from);
      const out = await mount(page(), locale);
      expect(out.split(p.line)).toHaveLength(2);
      const line = [...host.querySelectorAll('p')].find((el) => el.textContent!.includes(p.line))!;
      expect(line.closest('[role="status"], [hidden], details')).toBeNull(); // plain text in sight, no box
      expect([...host.querySelectorAll('a')].filter((a) => a.textContent === p.call.go)).toHaveLength(from.waiting ? 1 : 0);
    }
  });

  it('home: the three figures stand under each other on a phone, each one whole', async () => {
    await mount(<HomeView />, locale);
    const list = host.querySelector('ul[aria-labelledby="kpi-title"]')!;
    expect(list.children).toHaveLength(3);
    expect(list.className).toMatch(/stacked/);
    expect(list.hasAttribute('tabindex')).toBe(false); // nothing to scroll, so no stop for the keyboard
    const sheet = readFileSync(join(__dirname, '../components/home/Home.module.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    const phone = sheet.split('@container (max-width: 31.99rem) {')[1]!.split('@container')[0]!;
    expect(phone).toMatch(/\.tiles:not\(\.stacked\) \{[^}]*overflow-x: auto/); // only the other Home has a row to push
    expect(phone).not.toMatch(/\.stacked \{/);
  });

  describe('a report that is chosen', () => {
    const named = (id: string) => data.after.reports.reports.find((d) => d.id === id)!.labels[locale];
    const heading = () => host.querySelector<HTMLElement>('h2[tabindex="-1"]')!;

    it('is moved to and named, and its heading has the focus; nothing moves before a choice or on Refresh', async () => {
      await mount(<ReportsPage />, locale);
      expect(moved).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(document.body);
      await report('stock_on_hand', data.after, locale);
      expect(heading().textContent).toContain(named('stock_on_hand'));
      expect(document.activeElement).toBe(heading());
      expect(moved.mock.calls).toEqual([[heading().textContent, { block: 'start', behavior: 'smooth' }]]);
      await report('stock_on_hand', data.after, locale); // the marked one again: it is still below the list
      expect(moved).toHaveBeenCalledTimes(2);
      await act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent === reportMessages[locale].controls.refresh)!.click());
      await settle();
      expect(moved).toHaveBeenCalledTimes(2);
      expect(await axeClean()).toEqual([]);
    });

    it('is there at once, without a ride, for a person who asked for less motion', async () => {
      vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), addEventListener: () => undefined, removeEventListener: () => undefined }));
      await mount(<ReportsPage />, locale);
      await report('stock_on_hand', data.after, locale);
      expect(document.activeElement).toBe(heading());
      expect(moved.mock.calls).toEqual([[heading().textContent, { block: 'start', behavior: 'auto' }]]);
    });

    it('moves nothing where it stands beside the list', async () => {
      const wide = document.head.appendChild(document.createElement('style'));
      wide.textContent = 'h2[tabindex="-1"] { display: none; }'; // what the stylesheet does from 48rem of width
      await mount(<ReportsPage />, locale);
      await report('stock_on_hand', data.after, locale);
      expect(moved).not.toHaveBeenCalled();
      expect(document.activeElement).not.toBe(heading());
      wide.remove();
      const sheet = readFileSync(join(__dirname, '../components/practice/PracticeParts.module.css'), 'utf8');
      expect(sheet).toMatch(/@container \(min-width: 48rem\) \{\s*\.chosen \{\s*display: none;/);
    });
  });

  it('home shows the bank and the cash box, what waits, and then the new balance', async () => {
    serve(data.before);
    const before = await mount(<HomeView />, locale);
    for (const words of [p.cash.title, p.cash.bank, p.cash.cash, p.cash.in, p.cash.out, p.cashMadeUp]) expect(before).toContain(words);
    if (locale === 'en') for (const amount of ['123,000.00', '120,000.00', '3,000.00', '6,722.02', '2,988.09']) expect(before).toContain(amount);
    serve(data.after);
    const after = await mount(<HomeView />, locale);
    expect(after).not.toContain(p.cash.in);
    expect(after).not.toContain(p.cash.out);
    if (locale === 'en') expect(after).toContain('126,733.93');
  });

  it('home leads to the other pages, and to notifications only when the build has that page', async () => {
    pages.missing = ['/notifications/', '/ask/'];
    await mount(<HomeView />, locale);
    expect(links()).toEqual(expect.arrayContaining(['/approvals/', '/records/', '/reminders/']));
    for (const page of pages.missing) expect(links()).not.toContain(page);
    pages.missing = [];
    await mount(<HomeView />, locale);
    expect(links().filter((l) => l === '/notifications/')).toHaveLength(1);
    expect(host.textContent).toContain(p.go.notifications);
    expect(links()).toContain('/ask/');
  });

  it('every one of the plan’s six reports is there, with its tables', async () => {
    const out = await mount(<ReportsPage />, locale);
    expect(host.querySelectorAll('nav button')).toHaveLength(6);
    expect(out).toContain(p.allReports);
    expect(out).not.toContain(p.everyReport);
    const has: Record<string, string[]> = {
      sales_overview: [p.tables.by_customer, p.tables.by_branch],
      receivables_aging: [p.tables.owedByCustomer, p.tables.by_invoice],
      payables_aging: [p.tables.by_supplier, p.tables.by_invoice],
      stock_on_hand: [p.tables.by_warehouse],
      vat_summary: [],
      my_orders: [p.tables.orders],
    };
    for (const [id, expected] of Object.entries(has)) {
      const text = await report(id, data.after, locale);
      expect(mine(), id).toEqual(expected);
      expect(text).not.toContain(p.aging);
      expect(await axeClean()).toEqual([]);
    }
  });

  it('says each state a document can have in its own words, on a department page and in the list of orders', async () => {
    const all = Object.keys(p.states);
    expect(all).toContain('part_paid');
    const from: Loose = structuredClone(data.after);
    const { sales } = from.departments.homes;
    sales.recent = all.map((state, n) => ({ ...sales.recent[0], id: `INV-9${n}`, title: `INV-9${n}`, state, state_key: state }));
    const [orders] = from.reports.tables.my_orders;
    orders.rows = all.map((state, n) => orders.columns.map((c: { id: string }, at: number) => (c.id === 'state' ? state : c.id === 'document' ? `SO-9${n}` : orders.rows[0][at])));
    serve(from);
    await mount(dept('sales'), locale);
    expect([...host.querySelectorAll('table tbody tr')].map((r) => r.lastElementChild!.textContent)).toEqual(Object.values(p.states));
    await mount(<ReportsPage />, locale);
    await report('my_orders', from, locale);
    expect(rows(p.tables.orders).map((r) => r.at(-1))).toEqual(Object.values(p.states));
  });

  it('stock names the branch and the item, its value, and says what is made up', async () => {
    await mount(<ReportsPage />, locale);
    const text = await report('stock_on_hand', data.after, locale);
    expect(text).toContain(`${p.stockMadeUp} ${p.goodsAlone} ${p.invoiceCounts}`);
    const [warehouse, item] = data.after.reports.tables.stock_on_hand[0]!.rows[0]! as string[];
    const names = data.after.names as Record<string, Record<Locale, string>>;
    const found = rows(p.tables.by_warehouse);
    expect(found[0]!.slice(0, 2)).toEqual([names[warehouse!]![locale], names[item!]![locale]]);
    expect(found).toHaveLength(26);
    if (locale === 'en') expect(found[0]!.slice(2)).toEqual(['90', '0', '0', '900.00']);
    expect(text).toContain(p.metrics.inventory.stock_value);
  });

  it('who owes how long: days left, and days late with the late part', async () => {
    await mount(<ReportsPage />, locale);
    await report('receivables_aging', data.after, locale);
    const heads = () => [...host.querySelectorAll('thead th')].map((th) => th.textContent);
    expect(heads()).toContain(p.columns.days_left);
    expect(heads()).not.toContain(p.columns.days_late);
    expect(host.textContent).toContain(p.withVat);
    expect(host.textContent).toContain(p.daysFrom.replace('{date}', dayText(data.after.period.as_of, locale)));
    serve(data.late);
    await mount(<ReportsPage />, locale);
    await report('receivables_aging', data.late, locale);
    expect(heads()).toContain(p.columns.days_late);
    expect(heads().join()).toContain(p.columns.late);
  });

  it('a waiting amount stands beside the entered one, and leaves once approved', async () => {
    serve(data.before);
    await mount(<ReportsPage />, locale);
    let text = await report('receivables_aging', data.before, locale);
    expect(text).toContain(p.nothingOwed.customers);
    expect(await report('payables_aging', data.before, locale)).toContain(p.nothingOwed.suppliers);
    text = await report('receivables_aging', data.before, locale);
    expect(text).toContain(p.kpis.waiting);
    if (locale === 'en') expect(text).toContain('AED 10,084.92');
    text = await mount(dept('accounting'), locale);
    expect(text).toContain(p.kpis.waiting);
    if (locale === 'en') expect(text).toContain('AED 322.21');
    serve(data.after);
    expect(await mount(dept('accounting'), locale)).not.toContain(p.kpis.waiting);
  });

  it('a report with waiting sales shows them in the tables', async () => {
    serve(data.before);
    await mount(<ReportsPage />, locale);
    const text = await report('sales_overview', data.before, locale);
    expect(text).toContain(p.beforeVat);
    expect(text).not.toContain(p.withVat);
    expect([...table(p.tables.by_customer).querySelectorAll('thead th')].map((t) => t.textContent)).toEqual([p.columns.customer, `${p.columns.waiting} (AED)`]);
  });

  it('each table has its title as a heading outside the part that scrolls, and is not read out as it appears', async () => {
    await mount(<ReportsPage />, locale);
    for (const id of ['receivables_aging', 'stock_on_hand', 'my_orders']) {
      await report(id, data.after, locale);
      for (const title of mine()) {
        const scroller = table(title!).parentElement!; // the box that scrolls; a named region only when it does
        const heading = [...host.querySelectorAll('h2')].find((h) => h.textContent === title)!;
        expect(heading, title!).toBeDefined();
        expect(scroller.contains(heading)).toBe(false);
        expect(table(title!).querySelector('caption > *'), 'the caption is for screen readers only').not.toBeNull();
        expect(scroller.closest('[aria-live]')!.getAttribute('aria-live')).toBe('off');
      }
    }
  });

  it('only the columns of names have a least width, so that a phone shows the quantity', async () => {
    await mount(<ReportsPage />, locale);
    await report('stock_on_hand', data.after, locale);
    const named = [...table(p.tables.by_warehouse).querySelectorAll('thead th')].map((th) => /named/.test(th.className));
    expect(named).toEqual([true, true, false, false, false, false]);
  });

  it('a row is named after what it is about', async () => {
    await mount(<ReportsPage />, locale);
    const at = async (id: string, title: string) => {
      await report(id, data.after, locale);
      const row = table(title).querySelector('tbody tr')!;
      return [...row.children].findIndex((c) => c.tagName === 'TH');
    };
    expect(await at('stock_on_hand', p.tables.by_warehouse)).toBe(1); // the item, not the warehouse of 13 rows
    expect(await at('receivables_aging', p.tables.by_invoice)).toBe(1); // the invoice, not the customer
    expect(await at('receivables_aging', p.tables.owedByCustomer)).toBe(0);
    expect(await at('my_orders', p.tables.orders)).toBe(1);
    await mount(dept('accounting'), locale);
    expect([...table(p.tables.money_moves).querySelector('tbody tr')!.children].findIndex((c) => c.tagName === 'TH')).toBe(1);
  });

  it('says what "to deliver" counts, and that it can be more than is on hand', async () => {
    await mount(<ReportsPage />, locale);
    expect(await report('stock_on_hand', data.after, locale)).toContain(p.toDeliver);
    expect(p.tables.by_warehouse).toBe(locale === 'en' ? 'Stock on hand by warehouse and item' : 'المخزون المتوفر حسب المستودع والصنف');
    expect(p.columns.to_deliver).toBe(locale === 'en' ? 'To deliver to customers' : 'المطلوب تسليمه للعملاء');
  });

  it('says whose orders a person sees in real use', async () => {
    await mount(<ReportsPage />, locale);
    expect(await report('my_orders', data.after, locale)).toContain(p.ordersAll);
    expect(await report('stock_on_hand', data.after, locale)).not.toContain(p.ordersAll);
  });

  it('home has the money as a card of its own, each amount with its name, under an even row of tiles', async () => {
    serve(data.before);
    await mount(<HomeView />, locale);
    const card = () => host.querySelector('section[aria-labelledby="cash-title"]')!;
    const names = () => [...card().querySelectorAll('dl dt')].map((d) => d.textContent!.trim());
    expect(host.querySelectorAll('ul[aria-labelledby="kpi-title"] > li')).toHaveLength(3);
    expect(card().closest('ul')).toBeNull();
    expect(names()).toEqual([p.cash.total, p.cash.bank, p.cash.cash, p.cash.in, p.cash.out]);
    expect(card().querySelectorAll('dl dd')).toHaveLength(5);
    serve(data.after);
    await mount(<HomeView />, locale);
    expect(names()).toEqual([p.cash.total, p.cash.bank, p.cash.cash]);
  });

  it('"Go to" keeps no margin of the browser around its heading', async () => {
    await mount(<HomeView />, locale);
    expect(host.querySelector(`nav[aria-label="${p.go.title}"]`)!.className).toMatch(/goTo/);
  });

  it('inventory leads to the reports', async () => {
    await mount(dept('inventory'), locale);
    expect(links()).toContain('/reports/');
  });

  it('accounting lists the money in and out, and inventory shows its figures', async () => {
    const out = await mount(dept('accounting'), locale);
    expect(titles()).toContain(p.tables.money_moves);
    expect(out).toContain(p.cashMadeUp);
    expect(out).toContain(p.metrics.finance.cash_position);
    expect(rows(p.tables.money_moves)).toHaveLength(data.after.departments.tables.accounting[0]!.rows.length);
    expect(links()).toEqual(expect.arrayContaining(['/reports/']));
    const stock = await mount(dept('inventory'), locale);
    expect(stock).toContain(p.metrics.inventory.items_in_stock);
    expect(stock).not.toContain(p.stock);
    if (locale === 'en') expect(stock).toContain('224,534.13');
  });

  it('the departments lead to their lists, and to reminders only when the build has that page', async () => {
    pages.missing = ['/reminders/'];
    await mount(dept('sales'), locale);
    expect(links()).toEqual(expect.arrayContaining(['/records/?type=customer', '/records/?type=sales_invoice']));
    expect(links()).not.toContain('/reminders/');
    pages.missing = [];
    await mount(dept('sales'), locale);
    expect(links()).toContain('/reminders/');
    await mount(dept('purchasing'), locale);
    expect(links()).toEqual(expect.arrayContaining(['/records/?type=supplier', '/records/?type=purchase_invoice']));
  });
});

describe.each(['en', 'ar'] as const)('what the newer figures say (%s)', (locale) => {
  const p = messages[locale].practiceHome;
  const say = {
    en: { low: 'Items low in stock', overdue: '6 overdue', before: 'Before VAT', made: 'Made up', reminders: 'Payment reminders' },
    ar: { low: 'أصناف مخزونها منخفض', overdue: '6 متأخرة', before: 'قبل الضريبة', made: 'تجريبي', reminders: 'تذكيرات السداد' },
  }[locale];
  /** The card of a department or report figure, or the row of its table, by the figure's own name. */
  const figure = (name: string) =>
    [...host.querySelectorAll('li, tbody tr')].find((el) => el.querySelector('h3, th')?.firstChild?.textContent === name)!.textContent!;
  const phone = () => vi.stubGlobal('matchMedia', (q: string) => ({ matches: q === PHONE_QUERY, addEventListener: () => undefined, removeEventListener: () => undefined }));

  const names = data.before.names as Record<string, Record<Locale, string>>;
  const low = ['ITEM-008', 'ITEM-010', 'ITEM-012'].map((id) => names[id]![locale]);
  /** The items the stock table marks as low, by the words of the mark. */
  const marked = () => [...table(p.tables.by_warehouse).querySelectorAll('tbody th')].filter((th) => th.textContent!.includes(p.lowMark));

  it('low stock on the stock report: named with its numbers, said in one sentence, marked in words; gone once the order is approved', async () => {
    serve(data.before);
    await mount(<ReportsPage />, locale);
    let text = await report('stock_on_hand', data.before, locale);
    expect(mine()).toEqual([p.tables.low_stock, p.tables.by_warehouse]); // the few low items first
    expect(rows(p.tables.low_stock).map((cells) => cells[0])).toEqual(low);
    if (locale === 'en') expect(rows(p.tables.low_stock)[2]).toEqual(['Copy paper pallet', '91', '95', '61', '41', '71']); // 61 - 41 + 71
    expect(text).toContain(p.lowStock);
    expect(text).toContain(p.arriving);
    expect(text.split(p.toDeliver)).toHaveLength(2); // both tables have the column, and it is explained once
    expect(marked().map((th) => th.textContent)).toEqual([...low, ...low].map((name) => `${name}${p.lowMark}`)); // in both warehouses
    expect(marked().every((th) => th.querySelector('svg'))).toBe(true);
    expect(text.split(p.line)).toHaveLength(2);
    expect(await axeClean()).toEqual([]);

    serve(data.ordered);
    await mount(<ReportsPage />, locale);
    text = await report('stock_on_hand', data.ordered, locale);
    expect(mine()).toEqual([p.tables.by_warehouse]);
    expect(marked()).toEqual([]);
    expect(text).not.toContain(p.lowStock);
    expect(text.split(p.line)).toHaveLength(2); // the page's own line, once, also on the stock report
    const arriving = (from: Answer) => rowsOf(from).reduce((sum, row) => sum + (row[4] as number), 0);
    expect(arriving(data.ordered)).toBeGreaterThan(arriving(data.before)); // what was approved is ordered now
  });

  it('low stock on Inventory: how many, which ones, and the way to the approval that waits', async () => {
    serve(data.before);
    const text = await mount(dept('inventory'), locale);
    expect(figure(say.low)).toContain('3');
    expect(figure(say.low)).toContain(p.lowShort);
    expect(figure(p.metrics.inventory.items_in_stock)).not.toContain(p.lowShort);
    expect(rows(p.tables.low_stock).map((cells) => cells[0])).toEqual(low);
    expect(text).toContain(p.lowStock);
    expect(links()).toContain('/approvals/');
    serve(data.ordered);
    await mount(dept('inventory'), locale);
    expect(figure(say.low)).toContain('0');
    expect(titles()).not.toContain(p.tables.low_stock);
  });

  it('more promised than there is and is ordered shows as less than nothing left', async () => {
    const copy = structuredClone(data.before) as Loose;
    copy.departments.tables.inventory[0].rows[0][1] = -920;
    serve(copy);
    await mount(dept('inventory'), locale);
    expect(rows(p.tables.low_stock)[0]![1]).toMatch(/-920$/);
  });

  it('the made-up stock and cash are called so in one word', () => {
    for (const text of [p.stockMadeUp, p.cashMadeUp]) {
      if (locale === 'ar') expect(text).toContain('تجريبي');
      expect(text).not.toContain('افتراضي');
    }
  });

  it('the stock table and the value of stock say they are before VAT', async () => {
    await mount(<ReportsPage />, locale);
    expect(await report('stock_on_hand', data.after, locale)).toContain(p.beforeVat);
    expect(figure(p.metrics.inventory.stock_value)).toContain(say.before);
    expect(figure(p.metrics.inventory.items_in_stock)).not.toContain(say.before);
    await mount(dept('inventory'), locale);
    expect(figure(p.metrics.inventory.stock_value)).toContain(say.before);
    expect(figure(say.low)).not.toContain(say.before);
    serve(data.novat);
    await mount(dept('inventory'), locale);
    expect(host.textContent).not.toContain(say.before);
  });

  it('each single stock and cash figure says it is made up', async () => {
    await mount(<ReportsPage />, locale);
    await report('stock_on_hand', data.after, locale);
    for (const name of [p.metrics.inventory.stock_value, p.metrics.inventory.items_in_stock]) expect(figure(name)).toContain(say.made);
    await mount(dept('inventory'), locale);
    for (const name of [p.metrics.inventory.stock_value, p.metrics.inventory.items_in_stock, say.low]) expect(figure(name)).toContain(say.made);
    await mount(dept('accounting'), locale);
    expect(figure(p.metrics.finance.cash_position)).toContain(say.made);
    expect(figure(p.metrics.finance.money_received)).not.toContain(say.made);
  });

  it('"made up" stands beside stock value, items in stock, low items and cash position on every page, and beside no other figure', async () => {
    const four = ['inventory.stock_value', 'inventory.items_in_stock', 'inventory.low_stock_items', 'finance.cash_position'];
    const of = (rows: ReadonlyArray<{ metric_id: string }>) => rows.filter((r) => four.includes(r.metric_id)).length;
    const marks = () => [...host.querySelectorAll('li, tbody tr')].filter((row) => [...row.querySelectorAll('span')].some((s) => s.textContent === p.madeUp)).length;
    let seen = 0;
    for (const from of [data.before, data.after]) {
      serve(from);
      for (const [id, page] of Object.entries(from.departments.homes)) {
        await mount(dept(id as DepartmentId), locale);
        expect(marks(), id).toBe(of(page.figures));
        seen += marks();
      }
      await mount(<ReportsPage />, locale);
      for (const { id } of from.reports.reports) {
        await report(id, from, locale);
        const rows = (from.reports.results as unknown as Record<string, { rows: ReadonlyArray<{ metric_id: string }> }>)[id]!.rows;
        expect(marks(), id).toBe(of(rows));
        seen += marks();
      }
    }
    expect(seen).toBe(12); // three on Inventory, one on Accounting, two on the stock report, before and after
  });

  it('home counts the late invoices as the report lists them', async () => {
    serve(data.late);
    expect(await mount(<HomeView />, locale)).toContain(say.overdue);
    await mount(<ReportsPage />, locale);
    await report('receivables_aging', data.late, locale);
    expect([...table(p.tables.by_invoice).querySelectorAll('thead th')].map((th) => th.textContent)).toContain(p.columns.days_late);
    expect(rows(p.tables.by_invoice)).toHaveLength(6);
  });

  it.each([['receivables_aging', 'customer', data.after, 'days_left'], ['payables_aging', 'supplier', data.after, 'days_left'], ['receivables_aging', 'customer', data.late, 'days_late']] as const)(
    '%s: on a phone the amount of an unpaid invoice stands before its due date (%s)',
    async (id, party, from, days) => {
      const read = async () => {
        serve(from);
        await mount(<ReportsPage />, locale);
        await report(id, from, locale);
        const t = table(p.tables.by_invoice);
        return { heads: [...t.querySelectorAll('thead th')].map((th) => th.textContent), rows: rows(p.tables.by_invoice), head: [...t.querySelector('tbody tr')!.children].findIndex((c) => c.tagName === 'TH') };
      };
      const owed = `${p.columns.owed} (AED)`;
      const wide = await read();
      expect(wide.heads).toEqual([p.columns[party], p.columns.document, p.columns.due, p.columns[days], owed]);
      phone();
      const narrow = await read();
      expect(narrow.heads).toEqual([p.columns[party], p.columns.document, owed, p.columns.due, p.columns[days]]);
      expect(narrow.rows).toEqual(wide.rows.map(([a, b, due, n, amount]) => [a, b, amount, due, n]));
      expect(narrow.head).toBe(1);
      expect(await axeClean()).toEqual([]);
    },
  );

  it('the link to the reminders carries the name of that page', async () => {
    await mount(dept('sales'), locale);
    expect([...host.querySelectorAll('a')].find((a) => a.getAttribute('href')!.startsWith('/reminders'))!.textContent).toBe(say.reminders);
  });

  it('the report of what customers owe leads to the reminders, with its tables and without, and no other report does', async () => {
    const way = () => [...host.querySelectorAll('a')].find((a) => a.getAttribute('href')!.startsWith('/reminders'));
    for (const from of [data.before, data.after, data.late]) {
      serve(from);
      await mount(<ReportsPage />, locale);
      await report('receivables_aging', from, locale);
      expect(way()!.textContent).toBe(messages[locale].practiceReminders.title);
      expect(way()!.className).toContain('inlineLink');
      await report('payables_aging', from, locale);
      expect(way()).toBeUndefined();
    }
    pages.missing = ['/reminders/'];
    await mount(<ReportsPage />, locale);
    await report('receivables_aging', data.late, locale);
    expect(way()).toBeUndefined();
  });

  it('"Go to" leads only to pages of the practice company', async () => {
    pages.samples = ['/reminders/'];
    await mount(dept('sales'), locale);
    expect(links()).toContain('/records/?type=customer');
    expect(links()).not.toContain('/reminders/');
  });

  it('a sign in a report name that turns the direction of the line does not reach the sentence', async () => {
    const copy = structuredClone(data.before) as Loose;
    copy.reports.without = [{ en: 'My\u2069 \u202eorders\u2066', ar: '\u202bأوامر\u2069 المبيعات\u202c' }];
    serve(copy);
    const out = await mount(<ReportsPage />, locale);
    expect(out).toContain(locale === 'ar' ? '\u2068أوامر المبيعات\u2069' : '\u2068My orders\u2069');
    expect(out).not.toMatch(/[\u202a-\u202e]/);
  });

  it('an amount that waits beside a figure has its currency by the name Home uses', async () => {
    const copy = JSON.parse(JSON.stringify(data.before).replaceAll('"AED"', '"SAR"')) as Answer;
    const name = messages[locale].home.currency.SAR;
    serve(copy);
    await mount(dept('accounting'), locale);
    const amounts = () => [...host.querySelectorAll('[class*="wait"] bdi')].map((b) => b.textContent!);
    expect(amounts().length).toBeGreaterThan(0);
    for (const amount of amounts()) expect(amount.startsWith(`${name} `)).toBe(true);
    await mount(<ReportsPage />, locale);
    await report('receivables_aging', copy, locale);
    expect(amounts().length).toBeGreaterThan(0);
    for (const amount of amounts()) expect(amount.startsWith(`${name} `)).toBe(true);
  });
});

describe('other companies', () => {
  it('without VAT no page names it', async () => {
    serve(data.novat);
    // the only mention left is the name of the report this company does not have
    for (const [, page] of PAGES) expect((await mount(page())).replace('VAT summary', '')).not.toContain('VAT');
    await mount(<ReportsPage />);
    for (const id of ['sales_overview', 'receivables_aging', 'my_orders']) expect((await report(id, data.novat)).replace('VAT summary', '')).not.toContain('VAT');
    expect(host.textContent).toContain('5 of your plan');
  });

  it.each([['one', 13, 1], ['fifty', 52, 7]] as const)('%s branch(es): every row of stock and every branch with sales', async (key, stock, branches) => {
    serve(data[key]);
    await mount(<ReportsPage />);
    await report('stock_on_hand', data[key]);
    expect(rows(messages.en.practiceHome.tables.by_warehouse)).toHaveLength(stock);
    await report('sales_overview', data[key]);
    expect(rows(messages.en.practiceHome.tables.by_branch)).toHaveLength(branches);
    expect(await axeClean()).toEqual([]);
  });
});

describe('the stock note', () => {
  const p = messages.en.practiceHome;
  const note = async (alone: Record<string, boolean>, toDeliver = true) => {
    const copy = structuredClone(data.after) as Loose;
    const t = copy.reports.tables.stock_on_hand[0];
    t.alone = alone;
    if (!toDeliver) {
      t.columns.splice(3, 1);
      for (const row of t.rows) row.splice(3, 1);
    }
    serve(copy);
    await mount(<ReportsPage />);
    return report('stock_on_hand', data.after);
  };

  it('goods that move alone, then invoices', async () => {
    expect(await note({ delivery: true, receipt: true })).toContain(`${p.stockMadeUp} ${p.goodsAlone} ${p.invoiceCounts}`);
    expect(p.goodsAlone).toContain('Goods count when they are delivered or received.');
    expect(p.stockMadeUp).not.toContain('Goods');
  });

  it('goods that wait for the invoice: one rule, said once', async () => {
    const text = await note({ delivery: false, receipt: false });
    expect(text).toContain(`${p.stockMadeUp} ${p.goodsInvoiced}`);
    expect(text).not.toContain(p.goodsAlone);
    expect(text).not.toContain(p.invoiceCounts);
    expect(text).not.toContain('when they are delivered');
  });

  it('a mix of the two says nothing about goods', async () => {
    const text = await note({ delivery: true, receipt: false });
    expect(text).toContain(`${p.stockMadeUp} ${p.invoiceCounts}`);
    expect(text).not.toContain('when they are delivered');
    expect(text).not.toContain(p.goodsInvoiced);
  });

  it('a table with nothing to deliver does not explain the column', async () => {
    expect(await note({ delivery: true }, false)).not.toContain(p.toDeliver);
  });
});

describe('a part that is missing', () => {
  const without = (cut: (a: Loose) => void) => {
    const copy = structuredClone(data.after) as Loose;
    cut(copy);
    serve(copy);
  };

  it('an older answer has none of the new parts, and the pages draw as before', async () => {
    without((a) => {
      delete a.names;
      delete a.home.cash;
      for (const k of ['tables', 'without', 'waiting']) delete a.reports[k];
      for (const k of ['tables', 'waiting']) delete a.departments[k];
      a.departments.homes.inventory.figures = [];
    });
    const p = messages.en.practiceHome;
    const home = await mount(<HomeView />);
    expect(home).not.toContain(p.cash.title);
    expect(home).not.toContain(p.partFailed);
    const reports = await mount(<ReportsPage />);
    expect(reports).toContain(p.everyReport);
    expect(mine()).toEqual([]);
    expect(await mount(dept('accounting'))).not.toContain(p.tables.money_moves);
    expect(await mount(dept('inventory'))).toContain(p.stock);
  });

  it('a plan with no payments has no cash tile and no zero in its place', async () => {
    without((a) => {
      delete a.home.cash;
      delete a.departments.tables.accounting;
    });
    const out = await mount(<HomeView />);
    expect(out).not.toContain(messages.en.practiceHome.cash.title);
    expect(out).not.toContain(messages.en.practiceHome.partFailed);
    await mount(dept('accounting'));
    expect(titles()).not.toContain(messages.en.practiceHome.tables.money_moves);
  });

  it('an answer that counts no late invoice names none on Home', async () => {
    serve(data.after);
    expect(await mount(<HomeView />)).not.toContain('overdue');
  });
});

describe('a part that is broken', () => {
  const broken = async (break_: (a: Loose) => void, page: ReactNode, open?: string) => {
    const copy = structuredClone(data.before) as Loose;
    break_(copy);
    serve(copy);
    await mount(page);
    if (open) await report(open, data.before);
    expect(host.textContent).toContain(messages.en.practiceHome.partFailed);
    expect(await axeClean()).toEqual([]);
  };
  const stock = (a: Loose) => a.reports.tables.stock_on_hand.find((t: Loose) => t.id === 'by_warehouse');

  it.each<[string, (a: Loose) => void]>([
    ['a float for money', (a) => (stock(a).rows[3][5] = 12.5)],
    ['a short row', (a) => stock(a).rows[3].pop()],
    ['an unknown column', (a) => (stock(a).columns[0].id = 'colour')],
    ['another unit', (a) => (stock(a).columns[5].unit = 'count')],
    ['an id with no name', (a) => (stock(a).rows[0][0] = 'wh_nowhere')],
    ['no names at all', (a) => delete a.names],
    ['a negative quantity', (a) => (stock(a).rows[3][2] = -1)],
    ['an amount with an exponent', (a) => (stock(a).rows[3][5] = '1e5')],
    ['a name every object has', (a) => (stock(a).rows[0][0] = 'constructor')],
    ['not a list', (a) => (a.reports.tables.stock_on_hand = {})],
  ])('a table with %s draws an error and no table', async (_, break_) => {
    await broken(break_, <ReportsPage />, 'stock_on_hand');
    expect(mine()).toEqual([]);
    expect(tables()).toHaveLength(1); // the report's own figures stay
  });

  it('the cash, the waiting amounts and the reports left out', async () => {
    await broken((a) => (a.home.cash.bank.amount = null), <HomeView />);
    expect(host.textContent).not.toContain(messages.en.practiceHome.cash.title);
    await broken((a) => (a.reports.without = 'My orders'), <ReportsPage />);
    expect(host.textContent).not.toContain(messages.en.practiceHome.allReports);
    await broken((a) => (a.reports.waiting.receivables_aging = 7), <ReportsPage />, 'receivables_aging');
    await broken((a) => (a.departments.waiting.accounting = { 'vat.input_vat': 'many' }), dept('accounting'));
    await broken((a) => (a.departments.tables.accounting[0].rows[0][6] = ''), dept('accounting'));
    expect(titles()).not.toContain(messages.en.practiceHome.tables.money_moves);
  });
});

describe.each(['en', 'ar'] as const)('one value that cannot be read breaks its own part only (%s)', (locale) => {
  const p = messages[locale].practiceHome;
  const failed = () => host.textContent!.split(p.partFailed).length - 1;
  const spoil = (from: Answer, change: (a: Loose) => void) => {
    const copy = structuredClone(from) as Loose;
    change(copy);
    serve(copy);
  };

  it.each<[string, (cash: Loose) => void]>([
    ['an amount with an exponent', (cash) => (cash.value.amount = '1e5')],
    ['a waiting amount with an exponent', (cash) => (cash.waiting = { out: { amount: '1e5', currency: 'AED' } })],
    ['a waiting amount that is a number', (cash) => (cash.waiting = { in: { amount: 100, currency: 'AED' } })],
    ['a word for what waits', (cash) => (cash.waiting = 'soon')],
    ['a word for made up', (cash) => (cash.madeUp = 'yes')],
  ])('the cash with %s', async (_, change) => {
    spoil(data.before, (a) => change(a.home.cash));
    const out = await mount(<HomeView />, locale);
    expect(failed()).toBe(1);
    expect(out).not.toContain(p.cash.title);
    expect(host.querySelectorAll('ul[aria-labelledby="kpi-title"] > li')).toHaveLength(3);
    expect(await axeClean()).toEqual([]);
  });

  it.each([-1, 1.5, '6', null])('the number of late invoices is %j', async (value) => {
    spoil(data.late, (a) => (a.home.kpis.find((k: Loose) => k.id === 'receivables').overdue = value));
    await mount(<HomeView />, locale);
    const tile = host.querySelectorAll('ul[aria-labelledby="kpi-title"] > li')[1]!;
    expect(failed()).toBe(1);
    expect(tile.textContent).toContain(p.partFailed);
    expect(tile.textContent).toContain(p.kpis.receivablesVat);
    expect(tile.textContent).not.toMatch(/NaN|overdue|متأخرة/); // and no number of late invoices is named
    expect(tile.querySelector('bdi')!.textContent).toMatch(/^[\d,]+\.\d\d$/); // the amount itself stays
    expect(await axeClean()).toEqual([]);
    for (const page of [<ReportsPage key="r" />, dept('sales')]) {
      expect(await mount(page, locale)).toContain(p.line);
      expect(failed()).toBe(0);
    }
  });

  it('an empty cell where a number belongs is an error, not a blank', async () => {
    spoil(data.before, (a) => (a.reports.tables.stock_on_hand.find((t: Loose) => t.id === 'by_warehouse').rows[3][2] = null));
    await mount(<ReportsPage />, locale);
    await report('stock_on_hand', data.before, locale);
    expect(failed()).toBe(1);
    expect(titles()).not.toContain(p.tables.by_warehouse);
  });
});

it('only the columns the service can leave empty may be empty', () => {
  const empty = new Set<string>(), full = new Set<string>();
  for (const from of Object.values(data) as Loose[]) {
    for (const t of [from.reports.tables, from.departments.tables].flatMap((part) => Object.values(part).flat()) as Loose[]) {
      t.columns.forEach((c: Loose, n: number) => {
        const cut = { ...t, rows: [t.rows[0].map((v: unknown, at: number) => (at === n ? null : v))] };
        expect(tablesOf({ x: [t] }, 'x', from.names)).not.toBe('broken');
        (tablesOf({ x: [cut] }, 'x', from.names) === 'broken' ? full : empty).add(c.id);
      });
    }
  }
  expect([...empty].sort()).toEqual(['days_late', 'days_left', 'document', 'due', 'in', 'late', 'out', 'party', 'sales', 'waiting']);
  expect([...full].sort()).toEqual(
    ['amount', 'arriving', 'balance', 'branch', 'customer', 'day', 'item', 'left', 'on_hand', 'owed', 'reorder_level', 'state', 'supplier', 'to_deliver', 'value', 'warehouse', 'what'],
  );
});

it('a role that may not see money gets none of the practice company, the cash included, and nothing is asked for it', async () => {
  serve(data.after);
  const asked = () => fetched.mock.calls.filter((c) => c[0] === '/v1/demo/figures').length;
  const as = (role: string) => mount(<HomeView />, 'en', { ...session, claims: { ...claims, roles: [role] } });
  const { cash } = messages.en.practiceHome;
  for (const role of ['sales_rep', 'warehouse_keeper', 'general_manager', 'nobody']) expect(await as(role), role).not.toContain(cash.title);
  expect(asked()).toBe(0);
  expect(await as('owner')).toContain(cash.title);
  expect(asked()).toBe(1);
});

it('with one of the four figures closed the practice company is not asked for any, and the page lists what opens', async () => {
  serve(data.after);
  const without = (entity: string): PlanPort => ({ now: () => ({ ...samplePlan, roles: samplePlan.roles.map((r) => ({ ...r, permissions: r.permissions.filter((p) => p.entity !== entity) })) }) });
  for (const entity of ['payment', 'credit_note', 'purchase_order']) {
    const out = await mount(<HomeView />, 'en', session, without(entity));
    expect(out, entity).toContain(messages.en.shell.home.intro);
    expect(out, entity).not.toContain(messages.en.practiceHome.cash.title);
  }
  expect(fetched.mock.calls.filter((c) => c[0] === '/v1/demo/figures')).toHaveLength(0);
  expect(await mount(<HomeView />, 'en', session, without('item'))).toContain(messages.en.practiceHome.cash.title);
});

describe('everywhere else', () => {
  it.each([['the switch is off', '', 'practice'], ['the page is a sample', '1', 'more']])('nothing of this shows when %s', async (_, online, group) => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', online);
    pages.group = group;
    const p = messages.en.practiceHome;
    for (const [, page] of PAGES) {
      const out = await mount(page());
      for (const words of [p.cash.title, p.go.title, p.allReports, p.tables.money_moves, p.metrics.inventory.stock_value]) expect(out).not.toContain(words);
    }
    expect(fetched.mock.calls.filter((c) => c[0] === '/v1/demo/figures')).toEqual([]);
  });

  it.each(['en', 'ar'] as const)('Home of a customer keeps its own figures and nothing of the practice company (%s)', async (locale) => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    const customer = { ...session, claims: { ...claims, tenantId: 'tenant-fixture-a' }, memberships: [{ tenantId: 'tenant-fixture-a', name: 'Al Noor', status: 'active' as const }] };
    const out = await mount(<HomeView />, locale, customer);
    const p = messages[locale].practiceHome;
    expect(host.querySelectorAll('ul[aria-labelledby="kpi-title"] > li')).toHaveLength(liveHome.kpis.length);
    expect(host.querySelector('ul[aria-labelledby="kpi-title"]')!.className).not.toMatch(/stacked/);
    expect([...host.querySelectorAll('nav, h2')].map((el) => el.getAttribute('aria-label') ?? el.textContent)).not.toContain(p.go.title);
    for (const words of [p.go.title, p.line, p.cash.title, p.entered, p.welcome]) expect(out).not.toContain(words);
    expect(fetched).not.toHaveBeenCalled();
  });
});
