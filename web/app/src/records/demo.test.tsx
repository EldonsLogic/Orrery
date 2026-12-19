// @vitest-environment jsdom
// WEB-062: the demo store keeps sample records in this tab only, and every screen reads the same figures.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { RecordFormScreen, RecordListScreen } from '../components/records/DemoScreens';
import { RecordForm } from '../components/records/RecordForm';
import { SessionProvider } from '../components/shell/SessionProvider';
import { fixtureHomePort } from '../home/port';
import { messages, type Locale } from '../i18n';
import { fakePort } from '../reports/fixture';
import { fixtureSession } from '../lib/session';
import { buildActions } from './actions';
import { demoData, demoHomePort, demoIds, demoReportsPort, demoStoreEnabled } from './demoStore';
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

const order = (qty: string) =>
  submitAction({ entityId: 'sales_order', action: action('sales_order'), scope: 't1', values: { customer: 'CUST-001', order_date: '2026-11-20', demo_item: 'ITM-001', demo_qty: qty } });

const params = { period: '2026-11', as_of: '2026-11-30', currency: 'SAR' };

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

  it('ignores typed computed values and refuses a bad quantity or an empty required field', async () => {
    const forged = await submitAction({ entityId: 'sales_order', action: action('sales_order'), scope: 't1', values: { customer: 'CUST-001', order_date: '2026-11-20', total_amount: '999999.00', subtotal: '999999.00' } });
    expect(forged.status).toBe('refused');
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
  ])('survives malformed storage: %s', async (bad) => {
    sessionStorage.setItem('seshna.demo.v1.t1', bad);
    expect(demoData(fixtureData, 't1').rows.customer).toHaveLength(3);
    const report = await demoReportsPort(fakePort(['owner']), 't1').run('owner_dashboard', params);
    expect(report.ok && report.result.rows.find((r) => r.metric_id === 'sales.revenue')!.value).toBe('184250.50');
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

describe('the sales figure', () => {
  it('is the same on home and reports, with and without new orders', async () => {
    const { claims } = fixtureSession as Extract<typeof fixtureSession, { status: 'ready' }>;
    const read = async () => {
      const home = await demoHomePort(fixtureHomePort, 't1').overview(claims);
      const report = await demoReportsPort(fakePort(['owner']), 't1').run('owner_dashboard', params);
      if (!report.ok) throw new Error(report.code);
      return {
        home: home!.kpis.find((k) => k.id === 'sales_month')!,
        sales: report.result.rows.find((r) => r.metric_id === 'sales.revenue')!.value,
        orders: report.result.rows.find((r) => r.metric_id === 'sales.order_count')!.value,
      };
    };
    const before = await read();
    expect(before).toMatchObject({ sales: '184250.50', orders: 42, home: { value: { amount: 184250.5 } } });
    await order('3');
    const after = await read();
    expect(after).toMatchObject({ sales: '184324.00', orders: 43, home: { value: { amount: 184324 } } });
    expect(after.home.change).toBeUndefined();
    expect(after.home.trend).toBeUndefined();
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
