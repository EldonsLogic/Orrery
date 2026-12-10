// WEB-025: server-render each department home in rtl and ltr (same approach as reports.test.tsx; no jsdom) plus model checks.
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { messages } from '../i18n';
import { DepartmentsMessages, DepartmentsView, HomeView, listDepartments, loadHome } from '../components/departments/DepartmentsView';
import { fakePort, fixtureHomes, INJECTION } from './fixture';
import { departmentMessages } from './messages';
import type { DepartmentHome, DepartmentId, DepartmentsPort } from './types';

const keys = (o: unknown, p = ''): string[] =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) => (typeof v === 'object' && v !== null ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
const at = (o: unknown, path: string) => path.split('.').reduce<unknown>((a, k) => (a as Record<string, unknown> | undefined)?.[k], o);

const render = (node: ReactElement, locale: 'ar' | 'en') =>
  renderToString(
    <div dir={locale === 'ar' ? 'rtl' : 'ltr'}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <DepartmentsMessages>{node}</DepartmentsMessages>
      </NextIntlClientProvider>
    </div>,
  );

const IDS: DepartmentId[] = ['sales', 'purchasing', 'inventory', 'accounting'];
const linkable = ['sales_order', 'sales_invoice', 'customer', 'item'];
const home = (id: DepartmentId): DepartmentHome => fixtureHomes.find((h) => h.id === id)!;

describe('department catalogue', () => {
  it('has the same keys in ar and en and no empty strings', () => {
    expect(keys(departmentMessages.ar).sort()).toEqual(keys(departmentMessages.en).sort());
    for (const l of ['ar', 'en'] as const) expect(JSON.stringify(departmentMessages[l])).not.toContain('""');
  });
  it('labels every fixture string in both languages and never names the engine', () => {
    for (const h of fixtureHomes)
      for (const l of ['ar', 'en'] as const) {
        const c = departmentMessages[l];
        for (const f of h.figures) expect(typeof at(c, f.label_key)).toBe('string');
        for (const a of h.attention) expect(typeof at(c, `attention.items.${a.key}`)).toBe('string');
        for (const q of h.quick) expect(typeof at(c, `quick.${q.key}`)).toBe('string');
        for (const r of h.recent) {
          expect(typeof at(c, `recent.entities.${r.entity}`)).toBe('string');
          expect(typeof at(c, `recent.states.${r.state_key}`)).toBe('string');
        }
      }
    expect(JSON.stringify(departmentMessages)).not.toMatch(new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i'));
  });
  it('has a plain sentence for every refusal code and shows no code in it', () => {
    for (const c of ['DEP-001', 'DEP-002']) for (const l of ['ar', 'en'] as const) expect(String(at(departmentMessages[l], `errors.${c}`))).not.toMatch(/DEP/);
  });
});

describe('fake port', () => {
  it('lists only departments the caller role may see and refuses the rest', async () => {
    expect(await fakePort(['accountant']).list()).toEqual(['sales', 'purchasing', 'accounting']);
    expect(await fakePort(['warehouse_keeper']).home('sales')).toEqual({ ok: false, code: 'DEP-001' });
    expect(await fakePort(['nobody']).list()).toEqual([]);
  });
  it('keeps money as a string', async () => {
    const a = await fakePort().home('sales');
    expect(a.ok && a.home.figures[0].value).toBe('184250.50');
  });
});

describe('department home screens', () => {
  for (const id of IDS) {
    it(`renders the ${id} home in Arabic (rtl) and English (ltr) with figures, queues and links`, () => {
      const en = render(<HomeView home={home(id)} linkable={linkable} />, 'en');
      expect(en).toContain(departmentMessages.en.sections.figures);
      expect(en).toContain(departmentMessages.en.sections.attention);
      expect(en).toContain(departmentMessages.en.sections.recent);
      expect(en).toContain('<table');
      for (const f of home(id).figures) expect(en).toContain(String(at(departmentMessages.en, f.label_key)));
      const ar = render(<HomeView home={home(id)} linkable={linkable} />, 'ar');
      expect(ar.startsWith('<div dir="rtl"')).toBe(true);
      expect(ar).toContain(departmentMessages.ar.sections.figures);
      for (const f of home(id).figures) expect(ar).toContain(String(at(departmentMessages.ar, f.label_key)));
      for (const m of ar.matchAll(/style="([^"]*)"/g)) expect(m[1]).not.toMatch(/(?:^|[;\s-])(?:left|right)\s*:|text-align|float/i);
    });
  }
  it('keeps every digit of a money figure and links only to lists that exist', () => {
    const sales = render(<HomeView home={home('sales')} linkable={linkable} />, 'en');
    expect(sales).toContain('184,250.50');
    expect(sales).toContain('SAR');
    expect(sales).toContain('href="/records/sales_order"');
    const purchasing = render(<HomeView home={home('purchasing')} linkable={linkable} />, 'en');
    expect(purchasing).not.toContain('/records/purchase_order');
    expect(purchasing).toContain(departmentMessages.en.attention.items.pos_to_approve);
  });
  it('hides empty queues and says so when none is left', () => {
    const quiet = { ...home('accounting'), attention: [{ key: 'payments_unmatched', entity: 'payment', count: 0 }] };
    const out = render(<HomeView home={quiet} linkable={linkable} />, 'en');
    expect(out).toContain(departmentMessages.en.attention.empty);
    expect(out).not.toContain(departmentMessages.en.attention.items.payments_unmatched);
  });
  it('renders untrusted record titles as plain text', () => {
    const h = { ...home('sales'), recent: [{ entity: 'sales_order', id: 'x', title: INJECTION, state: 'draft', state_key: 'draft' }] };
    const out = render(<HomeView home={h} linkable={linkable} />, 'en');
    expect(out).not.toContain('<img');
    expect(out).toContain('&lt;img');
  });
  it('shows an unknown figure or state as a neutral label, never its key', () => {
    const h = {
      ...home('sales'),
      figures: [{ ...home('sales').figures[0], label_key: 'metrics.nope' }],
      recent: [{ entity: 'mystery', id: 'x', title: 'X-1', state: 'weird', state_key: 'weird' }],
    };
    const out = render(<HomeView home={h} linkable={linkable} />, 'en');
    expect(out).toContain(departmentMessages.en.state.unknownLabel);
    expect(out).toContain(departmentMessages.en.state.unknownState);
    expect(out).not.toContain('metrics.nope');
  });
  it('renders the loading state with department tabs placeholder in both directions', () => {
    const ar = render(<DepartmentsView port={fakePort()} department="sales" linkable={linkable} />, 'ar');
    expect(ar).toContain(departmentMessages.ar.names.sales);
    expect(ar).toContain(departmentMessages.ar.state.loading);
    expect(ar.startsWith('<div dir="rtl"')).toBe(true);
    expect(render(<DepartmentsView port={fakePort()} department="inventory" />, 'en')).toContain(departmentMessages.en.names.inventory);
  });
});

describe('record titles', () => {
  it('use automatic direction (bdi), never a forced left-to-right', () => {
    const out = render(<HomeView home={home('sales')} linkable={linkable} />, 'ar');
    const first = home('sales').recent[0].title;
    expect(out).toMatch(new RegExp(`<bdi(?: lang="(?:ar|en)")?>[^<]*${first.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`));
    for (const m of out.matchAll(/<th scope="row"[^>]*>(.*?)<\/th>/g)) expect(m[1]).not.toContain('dir=');
  });
  it('carry the language of their script (QA-014 A-11)', () => {
    const h = { ...home('sales'), recent: [{ entity: 'sales_order', id: 'x', title: 'طلب العميل', state: 'draft', state_key: 'draft' }] };
    expect(render(<HomeView home={h} linkable={linkable} />, 'en')).toContain('<bdi lang="ar">طلب العميل</bdi>');
  });
});

describe('a failing port', () => {
  const broken: DepartmentsPort = { list: () => Promise.reject(new Error('offline')), home: () => Promise.reject(new Error('offline')) };
  it('turns a rejected home call into the network error answer instead of staying on loading', async () => {
    expect(await loadHome(broken, 'sales')).toEqual({ ok: false, code: 'network' });
  });
  it('turns a rejected list into null so the screen can show an error with Retry', async () => {
    expect(await listDepartments(broken)).toBeNull();
    expect((await listDepartments(fakePort())) ?? []).not.toHaveLength(0);
  });
  it('has plain messages for both failures in both languages', () => {
    for (const l of ['ar', 'en'] as const) {
      expect(String(at(departmentMessages[l], 'errors.network')).length).toBeGreaterThan(10);
      expect(String(at(departmentMessages[l], 'listError')).length).toBeGreaterThan(10);
    }
  });
});
