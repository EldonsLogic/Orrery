// @vitest-environment jsdom
// WEB-062: "Try your plan" on the approved plan. The host is a fake; no request leaves the test.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { LiveApproval } from './LiveApproval';
import { fixtureReview } from './fixture';
import { tryOrder, type TryKind } from './tryOrder';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const live = { url: '', token: '', online: true };
const manager = { en: 'General manager', ar: 'المدير العام' };
const owner = { en: 'Owner', ar: 'المالك' };
const waits = { ok: true, kind: 'sales_order', amount: '80,000', currency: 'AED', limit: '75,000', steps: [{ role: manager, hours: 48, then: owner }], rules: [{ en: 'Large sales order approval', ar: 'اعتماد أوامر البيع الكبيرة' }] };
const discount = { ...waits, kind: 'discount', amount: '12', limit: '10', steps: [{ role: owner, hours: null, then: null }], rules: [{ en: 'Discount approval', ar: 'اعتماد الخصم' }] };
const purchase = { ...waits, kind: 'purchase_order', amount: '120,000', limit: '100,000', steps: [manager, owner].map((role) => ({ role, hours: null, then: null })), rules: [{ en: 'Large purchase order approval', ar: 'اعتماد أوامر الشراء الكبيرة' }] };
const approvedView = { ...fixtureReview, canDecide: false, buildState: 'owner_approved', buildStateKey: 'oa.build.owner_approved', state: { value: 'approved', labelKey: 'oa.state.approved' },
  decisions: fixtureReview.decisions.map((d) => ({ ...d, allowed: false })), blockers: [{ key: 'already_decided', labelKey: 'oa.blocker.already_decided' }] };

