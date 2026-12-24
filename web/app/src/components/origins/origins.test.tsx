// @vitest-environment jsdom
// WEB-062: beside each line of the plan, the owner's words or "assumed, please confirm".
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../../i18n';
import { parseOrigins, type Origins } from '../../blueprint/origins';
import { fixtureReview } from '../../approval/fixture';
import { LiveApproval } from '../../approval/LiveApproval';
import { fixtureBlueprint } from '../../blueprint/fixture';
import { LiveBlueprint } from '../blueprint/LiveBlueprint';
import { PlanOrigins } from './PlanOrigins';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const T = messages.en.planOrigins;
const both = (v: string) => ({ en: v, ar: v });
const origins: Origins = {
  canCorrect: true,
  rows: [
    { id: 'q_sales_order_threshold', status: 'said', value: both('75,000'), quote: 'Orders above 75,000 <img src=x> need my approval' },
    { id: 'q_po_threshold', status: 'assumed', value: both('100,000') },
    { id: 'q_currency', status: 'assumed', value: null },
    { id: 'q_roles', status: 'held', value: both('Owner / Accountant'), quote: 'we also have a driver' },
    { id: 'q_cr_number', status: 'missing', value: null },
    { id: 'q_country', status: 'said', value: { en: 'Egypt', ar: 'مصر' } },
    { id: 'q_vat_filing', status: 'held', value: null, quote: 'we file every quarter', needs: 'vat' },
  ],
};
let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  vi.unstubAllGlobals();
});
async function mount(ui: React.ReactNode, locale: 'ar' | 'en' = 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}>{ui}</NextIntlClientProvider>));
  return host;
}
const line = (el: HTMLElement, name: string) => [...el.querySelectorAll('li')].find((li) => li.textContent!.includes(name))!.textContent!;

describe('where each line came from', () => {
  it('shows the words beside the line they gave, as plain text', async () => {
    const el = await mount(<PlanOrigins origins={origins} />);
    const text = line(el, T.line.q_sales_order_threshold);
    expect(text).toContain('75,000');
    expect(text).toContain('You said: “Orders above 75,000 <img src=x> need my approval”');
    expect(el.querySelector('img')).toBeNull();
    expect(line(el, T.line.q_country)).toContain(T.noWords);
  });
  it.each([
    ['en', '“registered for VAT”'],
    ['ar', '«registered for VAT»'],
  ] as const)('shows the whole sentence with the quoted words marked in it (%s)', async (locale, marked) => {
    const around: [string, string] = ['We are not ', ' yet, only the <b>sister</b> company'];
    const rows = [{ id: 'q_vat_registered', status: 'said' as const, value: both('Yes'), quote: 'registered for VAT', around }];
    expect(parseOrigins({ origins: rows })?.rows).toEqual(rows);
    const el = await mount(<PlanOrigins origins={{ rows, canCorrect: true }} />, locale);
    expect(line(el, messages[locale].planOrigins.line.q_vat_registered)).toContain(`We are not ${marked} yet, only the <b>sister</b> company`);
    expect([...el.querySelectorAll('bdi b')].map((b) => b.textContent)).toEqual([marked]);
  });
  it('says that the list covers the interview and the rest is the usual setup', async () => {
    expect((await mount(<PlanOrigins origins={origins} />)).textContent).toContain(
      'Beside each answer from our interview are your own words from the chat. What you did not talk about is marked as assumed. The rest of the plan is our usual setup for a trading company.',
    );
    act(() => root?.unmount());
    host?.remove();
    expect((await mount(<PlanOrigins origins={origins} />, 'ar')).textContent).toContain(
      'بجانب كل إجابة من المقابلة كلماتك أنت من المحادثة. وما لم تتحدث عنه مكتوب بجانبه أنه مفترض. أما بقية الخطة فهي إعدادنا المعتاد لشركة تجارية.',
    );
  });
  it('marks what nobody said, what a person must add and what is still missing', async () => {
    const el = await mount(<PlanOrigins origins={origins} />);
    expect(line(el, T.line.q_po_threshold)).toContain(T.assumed);
    expect(line(el, T.line.q_currency)).toContain(T.countryUsual);
    expect(line(el, T.line.q_roles)).toContain('In the plan now: Owner / Accountant');
    expect(line(el, T.line.q_roles)).toContain(T.held);
    expect(line(el, T.line.q_cr_number)).toContain(T.missing);
    expect([...el.querySelectorAll('h3')].map((h) => h.textContent)).toEqual([`${T.group.said} 2`, `${T.group.held} 2`, `${T.group.assumed} 2`, `${T.group.missing} 1`]);
  });
  it.each(['en', 'ar'] as const)('says that a VAT answer is only for a registered company (%s)', async (locale) => {
    const words = messages[locale].planOrigins;
    const text = line(await mount(<PlanOrigins origins={origins} />, locale), words.line.q_vat_filing);
    expect(text).toContain('we file every quarter');
    expect(text).toContain(words.needsVat);
    expect(text).not.toContain(words.held);
  });
  it('speaks Arabic and keeps the quote in its own direction', async () => {
    const el = await mount(<PlanOrigins origins={origins} />, 'ar');
    expect(line(el, messages.ar.planOrigins.line.q_country)).toContain('مصر');
    expect([...el.querySelectorAll('bdi')].some((b) => b.textContent!.includes('Orders above'))).toBe(true);
  });
  it('offers the chat only when the chat can take a correction', async () => {
    const el = await mount(<PlanOrigins origins={{ ...origins, canCorrect: false }} />);
    expect(el.textContent).not.toContain(T.correct);
  });
  it.each([undefined, null, {}, [{ id: 'q_country', status: 'sure', value: null }], [{ id: 1, status: 'said', value: null }], [{ id: 'q', status: 'said', value: 'x' }], [{ id: 'q', status: 'held', value: null, needs: 'x' }], [{ id: 'q', status: 'said', value: null, quote: 'x', around: ['a'] }], [{ id: 'q', status: 'said', value: null, quote: 'x', around: ['a', 1] }]])(
    'refuses a malformed list whole (%j) and says so', async (rows) => {
      expect(parseOrigins({ origins: rows })).toBeNull();
      const el = await mount(<PlanOrigins origins={null} />);
      expect(el.textContent).toContain(T.unavailable);
    });
});

describe('on the plan screens', () => {
  const services = { url: 'http://127.0.0.1:8766', token: 't'.repeat(32) };
  const serve = (body: object) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...body, origins: origins.rows, canCorrect: true }))));
  it('is on the approval screen, with a reminder to check the assumed lines', async () => {
    serve({ status: 'review', view: fixtureReview });
    const el = await mount(<LiveApproval services={services} />);
    expect(line(el, T.line.q_po_threshold)).toContain(T.assumed);
    expect(el.textContent).toContain(T.approving);
  });
  it('is on the Blueprint screen for the owner and never for a department', async () => {
    serve({ status: 'draft', blueprint: fixtureBlueprint });
    const el = await mount(<LiveBlueprint services={services} roles={['owner']} locale="en" />);
    expect(line(el, T.line.q_po_threshold)).toContain(T.assumed);
    act(() => root?.unmount());
    host?.remove();
    const other = await mount(<LiveBlueprint services={services} roles={['sales_rep']} locale="en" />);
    expect(other.textContent).not.toContain(T.title);
  });
});
