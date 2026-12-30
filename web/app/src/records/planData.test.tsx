// @vitest-environment jsdom
// WEB-062: the judge's own practice company on the record screens. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import RecordsPage from '../app/(app)/records/page';
import { Providers } from '../components/Providers';
import { PlanRecordsPage, RecordListScreen, RecordPageScreen } from '../components/records/DemoScreens';
import { ImportWizard } from '../components/records/ImportWizard';
import { SessionProvider } from '../components/shell/SessionProvider';
import { DemoArea } from '../demo/DemoArea';
import { messages, type Locale } from '../i18n';
import { buildExportModel } from './exportModel';
import { fixtureData } from './fixture/rows';
import { recordHref } from './href';
import { buildListModel, stateTone } from './listModel';
import { autoMap, buildImportPlan, validateRows } from './importModel';
import { parseCsv } from './csv';
import { forgetVisit, listColumns, planView, readPlanRecords, readVisit, saveVisit, type PlanRecords, type Visit } from './planData';
import type { SubmitRequest } from './submitAction';

vi.mock('../components/shell/BrandLockup', () => ({ BrandLockup: () => null })); // the build reads the logo file from its own folder
const nav = vi.hoisted(() => ({ at: new URLSearchParams(), push: vi.fn() }));
vi.mock('next/navigation', () => ({
  usePathname: () => '/records/', useSearchParams: () => nav.at, useRouter: () => ({ push: nav.push }), notFound: () => { throw new Error('not found'); },
}));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const both = (en: string, ar: string) => ({ en, ar });
const aed = (value: string) => ({ value, currency: 'AED' });
const SAMPLE = both('The sample month', 'الشهر التجريبي');
const quote = { ...fixtureData.entities.find((e) => e.id === 'sales_invoice')!, id: 'sales_quote', labels: both('Quote', 'عرض سعر'), pluralLabels: both('Quotes', 'عروض الأسعار'), workflow: undefined };
const quoteTools = fixtureData.tools.filter((t) => t.entity === 'customer').map((t) => ({ ...t, name: t.name.replace('customer', 'sales_quote'), entity: 'sales_quote', requires: { ...t.requires, roles: t.name === 'customer.create' ? ['sales_rep'] : t.requires.roles } }));
const code = { id: 'customer_code', type: 'string', readOnly: true, labels: both('Customer code', 'رمز العميل') };
const customers = [
  { id: 'CUST-001', customer_code: 'CUST-001', customer_name: both('Blue Window Grocery', 'بقالة النافذة الزرقاء'), phone: '+971 000 000 0011', credit_limit: aed('50000.00'), history: [{ at: '2026-10-01', by: SAMPLE, event: 'created' }] },
  { id: 'CUST-002', customer_code: 'CUST-002', customer_name: both('Dar Al Wafa Distribution', 'دار الوفاء للتوزيع'), phone: '+971 000 000 0012', credit_limit: aed('8000.00') },
];
const plan = {
  standIn: true, realSystemBuilt: false, planDigest: 'd1', currency: 'AED', period: ['2026-10-01', '2026-10-31'],
  entities: [...fixtureData.entities.map((e) => (e.id === 'customer' ? { ...e, fields: [code, ...e.fields] } : e)), quote],
  workflows: fixtureData.workflows.map((w) => ({ ...w, states: w.states.map((s) => ({ ...s, waits: s.id === 'pending_approval' })) })), tools: [...fixtureData.tools, ...quoteTools],
  roles: [{ id: 'owner', labels: both('Owner', 'المالك') }, { id: 'sales_rep', labels: both('Sales representative', 'مندوب مبيعات') }],
  rows: {
    customer: customers, sales_quote: [], sales_invoice: [],
    item: [{ id: 'ITEM-001', item_code: 'ITEM-001', item_name: both('Notebook A5', 'دفتر ملاحظات A5'), unit: 'piece', selling_price: aed('15.05') }],
    sales_order: [{
      id: 'SO-0012', state: 'pending_approval', customer: 'CUST-002', order_date: '2026-10-26', total_amount: aed('75001.12'),
      items: [{ item: 'ITEM-001', qty: '4983', rate: aed('15.05'), amount: aed('74994.15') }],
      waiting: { reason: both('Large sales order approval', 'اعتماد أوامر البيع الكبيرة'), approvers: [both('General manager', 'المدير العام'), both('Owner', 'المالك')] },
      history: [{ at: '2026-10-26', by: SAMPLE, event: 'state', to: 'pending_approval' }, { at: '2026-10-26', by: SAMPLE, event: 'created' }],
    }],
  },
} as unknown as PlanRecords;

const session = { status: 'ready' as const, displayName: '', claims: { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 }, memberships: [] };
let root: Root | null = null;
let host: HTMLElement;
let answer: () => Response;
const json = (status: number, body: unknown) => () => new Response(JSON.stringify(body), { status });
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));