let root: Root | null = null;
let host: HTMLElement;
const serve = (view: unknown, status: number, body: unknown, beside: object = {}) => {
  const f = vi.fn<typeof fetch>(async (url) => String(url).endsWith('/try')
    ? new Response(JSON.stringify(body), { status }) : new Response(JSON.stringify({ status: 'review', view, ...beside })));
  vi.stubGlobal('fetch', f);
  return f;
};
async function mount(locale: 'ar' | 'en') {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}><LiveApproval services={live} /></NextIntlClientProvider>));
}
async function choose(kind: TryKind) {
  const pick = host.querySelector<HTMLSelectElement>('form select')!;
  await act(async () => {
    pick.value = kind;
    pick.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
async function ask(value: string) {
  const field = host.querySelector<HTMLInputElement>('form input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
}
const plain = () => host.textContent!.replace(/[\u2068\u2069]/g, '');
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

it.each(['en', 'ar'] as const)('an approved plan leads on to the practice company, only when the service offers it (%s)', async (locale) => {
  for (const next of [['practice', 'try', 'plan'], ['try', 'plan']]) {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async (url) => new Response(JSON.stringify(String(url).endsWith('/next') ? { next } : { status: 'review', view: approvedView }))));
    await mount(locale);
    const link = [...host.querySelectorAll('a')].find((a) => a.textContent === messages[locale].demo.chat.next.practice);
    expect(link?.getAttribute('href')?.replaceAll('/', '')).toBe(next[0] === 'practice' ? 'practice' : undefined);
    act(() => root!.unmount());
    document.body.innerHTML = '';
  }
});

describe('Try your plan', () => {
  it('is not offered before the plan is approved', async () => {
    serve(fixtureReview, 200, waits);
    await mount('en');
    expect(plain()).not.toContain(messages.en.ownerApproval.try.title);
  });

  it.each(['en', 'ar'] as const)('shows who approves, when it passes on, and that nothing is built (%s)', async (locale) => {
    const f = serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(plain()).toContain(m.build.owner_approved);
    expect(plain()).toContain(m.try.notBuilt);
    expect(plain()).not.toContain(m.ui.blockers);
    await ask('80,000');
    const sent = f.mock.calls.at(-1)!;
    expect(sent[0]).toBe('/v1/discovery/try');
    expect(sent[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', body: '{"kind":"sales_order","amount":"80,000"}' });
    expect(plain()).toContain('AED\u00a080,000');
    expect(plain()).toContain('AED\u00a075,000');
    expect(plain()).toContain(manager[locale]);
    expect(plain()).toContain(owner[locale]);
    expect(plain()).toContain('48');
  });

  it.each(['en', 'ar'] as const)('comes first on the approved page, under a title that says it is approved (%s)', async (locale) => {
    serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect([...host.querySelectorAll('h1, h2')].slice(0, 3).map((h) => h.textContent)).toEqual([m.ui.approvedTitle, m.try.title, m.ui.glanceApproved]);
    expect(plain()).not.toContain(m.title);
  });

  it('says when an order needs no approval, and clears the answer when the amount changes', async () => {
    serve(approvedView, 200, { ...waits, amount: '10', steps: [] });
    await mount('en');
    await ask('10');
    expect(plain()).toContain('A sales order of AED\u00a010 needs no approval.');
    const field = host.querySelector<HTMLInputElement>('form input')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, '99999');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(plain()).not.toContain('needs no approval');
  });

  it.each([
    [400, { error: { code: 'amount' } }, 'amount'], [409, { error: { code: 'not_approved' } }, 'not_approved'],
    [500, { error: { code: '<b>' } }, 'generic'], [200, { ok: true }, 'generic'], [200, { ...waits, steps: [{}] }, 'generic'],
    [200, { ...waits, kind: 'refund' }, 'generic'], [200, discount, 'generic'], [200, { ...waits, rules: undefined }, 'generic'], [200, { ...waits, rules: ['x'] }, 'generic'],
    [200, { ...waits, rules: [] }, 'generic'],
  ] as const)('a refusal or a broken answer is an error, never "no approval" (%s %#)', async (status, body, code) => {
    serve(approvedView, status, body);
    expect(await tryOrder(live, 'sales_order', '5')).toBe(code);
    await mount('ar');
    await ask('5');
    expect(plain()).toContain(messages.ar.ownerApproval.try.error[code]);
  });

  it.each(['en', 'ar'] as const)('a discount is asked for in percent and answered in percent (%s)', async (locale) => {
    const f = serve(approvedView, 200, discount);
    await mount(locale);
    const m = messages[locale].ownerApproval.try;
    await choose('discount');
    expect(plain()).toContain(m.field.discount);
    expect(plain()).toContain(m.hint.discount);
    await ask('12');
    expect(f.mock.calls.at(-1)![1]).toMatchObject({ body: '{"kind":"discount","percent":"12"}' });
    const said = host.querySelector('[role="status"]')!.textContent!.replace(/[\u2068\u2069]/g, '');
    expect(said).toContain('12%');
    expect(said).toContain('10%');
    expect(said).not.toContain('AED');
    expect([...host.querySelectorAll('ol li')].map((x) => x.textContent!.replace(/[\u2068\u2069]/g, '').trim())).toEqual([owner[locale]]);
  });

  it.each(['en', 'ar'] as const)('a purchase order shows both steps in order (%s)', async (locale) => {
    const f = serve(approvedView, 200, purchase);
    await mount(locale);
    await choose('purchase_order');
    await ask('120,000');
    expect(f.mock.calls.at(-1)![1]).toMatchObject({ body: '{"kind":"purchase_order","amount":"120,000"}' });
    expect([...host.querySelectorAll('ol li')].map((x) => x.textContent!.replace(/[\u2068\u2069]/g, '').trim())).toEqual([manager[locale], owner[locale]]);
    expect(plain()).toContain(locale === 'en' ? 'A purchase order of AED\u00a0120,000 needs these approvals, in this order:' : 'أمر شراء بمبلغ AED\u00a0120,000 يحتاج إلى هذه الموافقات بالترتيب:');
  });

  it('another question clears the number and the answer', async () => {
    serve(approvedView, 200, waits);
    await mount('en');
    await ask('80,000');
    expect(plain()).toContain('AED\u00a075,000');
    await choose('purchase_order');
    expect(plain()).not.toContain('AED\u00a075,000');
    expect(host.querySelector<HTMLInputElement>('form input')!.value).toBe('');
  });

  it.each(['en', 'ar'] as const)('names the line of the plan that decides, as a link to the rules in the plan (%s)', async (locale) => {
    serve(approvedView, 200, waits);
    await mount(locale);
    await ask('80,000');
    const link = host.querySelector('[role="status"] a')!;
    expect(link.textContent!.replace(/[\u2068\u2069]/g, '')).toBe(waits.rules[0]![locale]);
    expect(link.getAttribute('href')).toBe('#oa-kind-approval');
  });

  describe('usual settings the visitor did not talk about', () => {
    const line = (id: string, status: string, en: string) => ({ id, status, value: { en, ar: en } });
    const origins = [line('q_sales_order_threshold', 'said', 'AED 75,000'), line('q_sales_approver', 'assumed', 'General manager'), line('q_po_threshold', 'assumed', 'AED 100,000')];
    const lines = messages.en.planOrigins.line;
    it('says why the general manager is named although nobody mentioned one', async () => {
      serve(approvedView, 200, waits, { origins, canCorrect: true });
      await mount('en');
      await ask('80,000');
      const said = host.querySelector('[role="status"]')!.textContent!;
      expect(said).toContain('so the plan uses a usual setting:'); // one line
      expect(said).toContain(`${lines.q_sales_approver}: General manager`);
      expect(said).not.toContain(lines.q_sales_order_threshold); // they said this one
      expect(said).toContain('To change it, say so in the chat. A changed plan needs a new approval.');
      expect(said).not.toContain(messages.en.ownerApproval.try.held);
    });
    it.each(['en', 'ar'] as const)('says so when the visitor said something the plan does not hold (%s)', async (l) => {
      const m = messages[l].ownerApproval.try;
      const held = { ...line('q_sales_order_threshold', 'held', 'AED 100,000'), quote: 'orders above 200,000.50 need me' };
      serve(approvedView, 200, waits, { origins: [held, line('q_po_threshold', 'held', 'AED 100,000')], canCorrect: true });
      await mount(l);
      await ask('80,000');
      const said = host.querySelector('[role="status"]')!.textContent!;
      expect(said).toContain(m.held);
      expect(said).toContain(messages[l].planOrigins.line.q_sales_order_threshold);
      expect(said).toContain('orders above 200,000.50 need me');
      expect(said).not.toContain(messages[l].planOrigins.line.q_po_threshold); // of another question
    });
    it('leaves the approver out when nobody has to approve, and says nothing when all was said', async () => {
      serve(approvedView, 200, { ...waits, steps: [] }, { origins, canCorrect: true });
      await mount('en');
      await ask('10');
      expect(host.querySelector('[role="status"]')!.textContent).not.toMatch(/usual setting/);
    });
    it('does not send the visitor to a chat that takes no corrections', async () => {
      serve(approvedView, 200, purchase, { origins, canCorrect: false });
      await mount('en');
      await choose('purchase_order');
      await ask('120000');
      const said = host.querySelector('[role="status"]')!.textContent!;
      expect(said).toContain(`${lines.q_po_threshold}: AED 100,000`);
      expect(said).not.toContain(messages.en.ownerApproval.try.change);
    });
  });

  it.each(['sales_order', 'discount', 'purchase_order'] as const)('a plan without such a rule gets its own answer (%s)', async (kind) => {
    serve(approvedView, 200, { ...waits, kind, amount: '99', limit: null, steps: [], rules: [] });
    for (const locale of ['en', 'ar'] as const) {
      await mount(locale);
      await choose(kind);
      await ask('99');
      expect(host.querySelector('[role="status"]')!.textContent).toBe(messages[locale].ownerApproval.try.none[kind]);
      act(() => root?.unmount());
      host.remove();
    }
  });

  it('a wrong percent has its own words, and the focus is not lost', async () => {
    serve(approvedView, 400, { error: { code: 'percent' } });
    await mount('en');
    await choose('discount');
    const send = host.querySelector<HTMLButtonElement>('form button')!;
    send.blur();
    await ask('140');
    expect(plain()).toContain(messages.en.ownerApproval.try.error.percent);
    expect(document.activeElement).toBe(host.querySelector('form input'));
  });
  it('after an answer the focus is back on the button', async () => {
    serve(approvedView, 200, waits);
    await mount('en');
    await ask('80,000');
    expect(document.activeElement).toBe(host.querySelector('form button'));
  });
});
