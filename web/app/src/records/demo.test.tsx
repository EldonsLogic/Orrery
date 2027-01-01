// @vitest-environment jsdom
// WEB-062: the demo store keeps sample records in this tab only, and every screen reads the same figures.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { RecordFormScreen, RecordListScreen } from '../components/records/DemoScreens';
import { RecordForm } from '../components/records/RecordForm';
import ReportsPage from '../app/(app)/reports/page';
import { DemoHome } from '../components/home/DemoHome';
import { SessionProvider, type PlanPort } from '../components/shell/SessionProvider';
import { samplePlan } from '../access/sample';
import { messages, type Locale } from '../i18n';
import { buildActions } from './actions';
import { demoData, demoIds, demoStoreEnabled, draftOrders } from './demoStore';
import { fixtureData } from './fixture/rows';
import { submitAction } from './submitAction';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const action = (entityId: string, recordId?: string) =>
  buildActions({
    entity: fixtureData.entities.find((e) => e.id === entityId)!,
    tools: fixtureData.tools,
    caller: { roleIds: ['owner'] },
    record: recordId ? fixtureData.rows[entityId]!.find((r) => r.id === recordId) : undefined,
  }).find((a) => a.kind === (recordId ? 'edit' : 'create'))!;

const order = (qty: string, extra: Record<string, string> = {}, scope = 't1') =>
  submitAction({ entityId: 'sales_order', action: action('sales_order'), scope, values: { customer: 'CUST-001', order_date: '2026-11-20', demo_item: 'ITM-001', demo_qty: qty, ...extra } });

beforeEach(() => {
  sessionStorage.clear();
  vi.stubEnv('NEXT_PUBLIC_DEMO_STORE', '1');
});
afterEach(() => vi.unstubAllEnvs());

describe('demo store flag', () => {
  it('is off by default: nothing is stored', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_STORE', '');
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', '');
    expect(demoStoreEnabled()).toBe(false);
    expect(await order('2')).toEqual({ status: 'waiting_for_gateway' });
    expect(sessionStorage.length).toBe(0);
  });
  it('is on with a services URL', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_STORE', '');
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://localhost:9999');
    expect(demoStoreEnabled()).toBe(true);
  });
});