async function show(query: string, locale: Locale = 'en', node: ReactNode = <PlanRecordsPage />) {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  nav.at = new URLSearchParams(query);
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC"><SessionProvider initial={session}>{node}</SessionProvider></NextIntlClientProvider>));
  await settle();
  return host;
}
/** What the screen says it is when it stands in for the page (QA-014). */
const marks = () => [...host.querySelectorAll<HTMLElement>('[data-page-state]')].map((el) => el.dataset.pageState);
const type = (name: string, value: string) => {
  const field = host.querySelector<HTMLInputElement>(`[name="${name}"]`) ?? [...host.querySelectorAll('select')].find((s) => [...s.options].some((o) => o.value === value))!;
  act(() => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
  });
};
const submit = async () => {
  act(() => { host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
  await settle();
};

const choose = async (csv: string) => {
  const file = { name: 'c.csv', type: 'text/csv', size: csv.length, text: async () => csv }; // jsdom's File has no text()
  const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, 'files', { value: [file] });
  await act(async () => { input.dispatchEvent(new Event('change', { bubbles: true })); await new Promise((r) => setTimeout(r, 20)); });
};

const press = async (...names: string[]) => {
  for (const words of names) {
    await act(async () => [...document.querySelectorAll('button')].find((b) => b.textContent === words)!.click());
    await settle();
  }
};

beforeEach(() => {
  sessionStorage.clear();
  nav.push.mockReset();
  answer = json(200, plan);
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('fetch', vi.fn(async () => answer()));
});
afterEach(() => { act(() => root?.unmount()); root = null; vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe('the answer of the service', () => {
  it('is asked for once, without anything in the address, and drawn only when it is whole', async () => {
    expect((await readPlanRecords()).kind).toBe('ready');
    expect(vi.mocked(fetch).mock.calls).toEqual([['/v1/demo/records', { cache: 'no-store', credentials: 'same-origin', redirect: 'error', signal: expect.any(AbortSignal) }]]);
    for (const broken of [{ ...plan, standIn: undefined }, { ...plan, realSystemBuilt: true }, { ...plan, rows: { customer: [{}] } }, { ...plan, tools: [{}] }, { ...plan, currency: 'aed' }, [], null]) {
      answer = json(200, broken);
      expect((await readPlanRecords()).kind).toBe('error');
    }
  });
  it.each(['en', 'ar'] as const)('says what to do next when there are no records (%s)', async (l) => {
    const m = messages[l].records.plan;
    const states = [
      [json(409, { error: { code: 'not_approved', message: both('x', 'x') } }), m.notApproved.text, '/approval/'],
      [json(409, { ok: false, error: { code: 'PRACTICE-PLAN', message: both('Check your answers.', 'راجع إجاباتك.') } }), l === 'ar' ? 'راجع إجاباتك.' : 'Check your answers.', '/chat/'],
      [json(500, {}), m.error.text, null],
    ] as const;
    for (const [reply, words, link] of states) {
      answer = reply;
      await show('', l);
      expect(host.textContent).toContain(words);
      expect(host.querySelector('h1')!.textContent).toBe(m.title);
      expect(host.querySelector('a')?.getAttribute('href') ?? null).toBe(link);
      expect(marks()).toEqual(['error']);
    }
    answer = json(200, plan); // Try again
    await act(async () => host.querySelector('button')!.click());
    await settle();
    expect(host.querySelector('h1')!.textContent).toBe(m.title);
  });
  it('is not drawn when a name, an id, an amount or a list is larger than a month can hold', async () => {
    const [first] = customers;
    const rows = (row: object, count = 1) => ({ ...plan, rows: { customer: Array.from({ length: count }, () => ({ ...first, ...row })) } });
    for (const big of [rows({ id: 'C'.repeat(65) }), rows({ customer_name: both('x'.repeat(601), 'x') }), rows({ phone: '1'.repeat(601) }), rows({ credit_limit: aed('1'.repeat(19)) }), rows({ credit_limit: aed('12a') }), rows({}, 5001)]) {
      answer = json(200, big);
      expect((await readPlanRecords()).kind).toBe('error');
    }
    answer = json(200, rows({ id: 'C'.repeat(64), customer_name: both('x'.repeat(600), 'x'), credit_limit: aed(`-${'1'.repeat(18)}.000001`) }, 5000));
    expect((await readPlanRecords()).kind).toBe('ready');
  });
  it('sends a visitor without a session to the sign-in page and forgets their changes', async () => {
    const replace = vi.fn();
    vi.stubGlobal('location', { ...window.location, replace });
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    answer = json(401, { error: { code: 'signed_out' } });
    await show('');
    expect(replace).toHaveBeenCalledWith('/demo/');
    expect(sessionStorage.length).toBe(0);
  });
});

describe('the pages', () => {
  it('is not found without the switch: the product has no such page', () => {
    expect(() => RecordsPage()).not.toThrow();
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => RecordsPage()).toThrow('not found');
  });
  it.each(['en', 'ar'] as const)('lists every record type of the plan, with what waits (%s)', async (l) => {
    await show('', l);
    const cards = [...host.querySelectorAll('ul a')].map((a) => [a.getAttribute('href'), a.textContent]);
    expect(cards.map(([h]) => h)).toEqual(['customer', 'item', 'sales_order', 'sales_invoice', 'sales_quote'].map((e) => `/records/?type=${e}`));
    expect(cards[2]![1]).toContain(l === 'ar' ? '1 بالانتظار' : '1 waiting');
    expect(host.textContent).toContain(l === 'ar' ? '31 أكتوبر 2026' : 'October 31, 2026');
  });
  it('shows a list, a record and its history in the language of the page, each with its own address', async () => {
    await show('type=customer');
    expect(host.textContent).toContain('Blue Window Grocery');
    expect(host.querySelector('tbody a')!.getAttribute('href')).toBe('/records/?type=customer&id=CUST-001');
    await show('type=customer', 'ar');
    expect(host.textContent).toContain('بقالة النافذة الزرقاء');
    await show('type=sales_order&id=SO-0012');
    expect([...host.querySelectorAll('[data-tone]')].map((b) => b.getAttribute('data-tone'))).toEqual(['warning', 'warning']); // the record and its history
    expect(host.textContent).toContain('Large sales order approval. Who approves: General manager, then Owner.');
    expect(host.textContent).toContain('75,001.12');
    expect([...host.querySelectorAll('ol li')].map((x) => x.textContent)).toEqual(['The sample month moved it to Pending approvalOct 26, 2026', 'The sample month created this recordOct 26, 2026']);
    expect(host.querySelector('a[href="/records/?type=customer&id=CUST-002"] bdi')!.textContent).toBe('Dar Al Wafa Distribution');
  });
  it('heads a record by the name the plan gives it, with its code beside it, and a document by its number', async () => {
    for (const [l, name] of [['en', 'Dar Al Wafa Distribution'], ['ar', 'دار الوفاء للتوزيع']] as const) {
      await show('type=customer&id=CUST-002', l);
      const h1 = host.querySelector('h1')!;
      expect([h1.textContent, h1.nextElementSibling!.textContent]).toEqual([name, 'CUST-002']);
      await show('type=sales_order&id=SO-0012', l);
      expect(host.querySelector('h1')!.textContent).toBe('SO-0012');
    }
  });
  it('says who adds records the month has none of, and gives a way back from an address that leads nowhere', async () => {
    const m = messages.en.records.plan;
    await show('type=sales_quote');
    expect(host.textContent).toContain('In your plan, these people can add them: Sales representative.');
    for (const [q, words, way] of [['type=unknown', m.noType, '/records/'], ['type=sales_quote&id=new', messages.en.records.form.noAccess, '/records/?type=sales_quote'], ['type=sales_quote&id=import', messages.en.records.form.noAccess, '/records/?type=sales_quote'], ['type=customer&id=CUST-900', m.noRecord, '/records/?type=customer']] as const) {
      await show(q);
      expect(host.textContent).toContain(words);
      expect(host.querySelector('a')!.getAttribute('href')).toBe(way);
      expect(host.querySelectorAll('h1')).toHaveLength(1);
      expect(marks()).toEqual([q.endsWith('new') || q.endsWith('import') ? 'error' : 'not-found']);
    }
  });
  it('follows its own links without loading the page, leaves every other click alone, and moves focus to the new heading', async () => {
    await show('');
    const link = host.querySelector<HTMLAnchorElement>('ul a')!;
    const click = (init: MouseEventInit) => { const e = new MouseEvent('click', { bubbles: true, cancelable: true, ...init }); act(() => { link.dispatchEvent(e); }); return e.defaultPrevented; };
    expect(click({ metaKey: true })).toBe(false);
    expect(nav.push).not.toHaveBeenCalled();
    expect(click({})).toBe(true);
    expect(nav.push).toHaveBeenCalledWith('/records/?type=customer');
    nav.at = new URLSearchParams('type=customer');
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><SessionProvider initial={session}><PlanRecordsPage /></SessionProvider></NextIntlClientProvider>));
    expect(document.activeElement).toBe(host.querySelector('h1'));
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('gives the import to the signed-in owner, on the built addresses too', async () => {
    for (const node of [undefined, <RecordPageScreen key="i" entityId="item" page="import" />]) {
      await show('type=item&id=import', 'en', node);
      expect(host.textContent).not.toContain(messages.en.records.import.noAccess);
      expect(host.textContent).toContain(messages.en.records.plan.visit);
      expect(host.querySelector('input[type="file"]')).not.toBeNull();
    }
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await show('', 'en', <RecordPageScreen entityId="item" page="import" />); // the sample company, without the switch
    expect(host.querySelector('input[type="file"]')).not.toBeNull();
    await show('', 'en', <RecordListScreen entityId="item" />);
    expect(host.querySelector('tbody a')!.getAttribute('href')).toBe('/records/item/ITM-001/');
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it.each(['en', 'ar'] as const)('says once on every list and record that the data is made up, in the frame, and not without the switch (%s)', async (l) => {
    const says = messages[l].demo.short;
    localStorage.setItem('platform.locale.v1', l);
    answer = json(200, { ...plan, signedIn: true }); // the same fake answers the frame's question about the session
    for (const q of ['type=customer', 'type=customer&id=CUST-001', 'type=customer&id=new', 'type=customer&id=import', 'type=customer&id=export']) {
      const text = (await show(q, l, <Providers initialLocale={l}><DemoArea brand={null}><PlanRecordsPage /></DemoArea></Providers>)).textContent!;
      expect(text, q).toContain(messages[l].shell.group.notice.practice);
      expect(text.split(says), q).toHaveLength(2);
      expect(text.indexOf(says), q).toBeLessThan(text.indexOf(host.querySelector('main h1')!.textContent!)); // above the page
    }
    localStorage.clear();
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    for (const page of [undefined, 'CUST-001', 'new', 'import', 'export']) {
      expect((await show('', l, <RecordPageScreen entityId="customer" page={page} />)).textContent, page).not.toContain(says);
    }
  });
  it.each([['en', 'sales'], ['ar', 'sales'], ['en', 'purchase'], ['ar', 'purchase']] as const)('says beside an invoice that its order still waits, entered or not (%s, %s)', async (l, side) => {
    const [order, invoice] = [`${side}_order`, `${side}_invoice`];
    const as = (from: string, to: string) => plan.entities.filter((e) => e.id === from).map((e) => ({ ...e, id: to, workflow: undefined }));
    const tools = plan.tools.filter((x) => x.entity === 'customer').flatMap((x) => [order, invoice].map((e) => ({ ...x, entity: e, name: x.name.replace('customer', e) })));
    const waiting = { reason: both('An approval', 'اعتماد'), approvers: [both('Owner', 'المالك')] };
    answer = json(200, {
      ...plan,
      entities: [...plan.entities.filter((e) => ![order, invoice].includes(e.id)), ...as('sales_order', order), ...as('sales_invoice', invoice)],
      tools: [...plan.tools.filter((x) => ![order, invoice].includes(x.entity)), ...tools],
      rows: { ...plan.rows, [order]: [{ id: 'O-1', waiting }, { id: 'O-2' }], [invoice]: [{ id: 'I-1', [order]: 'O-1' }, { id: 'I-2', [order]: 'O-1', waiting }, { id: 'I-3', [order]: 'O-2' }, { id: 'I-4', [order]: 'O-2', waiting }, { id: 'I-5' }] },
    });
    const says = l === 'ar' ? 'الأمر المرتبط بهذه الفاتورة، O-1، ما زال ينتظر موافقة شخص.' : 'The order behind this invoice, O-1, still waits for a person to approve it.';
    for (const [id, waits] of [['I-1', true], ['I-2', true], ['I-3', false], ['I-4', false], ['I-5', false]] as const) {
      const out = (await show(`type=${invoice}&id=${id}`, l)).textContent!;
      expect(out.split(says).length - 1, id).toBe(waits ? 1 : 0);
      expect(out.includes(says.split('O-1')[0]!), id).toBe(waits); // nor about another order
      expect(out.includes(messages[l].records.plan.held.title), id).toBe(id === 'I-2' || id === 'I-4'); // what the page said before stays
      if (id === 'I-1') expect(host.querySelector('p > span > bdi[dir="ltr"]')!.textContent).toBe('O-1');
    }
    expect((await show(`type=${order}&id=O-1`, l)).textContent).not.toContain(says);
    await show(`type=${invoice}&id=I-1`, l);
    const found = await axe.run(host, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } });
    expect(found.violations.map((v) => v.id)).toEqual([]);
  });
  it('has no accessibility findings', async () => {
    for (const q of ['', 'type=sales_order', 'type=sales_order&id=SO-0012', 'type=customer&id=new', 'type=customer&id=import', 'type=customer&id=export', 'type=sales_quote']) {
      await show(q, 'ar');
      const found = await axe.run(host, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } });
      expect(found.violations.map((v) => v.id), q).toEqual([]);
    }
  });
});

describe('what the visitor adds stays in this tab', () => {
  it('a new order: the plan\'s price, no tax or total, the next number, and it is there after a reload', async () => {
    await show('type=sales_order&id=new');
    expect(host.textContent).toContain(messages.en.records.plan.visitTotals);
    for (const [name, value] of [['customer', 'CUST-001'], ['order_date', '2026-10-30'], ['demo_item', 'ITEM-001'], ['demo_qty', '3']] as const) type(name, value);
    await submit();
    expect(host.querySelector('a[href="/records/?type=sales_order&id=SO-0013"]')).not.toBeNull();
    await show('type=sales_order&id=SO-0013');
    expect(host.textContent).not.toContain('45.15'); // no amount is worked out in the browser
    expect(readVisit('d1').sales_order![0]!.items).toEqual([{ item: 'ITEM-001', qty: '3', rate: aed('15.05') }]);
    expect(host.textContent).toContain('Owner created this record');
    expect(readVisit('d1').sales_order![0]!.total_amount).toBeUndefined();
    expect(readVisit('d2')).toEqual({}); // another plan
    expect(fetch).toHaveBeenCalledTimes(2); // the two pages; nothing was sent
  });
  it('a new record never takes the number of another one, typed or imported, whatever was edited before', () => {
    let visit: Visit = {};
    const write = (entityId: string, request: Partial<SubmitRequest>, of = plan) => {
      const done = saveVisit(of, visit, { entityId, action: { kind: request.recordId ? 'edit' : 'create', mode: 'direct' } as SubmitRequest['action'], values: {}, ...request }, 'en', {}, '2026-12-24T09:00:00.000Z');
      visit = done.visit;
      return done.result.status === 'saved_demo' ? done.result.recordId : done.result.status;
    };
    const named = (customer_name: string) => ({ values: { customer_name } });
    expect([write('customer', named('A')), write('customer', named('B')), write('customer', { recordId: 'CUST-003', ...named('A2') }), write('customer', named('C'))]).toEqual(['CUST-003', 'CUST-004', 'CUST-003', 'CUST-005']);
    write('customer', { recordId: 'CUST-003', ...named('A3') });
    write('customer', { rows: ['D', 'E', 'F'].map((customer_name) => ({ customer_name })) });
    const item = (item_code: string) => ({ values: { item_code, item_name: item_code, unit: 'piece' } });
    expect([write('item', item('P-1')), write('item', item('P-2')), write('item', { recordId: 'ITEM-002', ...item('P-3') }), write('item', item('P-4'))]).toEqual(['ITEM-002', 'ITEM-003', 'ITEM-002', 'ITEM-004']);
    expect(visit.customer!.map((r) => [r.id, r.customer_name]).sort()).toEqual([['CUST-003', 'A3'], ['CUST-004', 'B'], ['CUST-005', 'C'], ['CUST-006', 'D'], ['CUST-007', 'E'], ['CUST-008', 'F']]);
  });
  it('numbers of the plan that are out of order, very long or without digits at the end lose no record either', () => {
    const next = (ids: string[]) => {
      const of = { ...plan, rows: { customer: ids.map((id) => ({ id })) } } as unknown as PlanRecords;
      const rows = ['A', 'B'].map((customer_name) => ({ customer_name }));
      return saveVisit(of, {}, { entityId: 'customer', action: { kind: 'create', mode: 'direct' } as SubmitRequest['action'], values: {}, rows }, 'en', {}, '2026-12-24T09:00:00.000Z').visit.customer!.map((r) => r.id);
    };
    expect(next(['CUST-004', 'CUST-003'])).toEqual(['CUST-005', 'CUST-006']);
    expect(next(['C-0001', 'HQ'])).toEqual(['C-0002', 'C-0003']);
    expect(next(['CUST-99999999999999999999'])).toEqual(['CUST-100000000000000000000', 'CUST-100000000000000000001']);
  });
  it('what one visitor typed is gone for the next one in the same tab, also with the same plan', async () => {
    await show('type=customer&id=new');
    type('customer_name', 'Typed by the first');
    await submit();
    expect((await show('type=customer')).textContent).toContain('Typed by the first');
    forgetVisit(); // Sign out and Start again
    expect((await show('type=customer')).textContent).not.toContain('Typed by the first');
    expect(sessionStorage.length).toBe(0);
  });
  it('moves focus to the answer after each save', async () => {
    await show('type=customer&id=CUST-002');
    type('phone', 'abc');
    await submit();
    expect(document.activeElement!.textContent).toBe(`Mobile: ${messages.en.records.import.errors.notPhone}`);
    type('phone', '+971 000 000 0099');
    host.querySelector<HTMLElement>('[name="phone"]')!.focus();
    await submit();
    expect(document.activeElement!.textContent).toBe(messages.en.records.form.result.saved_demo);
  });
  it('an order for an item without a price is kept without amounts', async () => {
    await show('type=item&id=new');
    for (const [name, value] of [['item_code', 'PEN-9'], ['item_name', 'Pen'], ['unit', 'piece']] as const) type(name, value);
    await submit();
    await show('type=sales_order&id=new', 'ar');
    for (const [name, value] of [['customer', 'CUST-001'], ['order_date', '2026-10-30'], ['demo_item', 'ITEM-002'], ['demo_qty', '3']] as const) type(name, value);
    await submit();
    expect(host.textContent).toContain(messages.ar.records.form.result.saved_demo);
    expect(readVisit('d1').sales_order![0]!.items).toEqual([{ item: 'ITEM-002', qty: '3' }]);
  });
  it('an amount below zero and a code that another record has are refused by name', async () => {
    const e = messages.en.records.import.errors;
    await show('type=item&id=new');
    for (const [name, value] of [['item_code', 'item-001'], ['item_name', 'Pen'], ['unit', 'piece'], ['selling_price', '-0.5']] as const) type(name, value);
    await submit();
    expect(host.textContent).toContain(`Item code: ${e.taken}`);
    expect(host.textContent).toContain(`: ${e.belowZero}`);
    expect(sessionStorage.length).toBe(0);
    type('item_code', 'PEN-9');
    type('selling_price', '0.5');
    await submit();
    expect(host.textContent).toContain(messages.en.records.form.result.saved_demo);
    await show('type=item&id=ITEM-002'); // its own code is no other record's
    type('item_name', 'Blue pen');
    await submit();
    expect(host.textContent).toContain(messages.en.records.form.result.saved_demo);
  });
  const order = (quantity: string, mode = 'direct', kind = 'create', visit: Visit = {}) =>
    saveVisit(plan, visit, { entityId: 'sales_order', action: { kind, mode } as SubmitRequest['action'], values: { customer: 'CUST-001', order_date: '2026-10-30', demo_item: 'ITEM-001', demo_qty: quantity } }, 'en', {}, '2026-12-24T09:00:00.000Z');
  it('refuses an action that needs approval or is not a create or an edit, and keeps nothing', () => {
    expect([order('3', 'needs_approval'), order('3', 'direct', 'cancel'), order('3', 'direct', 'transition')].map((d) => d.result.status)).toEqual(['refused', 'refused', 'refused']);
    expect(sessionStorage.length).toBe(0);
  });
  it.each(['0', '10000', '1e3', '-1', '1.5', ''])('refuses the quantity %j', (quantity) => {
    expect(order(quantity).result).toEqual({ status: 'refused' });
    expect(sessionStorage.length).toBe(0);
  });
  it('takes the quantities at both ends', () => {
    expect([order('1'), order('9999')].map((d) => d.result.status)).toEqual(['saved_demo', 'saved_demo']);
  });
  it('a price that is not a number is named at the item, and nothing is saved', async () => {
    const bad = { item: [{ ...plan.rows.item![0]!, selling_price: aed('15,0x') }] } as unknown as Visit;
    expect(order('3', 'direct', 'create', bad).result).toEqual({ status: 'invalid', errors: [{ fieldId: 'demo_item', code: 'notNumber' }] });
    sessionStorage.setItem('seshna.demo.records.v1', JSON.stringify({ planDigest: 'd1', rows: bad }));
    await show('type=sales_order&id=new');
    for (const [name, value] of [['customer', 'CUST-001'], ['order_date', '2026-10-30'], ['demo_item', 'ITEM-001'], ['demo_qty', '3']] as const) type(name, value);
    await submit();
    expect(document.activeElement!.textContent).toBe(`${messages.en.records.demo.item}: ${messages.en.records.import.errors.notNumber}`);
    expect(readVisit('d1').sales_order).toBeUndefined();
  });
  it('an edited record keeps its place in the list', () => {
    let visit: Visit = {};
    const write = (customer_name: string, recordId?: string) => {
      visit = saveVisit(plan, visit, { entityId: 'customer', recordId, action: { kind: recordId ? 'edit' : 'create', mode: 'direct' } as SubmitRequest['action'], values: { customer_name } }, 'en', {}, '2026-12-24T09:00:00.000Z').visit;
    };
    write('A');
    write('B');
    write('Edited first', 'CUST-001');
    write('A2', 'CUST-003');
    expect(planView(plan, visit, 'en').rows.customer!.map((r) => r.id)).toEqual(['CUST-001', 'CUST-002', 'CUST-003', 'CUST-004']);
  });
  it('names the lines of a document for a screen reader', async () => {
    await show('type=sales_order&id=SO-0012');
    const named = [...host.querySelectorAll('section[aria-labelledby]')].map((s) => document.getElementById(s.getAttribute('aria-labelledby')!)!.textContent);
    expect(named).toContain(host.querySelector('table caption')!.textContent);
  });
  it.each(['en', 'ar'] as const)('heads the import with the plural name (%s)', async (l) => {
    await show('type=item&id=import', l);
    const item = fixtureData.entities.find((e) => e.id === 'item')!;
    expect(host.querySelector('h1')!.textContent).toBe(messages[l].records.import.title.replace('{entity}', (item.pluralLabels as Record<string, string>)[l]!));
  });
  it('keeps the focus on the way on after "Go back", from the question and from a failed import', async () => {
    const m = messages.en.records.import;
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full', 'QuotaExceededError'); });
    await show('type=item&id=import');
    await choose('Item code,Item name,Unit\nA-1,Pen,piece');
    await press('Next', 'Next', messages.en.records.confirm.back);
    expect(document.activeElement!.textContent).toBe(m.next);
    await press('Next', 'Confirm', m.back);
    expect(document.activeElement!.textContent).toBe(m.next);
    full.mockRestore();
  });
  it('says so when this browser has no room left', async () => {
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full', 'QuotaExceededError'); });
    await show('type=customer&id=CUST-002');
    type('phone', '+971 000 000 0099');
    await submit();
    expect(host.textContent).toContain(messages.en.records.form.result.not_kept);
    full.mockRestore();
  });
  it('the check before an import finds what the save refuses, and a failed import says that nothing was imported', async () => {
    const m = messages.en.records.import;
    await show('type=item&id=import');
    await choose('Item code,Item name,Unit,Selling price\nA-1,Pen,piece,1\nA-2,Pad,,x\nITEM-001,Ink,piece,2\na-1,Pen,piece,3\nA-3,Cap,piece,-1\nA-3,Cap,piece,4');
    await press('Next');
    const lines = [...host.querySelectorAll('tbody tr')].map((r) => [...r.children].slice(0, 2).map((c) => c.textContent));
    expect(lines.slice(1)).toEqual([['4', `Item code: ${m.errors.taken}`], ['5', `Item code: ${m.errors.taken}`], ['6', `Selling price: ${m.errors.belowZero}`], ['2', m.preview.valid], ['7', m.preview.valid]]); // a skipped line keeps no code
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full', 'QuotaExceededError'); });
    await press('Next', 'Confirm');
    expect(document.activeElement!.textContent).toBe(m.notImported + messages.en.records.form.result.not_kept);
    full.mockRestore();
    await press(m.back, 'Next', 'Confirm');
    expect(host.textContent).toContain('2 records added');
    expect(readVisit('d1').item!.map((r) => r.item_code)).toEqual(['A-1', 'A-3']);
  });
  it('an import that the save refuses names the line, the field and the problem', async () => {
    const save = async () => ({ status: 'invalid' as const, errors: [{ fieldId: 'item_code', code: 'taken' as const }], row: 1 });
    await show('', 'en', <ImportWizard data={planView(plan, {}, 'en')} entityId="item" caller={{ roleIds: ['owner'] }} save={save} />);
    await choose('Item code,Item name,Unit\nA-1,Pen,piece\nA-2,Pad,\nA-3,Ink,piece');
    await press('Next', 'Next', 'Confirm');
    expect(document.activeElement!.textContent).toBe(`${messages.en.records.import.notImported}Line 4. Item code: ${messages.en.records.import.errors.taken}`);
  });
  it('invisible signs do not stay in a record that is typed or imported', async () => {
    await show('type=customer&id=CUST-002');
    type('phone', '+971 000\u200b 000 0099');
    type('customer_name', 'Dar\u202e Al\u2066 Wafa\u200b Trading\ufeff');
    await submit();
    expect(readVisit('d1').customer![0]).toMatchObject({ customer_name: 'Dar Al Wafa Trading', phone: '+971 000 000 0099' });
    await show('type=customer&id=import');
    await choose('Customer name,Mobile\nBlue\u202e Door\u200b,+971 000 000 0013\n\u200b\u2066,+971 000 000 0014');
    await press('Next', 'Next', 'Confirm');
    expect(readVisit('d1').customer!.map((r) => r.customer_name)).toEqual(['Dar Al Wafa Trading', 'Blue Door']);
    const view = planView(plan, {}, 'en');
    const importPlan = buildImportPlan(view, 'customer', { roleIds: ['owner'] }, 'en')!;
    const { rows } = validateRows([['\u200b\u2066']], ['customer_name'], importPlan, view);
    expect(rows[0]!.errors.map((e) => e.code)).toContain('required'); // only signs that nobody sees is nothing typed
  });
  it('an edit keeps both languages of a name that did not change, and names the field that is wrong', async () => {
    await show('type=customer&id=CUST-002');
    type('phone', 'abc');
    await submit();
    expect(host.textContent).toContain(`Mobile: ${messages.en.records.import.errors.notPhone}`);
    expect(sessionStorage.length).toBe(0);
    type('phone', '+971 000 000 0099');
    type('credit_limit', '9000');
    await submit();
    expect(host.textContent).toContain(messages.en.records.form.result.saved_demo);
    await show('type=customer', 'ar');
    expect(host.textContent).toContain('دار الوفاء للتوزيع');
    expect(host.textContent).toContain('9,000.00');
  });
  it('an edited record still shows what the judge approved: its state and history are the plan\'s', async () => {
    const order = plan.rows.sales_order![0]!;
    const edit = { ...order, order_date: '2026-10-27', history: [{ at: '2026-12-24T09:00:00.000Z', by: both('Owner', 'المالك'), event: 'updated' }, ...(order.history as unknown[])] };
    const now = { ...order, state: 'approved', waiting: undefined, history: [{ at: '2026-10-26', by: both('Owner', 'المالك'), event: 'state', to: 'approved' }, ...(order.history as unknown[])] };
    const [row] = planView({ ...plan, rows: { ...plan.rows, sales_order: [now] } } as unknown as PlanRecords, { sales_order: [edit] } as unknown as Visit, 'en').rows.sales_order!;
    expect(row).toMatchObject({ order_date: '2026-10-27', state: 'approved', waiting: undefined, total_amount: aed('75001.12') });
    expect((row!.history as ReadonlyArray<{ event: string }>).map((h) => h.event)).toEqual(['updated', 'state', 'state', 'created']);
  });
  it('a list goes out as CSV and comes back in', async () => {
    const view = planView(plan, {}, 'en');
    const caller = { roleIds: ['owner'] };
    const [head, ...body] = parseCsv(buildExportModel(view, 'customer', caller, 'en', 'No.', { yes: 'Yes', no: 'No' })!.csv).rows;
    const importPlan = buildImportPlan(view, 'customer', caller, 'en')!;
    expect(validateRows(body, autoMap(head!, importPlan, view), importPlan, view)).toMatchObject({ validCount: 2, invalidCount: 0 });
    await show('type=customer&id=import');
    const csv = `Customer name,Mobile\n${Array.from({ length: 200 }, (_, i) => `${'Very long shop name '.repeat(6)}${i},+971 000 000 0000`).join('\n')}`;
    await choose(csv);
    await press('Next', 'Next', 'Confirm');
    expect(host.textContent).toContain('200 records added');
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    await show('type=customer');
    expect(host.textContent).toContain('202 records');
    expect(readVisit('d1').customer!.at(-1)).toMatchObject({ id: 'CUST-202', customer_code: 'CUST-202' });
  });
  it('trusts nothing it finds in storage', () => {
    for (const bad of ['{', '[]', '{"planDigest":"d1","rows":[1]}', '{"planDigest":"d1","rows":{"customer":[{"x":1}],"item":7}}']) {
      sessionStorage.setItem('seshna.demo.records.v1', bad);
      expect(readVisit('d1')).toEqual({});
    }
  });
});