describe('demo writes', () => {
  it('adds a customer for this workspace only and edits it', async () => {
    const made = await submitAction({ entityId: 'customer', action: action('customer'), scope: 't1', values: { customer_name: 'New Sample Co' } });
    expect(made).toEqual({ status: 'saved_demo', recordId: 'CUST-004' });
    expect(demoData(fixtureData, 't1').rows.customer!.at(-1)).toMatchObject({ id: 'CUST-004', customer_name: 'New Sample Co' });
    expect(demoData(fixtureData, 't2').rows.customer).toHaveLength(3);
    await submitAction({ entityId: 'customer', recordId: 'CUST-001', action: action('customer', 'CUST-001'), scope: 't1', values: { customer_name: 'Renamed Co' } });
    const first = demoData(fixtureData, 't1').rows.customer![0]!;
    expect(first).toMatchObject({ customer_name: 'Renamed Co', credit_limit: { value: '50000.00', currency: 'SAR' } });
  });

  it('computes the order line and subtotal from the item price, and leaves tax to the tax service', async () => {
    expect(await order('3')).toEqual({ status: 'saved_demo', recordId: 'SO-00007' });
    const row = demoData(fixtureData, 't1').rows.sales_order!.at(-1)!;
    expect(row).toMatchObject({ state: 'draft', subtotal: { value: '73.50', currency: 'SAR' } });
    expect(row.items).toEqual([{ item: 'ITM-001', qty: '3', rate: { value: '24.50', currency: 'SAR' }, amount: { value: '73.50', currency: 'SAR' } }]);
    expect(row.total_amount).toBeUndefined();
    expect(row.vat_amount).toBeUndefined();
  });

  it('ignores typed computed values', async () => {
    expect((await order('3', { vat_amount: '999999.00', total_amount: '999999.00' })).status).toBe('saved_demo');
    const row = demoData(fixtureData, 't1').rows.sales_order!.at(-1)!;
    expect(row.vat_amount).toBeUndefined();
    expect(row.total_amount).toBeUndefined();
  });

  it('refuses a bad quantity, a missing item or an empty required field', async () => {
    const noItem = await submitAction({ entityId: 'sales_order', action: action('sales_order'), scope: 't1', values: { customer: 'CUST-001', order_date: '2026-11-20' } });
    expect(noItem.status).toBe('refused');
    expect((await order('1.5')).status).toBe('refused');
    expect((await order('0')).status).toBe('refused');
    expect((await submitAction({ entityId: 'customer', action: action('customer'), scope: 't1', values: { customer_name: ' ' } })).status).toBe('refused');
    expect(sessionStorage.length).toBe(0);
  });

  it('never runs a needs-approval action, and never stores bulk rows or other entities', async () => {
    const gated = { ...action('customer'), risk: 'R3' as const, mode: 'needs_approval' as const };
    expect(await submitAction({ entityId: 'customer', action: gated, scope: 't1', values: { customer_name: 'X' } })).toEqual({ status: 'refused' });
    expect((await submitAction({ entityId: 'customer', action: action('customer'), scope: 't1', values: {}, rows: [{ customer_name: 'X' }] })).status).toBe('waiting_for_gateway');
    expect((await submitAction({ entityId: 'item', action: action('item'), scope: 't1', values: { item_name: 'X' } })).status).toBe('waiting_for_gateway');
    expect(sessionStorage.length).toBe(0);
  });

  it.each([
    'null',
    '[]',
    '{"sales_order":null}',
    '{"customer":{"a":{},"b":{}}}',
    '{"sales_order":{"SO-00009":{"id":"SO-00009"}}}',
    '{"constructor":{"a":{"id":"a"}}}',
    '{"__proto__":{"a":{"id":"a"}}}',
  ])('survives malformed storage: %s', async (bad) => {
    sessionStorage.setItem('seshna.demo.v1.t1', bad);
    expect(demoData(fixtureData, 't1').rows.customer).toHaveLength(3);
    expect(draftOrders('t1', '2026-11')).toEqual({ total: 0, count: 0, value: '0.00' });
    expect((await order('1')).status).toBe('saved_demo');
  });

  it('refuses a money value that is not a number', async () => {
    const answer = await submitAction({ entityId: 'customer', recordId: 'CUST-001', action: action('customer', 'CUST-001'), scope: 't1', values: { credit_limit: 'lots' } });
    expect(answer.status).toBe('refused');
    expect(sessionStorage.length).toBe(0);
  });

  it('stops at the number of pages built for new records', async () => {
    const ids = demoIds('customer');
    expect(ids[0]).toBe('CUST-004');
    for (let i = 0; i < ids.length; i++) await submitAction({ entityId: 'customer', action: action('customer'), scope: 't1', values: { customer_name: `C${i}` } });
    expect((await submitAction({ entityId: 'customer', action: action('customer'), scope: 't1', values: { customer_name: 'one more' } })).status).toBe('refused');
  });
});

describe('draft orders', () => {
  it('counts only new orders dated in the month, before tax', async () => {
    await order('3');
    await order('2', { order_date: '2026-03-20' });
    await submitAction({ entityId: 'sales_order', recordId: 'SO-00001', action: action('sales_order', 'SO-00001'), scope: 't1', values: { order_date: '2026-11-02' } });
    expect(draftOrders('t1', '2026-11')).toEqual({ total: 2, count: 1, value: '73.50' });
    expect(draftOrders('t1', '2026-10')).toEqual({ total: 2, count: 0, value: '0.00' });
    expect(draftOrders('t2', '2026-11')).toEqual({ total: 0, count: 0, value: '0.00' });
  });
});