it('colours a step as waiting only when a person is waited for', () => {
  const view = planView(plan, {}, 'en');
  const flow = view.workflows[0]!;
  expect(flow.states.map((s) => [s.id, stateTone(view, 'sales_order', flow, s.id)])).toContainEqual(['approved', 'neutral']);
  expect(stateTone(view, 'sales_order', flow, 'pending_approval')).toBe('warning');
});

it('leaves out columns that say nothing, keeps total and status near the start, and keeps the product addresses without the switch', () => {
  const view = planView(plan, {}, 'en');
  const shown = (type: string, data = view) => listColumns(data, type, buildListModel(data, type, { roleIds: ['owner'] }, 'en')!.columns).map((c) => c.id);
  expect(shown('item')).toEqual(['item_name', 'unit', 'selling_price']);
  expect(shown('customer')).toEqual(['customer_name', 'phone', 'credit_limit']);
  expect(shown('sales_quote')).toEqual(buildListModel(view, 'sales_quote', { roleIds: ['owner'] }, 'en')!.columns.map((c) => c.id)); // no rows: all of them
  const branch = { id: 'branch', type: 'string', labels: both('Branch', 'الفرع') };
  const wide = { ...view, entities: view.entities.map((e) => (e.id === 'sales_order' ? { ...e, fields: [...e.fields, branch] } : e)), rows: { ...view.rows, sales_order: view.rows.sales_order!.map((r) => ({ ...r, branch: 'hq' })) } };
  expect(shown('sales_order', wide)).toEqual(['customer', 'order_date', 'total_amount', 'state', 'branch']);
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
  expect([recordHref('item'), recordHref('item', 'ITM-001')]).toEqual(['/records/item/', '/records/item/ITM-001/']);
});

describe('a busy demo on the records pages (WEB-062)', () => {
  it.each(['en', 'ar'] as const)('says try again, not that the records did not load, in %s', async (l) => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'busy', message: both('Wait.', 'انتظر.') } }), { status: 429 })));
    vi.useFakeTimers();
    try {
      nav.at = new URLSearchParams('');
      host = document.body.appendChild(document.createElement('div'));
      root = createRoot(host);
      await act(async () => root!.render(<NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC"><SessionProvider initial={session}><PlanRecordsPage /></SessionProvider></NextIntlClientProvider>));
      await act(async () => { await vi.advanceTimersByTimeAsync(40_000); });
      expect(host.textContent).toContain(messages[l].practice.busy);
      expect(host.textContent).not.toContain(messages[l].records.plan.error.title);
    } finally {
      vi.useRealTimers();
    }
  });
});