describe('home and reports', () => {
  let root: Root;
  let host: HTMLElement;
  const mount = async (l: Locale, node: ReactElement, planPort?: PlanPort) => {
    host = document.body.appendChild(document.createElement('div'));
    root = createRoot(host);
    await act(async () => root.render(<NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC"><SessionProvider planPort={planPort}>{node}</SessionProvider></NextIntlClientProvider>));
  };
  beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
  const line = () => host.querySelector('[data-testid="draft-orders"]')?.textContent;

  it.each([
    ['home', <DemoHome key="h" />, '482,350'],
    ['reports', <ReportsPage key="r" />, '184,250.50'],
  ] as const)('keeps the %s sales figure and shows draft orders on their own line', async (_, page, sample) => {
    await order('3', {}, 'tenant-fixture-a');
    await mount('en', page);
    expect(host.textContent).toContain(sample);
    expect(line()).toContain('Draft orders dated November 2026, before tax: 1 order, SAR 73.50');
  });

  it('keeps the line on home from a person who may not read the orders', async () => {
    await order('3', {}, 'tenant-fixture-a');
    const roles = samplePlan.roles.map((x) => ({ ...x, permissions: x.permissions.filter((p) => p.entity !== 'sales_order') }));
    await mount('en', <DemoHome />, { now: () => ({ ...samplePlan, roles }) });
    expect(host.textContent).toContain('482,350');
    expect(line()).toBeUndefined();
  });

  it('shows the line in Arabic', async () => {
    await order('3', {}, 'tenant-fixture-a');
    await mount('ar', <DemoHome />);
    expect(line()).toContain('قبل الضريبة');
    expect(line()).toContain(`73.50 ${messages.ar.home.currency.SAR}`);
    expect(line()).not.toContain('SAR');
  });

  it('says none for the month when the tab only has orders dated elsewhere', async () => {
    await order('3', { order_date: '2026-03-20' }, 'tenant-fixture-a');
    await mount('en', <DemoHome />);
    expect(line()).toContain('0 orders, SAR 0.00');
  });

  it('follows the period picked on reports', async () => {
    await order('3', {}, 'tenant-fixture-a');
    await mount('en', <ReportsPage />);
    const select = host.querySelector('select')!;
    await act(async () => {
      select.value = '2026-10';
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    expect(line()).toContain('October 2026, before tax: 0 orders');
  });

  it('has no line without new orders or in a default build', async () => {
    await mount('en', <DemoHome />);
    expect(line()).toBeUndefined();
    await order('3', {}, 'tenant-fixture-a');
    vi.stubEnv('NEXT_PUBLIC_DEMO_STORE', '');
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', '');
    act(() => root.unmount());
    host.remove();
    await mount('en', <ReportsPage />);
    expect(line()).toBeUndefined();
  });
});

describe('the create form', () => {
  let root: Root;
  let host: HTMLElement;
  const mount = (l: Locale, node: ReactElement) => {
    host = document.body.appendChild(document.createElement('div'));
    root = createRoot(host);
    act(() => root.render(<NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC">{node}</NextIntlClientProvider>));
  };
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });
  it.each(['en', 'ar'] as const)('asks for an item and a quantity on a new demo order (%s)', (l) => {
    mount(l, <RecordForm data={fixtureData} entityId="sales_order" caller={{ roleIds: ['owner'] }} scope="t1" />);
    expect(host.querySelector('input[name="demo_qty"]')).not.toBeNull();
    expect(host.textContent).toContain(messages[l].records.demo.quantity);
  });
  it('shows a saved order on its list and detail screens, with the sample-data note', async () => {
    await order('3');
    sessionStorage.setItem('seshna.demo.v1.tenant-fixture-a', sessionStorage.getItem('seshna.demo.v1.t1')!);
    mount('en', <SessionProvider><RecordListScreen entityId="sales_order" /><RecordFormScreen entityId="sales_order" recordId="SO-00007" /></SessionProvider>);
    await act(async () => {});
    expect(host.querySelector('a[href="/records/sales_order/SO-00007/"]')).not.toBeNull();
    expect(host.querySelector('h1 bdi')?.textContent).toBeDefined();
    expect(host.textContent).toContain('73.50');
    expect(host.textContent).toContain(messages.en.records.demo.note);
  });
  it('has no extra inputs in a default build', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_STORE', '');
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', '');
    mount('en', <RecordForm data={fixtureData} entityId="sales_order" caller={{ roleIds: ['owner'] }} />);
    expect(host.querySelector('input[name="demo_qty"]')).toBeNull();
  });
});
