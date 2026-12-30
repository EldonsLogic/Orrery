// @vitest-environment jsdom
// WEB-062: "Try your plan" on the approved plan. The host is a fake; no request leaves the test.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { NextSteps } from '../demo/NextSteps';
import type { LiveServices } from '../lib/live';
import { fixtureReview } from './fixture';
import { LandOnPart } from './LandOnPart';
import { TryPlan } from './TryPlan';
import { TryPlanPage } from './TryPlanPage';
import { tryOrder, type TryKind } from './tryOrder';
import book from '../../../../services/studio/planned_price.json';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const live = { url: '', token: '', online: true };
const manager = { en: 'General manager', ar: 'المدير العام' };
const owner = { en: 'Owner', ar: 'المالك' };
const waits = { ok: true, kind: 'sales_order', amount: '80,000', currency: 'AED', limit: '75,000', steps: [{ role: manager, hours: 48, then: owner }], rules: [{ en: 'Large sales order approval', ar: 'اعتماد أوامر البيع الكبيرة' }], origins: [], canCorrect: false };
const discount = { ...waits, kind: 'discount', amount: '12', limit: '10', steps: [{ role: owner, hours: null, then: null }], rules: [{ en: 'Discount approval', ar: 'اعتماد الخصم' }] };
const purchase = { ...waits, kind: 'purchase_order', amount: '120,000', limit: '100,000', steps: [manager, owner].map((role) => ({ role, hours: null, then: null })), rules: [{ en: 'Large purchase order approval', ar: 'اعتماد أوامر الشراء الكبيرة' }] };
const approvedView = { ...fixtureReview, canDecide: false, buildState: 'owner_approved', buildStateKey: 'oa.build.owner_approved', state: { value: 'approved', labelKey: 'oa.state.approved' },
  decisions: fixtureReview.decisions.map((d) => ({ ...d, allowed: false })), blockers: [{ key: 'already_decided', labelKey: 'oa.blocker.already_decided' }] };

let root: Root | null = null;
let host: HTMLElement;
const serve = (view: unknown, status: number, body: unknown, beside: object = {}) => {
  const f = vi.fn<typeof fetch>(async (url) => String(url).endsWith('/try')
    ? new Response(JSON.stringify({ ...(body as object), ...beside }), { status }) : new Response(JSON.stringify({ status: 'review', view })));
  vi.stubGlobal('fetch', f);
  return f;
};
async function mount(locale: 'ar' | 'en', what: ReactNode = <TryPlanPage services={live} />) {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}>{what}</NextIntlClientProvider>));
}
async function choose(kind: TryKind) {
  const pick = host.querySelector<HTMLSelectElement>('form select')!;
  await act(async () => {
    pick.value = kind;
    pick.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
async function type(value: string) {
  const field = host.querySelector<HTMLInputElement>('form input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
async function ask(value: string) {
  await type(value);
  await act(async () => host.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
}
const plain = () => host.textContent!.replace(/[\u2068\u2069]/g, '');
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

describe('Try your plan', () => {
  it.each(['en', 'ar'] as const)('sends the owner to the decision while the plan is not approved (%s)', async (locale) => {
    for (const value of ['awaiting', 'rejected', 'changes_requested']) {
      const f = serve({ ...fixtureReview, state: { value, labelKey: `oa.state.${value}` } }, 200, waits);
      await mount(locale);
      expect(host.querySelector('form')).toBeNull();
      expect(plain()).toContain(messages[locale].ownerApproval.try.first);
      expect(host.querySelector<HTMLElement>('[data-page-state]')?.dataset.pageState).toBe('error'); // QA-014
      expect(plain().split(messages[locale].ownerApproval.try.example)).toHaveLength(2);
      expect(host.querySelector('a')!.getAttribute('href')).toMatch(/^\/approval\/?$/);
      expect(host.querySelectorAll('h1')).toHaveLength(1);
      expect(f).toHaveBeenCalledTimes(1);
      act(() => root!.unmount());
      document.body.innerHTML = '';
    }
  });

  it.each([
    [{ status: 'incomplete' }, 200, live, messages.en.blueprint.live.incomplete, '/chat'],
    [{ error: { code: 'internal_error' } }, 500, live, messages.en.demo.error, null],
    [{ error: { code: 'internal_error' } }, 500, { url: 'http://127.0.0.1:8766', token: 't' }, messages.en.blueprint.live.error, null],
    [{ error: { code: 'session_expired' } }, 401, { url: 'http://127.0.0.1:8766', token: 't' }, messages.en.ownerApproval.live.expired, null],
  ] as ReadonlyArray<[unknown, number, LiveServices, string, string | null]>)('has its heading and a true sentence when there is no plan to try (%#)', async (body, status, services, said, to) => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status })));
    await mount('en', <TryPlanPage services={services} />);
    expect(host.querySelector('h1')!.textContent).toBe(messages.en.ownerApproval.try.title);
    expect(plain()).toContain(said);
    expect(plain().split(messages.en.ownerApproval.try.example)).toHaveLength(2);
    expect(host.querySelector('a')?.getAttribute('href')?.replace(/\/$/, '') ?? null).toBe(to);
    expect(host.querySelector('form')).toBeNull();
    expect(host.querySelector<HTMLElement>('[data-page-state]')?.dataset.pageState).toBe('error'); // QA-014
  });

  it('says that it is an example while the plan is on its way, and an answer that comes after the page is left changes nothing', async () => {
    let answer: (r: Response) => void = () => undefined;
    const f = vi.fn<typeof fetch>(() => new Promise((ok) => { answer = ok; }));
    vi.stubGlobal('fetch', f);
    await mount('en');
    expect(plain()).toContain(messages.en.blueprint.live.loading);
    expect(plain().split(messages.en.ownerApproval.try.example)).toHaveLength(2);
    const late = answer;
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en}><TryPlanPage services={{ ...live, token: 'other' }} /></NextIntlClientProvider>));
    expect(f).toHaveBeenCalledTimes(2);
    expect(f.mock.calls[0]![1]!.signal!.aborted).toBe(true);
    await act(async () => late(new Response(JSON.stringify({ status: 'review', view: approvedView })))); // of the first reading
    expect(host.querySelector('form')).toBeNull();
    await act(async () => answer(new Response(JSON.stringify({ status: 'review', view: approvedView }))));
    expect(host.querySelector('form')).not.toBeNull();
  });

  it('reads the plan again when asked to after an error', async () => {
    const answers = [new Response('{}', { status: 500 }), new Response(JSON.stringify({ status: 'review', view: approvedView }))];
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => answers.shift()!));
    await mount('en');
    await act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent === messages.en.demo.retry)!.click());
    expect(host.querySelector('form')).not.toBeNull();
  });

  it.each(['en', 'ar'] as const)('is one page with one heading that says once that what is typed is an example (%s)', async (locale) => {
    serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval.try;
    expect([...host.querySelectorAll('h1, h2')].map((h) => `${h.tagName} ${h.textContent}`)).toEqual([`H1 ${m.title}`]);
    expect(plain().split(m.notBuilt)).toHaveLength(2);
    expect(plain()).not.toContain(m.example);
    act(() => root!.unmount());
    await mount(locale, <TryPlan services={live} />); // as a part of the approval page
    expect([...host.querySelectorAll('h1, h2')].map((h) => h.tagName)).toEqual(['H2']);
  });

  it('is where the chat leads to once the plan is approved', async () => {
    await mount('en', <NextSteps steps={['try']} onSend={() => undefined} />);
    expect(host.querySelector('a')!.getAttribute('href')).toMatch(/^\/approval\/try\/?$/);
  });

  it.each(['en', 'ar'] as const)('shows who approves, when it passes on, and that nothing is built (%s)', async (locale) => {
    const f = serve(approvedView, 200, waits);
    await mount(locale);
    const m = messages[locale].ownerApproval;
    expect(plain()).toContain(m.try.notBuilt);
    await ask('80,000');
    const sent = f.mock.calls.at(-1)!;
    expect(sent[0]).toBe('/v1/discovery/try');
    expect(sent[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store', body: '{"kind":"sales_order","amount":"80,000"}' });
    expect(plain()).toContain('AED\u00a080,000');
    expect(plain()).toContain('AED\u00a075,000');
    expect(plain()).toContain(manager[locale]);
    expect(plain()).toContain(owner[locale]);
    expect(plain()).toContain('48');
  });

  it('asks once when Enter is pressed twice', async () => {
    const f = serve(approvedView, 200, waits);
    await mount('en');
    const before = f.mock.calls.length;
    const form = host.querySelector('form')!;
    const enter = () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    f.mockImplementation(() => new Promise(() => undefined)); // the answer is still on its way
    await act(async () => void enter());
    await act(async () => void enter());
    expect(f.mock.calls.length - before).toBe(1);
  });

  it('while the host answers neither the question nor the number can change, so the answer is about what stands there', async () => {
    let answer: (r: Response) => void = () => undefined;
    serve(approvedView, 200, waits);
    await mount('en');
    const [question, field] = [host.querySelector<HTMLSelectElement>('form select')!, host.querySelector<HTMLInputElement>('form input')!];
    expect([question.disabled, field.readOnly, field.maxLength]).toEqual([false, false, 24]);
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(() => new Promise((ok) => { answer = ok; })));
    await ask('80,000');
    expect([question.disabled, field.readOnly]).toEqual([true, true]);
    await act(async () => answer(new Response(JSON.stringify(waits))));
    expect([question.disabled, field.readOnly, field.value]).toEqual([false, false, '80,000']);
    expect(plain()).toContain('AED\u00a080,000');
  });

  it('says when an order needs no approval, and clears the answer when the amount changes', async () => {
    serve(approvedView, 200, { ...waits, amount: '10', steps: [] });
    await mount('en');
    await ask('10');
    expect(plain()).toContain('A sales order of AED\u00a010 needs no approval.');
    await type('99999');
    expect(plain()).not.toContain('needs no approval');
  });

  it.each([
    [400, { error: { code: 'amount' } }, 'amount'], [409, { error: { code: 'not_approved' } }, 'not_approved'],
    [500, { error: { code: '<b>' } }, 'generic'], [200, { ok: true }, 'generic'], [200, { ...waits, steps: [{}] }, 'generic'],
    [200, { ...waits, kind: 'refund' }, 'generic'], [200, discount, 'generic'], [200, { ...waits, rules: undefined }, 'generic'], [200, { ...waits, rules: ['x'] }, 'generic'],
    [200, { ...waits, steps: [null] }, 'generic'], [200, { ...waits, steps: ['x'] }, 'generic'], [200, { ...waits, steps: undefined }, 'generic'],
    [200, { ...waits, steps: [{ role: manager, hours: 48, then: null }] }, 'generic'], [200, { ...waits, steps: [{ role: manager, hours: null, then: owner }] }, 'generic'],
    [200, { ...waits, currency: 5 }, 'generic'], [200, { ...waits, currency: undefined }, 'generic'], [200, { ...waits, limit: 75000 }, 'generic'], [200, { ...waits, amount: 5 }, 'generic'],
    [200, { ...waits, origins: undefined }, 'generic'], [200, { ...waits, origins: [{ id: 'q_po_threshold' }] }, 'generic'],
    [200, { ...waits, rules: [] }, 'generic'], [200, { ...waits, steps: [{ ...waits.steps[0], role: { ...manager, id: 7 } }] }, 'generic'],
  ] as const)('a refusal or a broken answer is an error, never "no approval" (%s %#)', async (status, body, code) => {
    serve(approvedView, status, body);
    expect(await tryOrder(live, 'sales_order', '5')).toBe(code);
    await mount('ar');
    await ask('5');
    expect(plain()).toContain(messages.ar.ownerApproval.try.error[code]);
    // only a number that has to change is marked as wrong; anything else is an alert, and the focus stays on the button
    expect(host.querySelector('form input')!.getAttribute('aria-invalid')).toBe(code === 'amount' ? 'true' : null);
    expect([...host.querySelectorAll('[role="alert"]')].find((x) => !x.closest('form'))?.textContent ?? null).toBe(code === 'amount' ? null : messages.ar.ownerApproval.try.error[code]);
    expect(document.activeElement).toBe(host.querySelector(code === 'amount' ? 'form input' : 'form button'));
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

  const alone = { en: 'The amount of the order is not counted', ar: 'لا يُحسب مبلغ الأمر، ' };
  it.each(['en', 'ar'] as const)('every answer on a discount says that the amount of the order is not counted (%s)', async (locale) => {
    for (const answer of [discount, { ...discount, amount: '5', steps: [] }, { ...discount, amount: '5', limit: null, steps: [], rules: [] }]) {
      serve(approvedView, 200, answer);
      await mount(locale);
      await choose('discount');
      expect(plain()).not.toContain(alone[locale]);
      await ask(answer.amount);
      expect(host.querySelector('[role="status"]')!.textContent).toContain(alone[locale]);
      act(() => root?.unmount());
      host.remove();
    }
    for (const answer of [waits, purchase, { ...waits, amount: '10', steps: [] }]) {
      serve(approvedView, 200, answer);
      await mount(locale);
      await choose(answer.kind as TryKind);
      await ask(answer.amount);
      expect(plain()).toContain(answer.amount);
      expect(plain()).not.toContain(alone[locale]);
      act(() => root?.unmount());
      host.remove();
    }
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
    expect(link.getAttribute('href')).toMatch(/^\/approval\/?#oa-kind-approval$/);
    act(() => root!.unmount());
    await mount(locale, <TryPlan services={live} />);
    await ask('80,000');
    expect(host.querySelector('[role="status"] a')!.getAttribute('href')).toBe('#oa-kind-approval'); // the plan is on the same page
  });

  describe('the link to the rules', () => {
    const rules = () => {
      const part = document.createElement('h3');
      part.id = 'oa-kind-approval';
      part.tabIndex = -1;
      part.scrollIntoView = vi.fn<typeof part.scrollIntoView>();
      return part;
    };
    afterEach(() => {
      window.history.replaceState(null, '', '/');
      vi.unstubAllEnvs();
      Reflect.deleteProperty(Element.prototype, 'scrollIntoView'); // jsdom has none of its own
    });
    it('lands on them when the plan arrives after the page, and only once', async () => {
      window.history.replaceState(null, '', '/approval/#oa-kind-approval');
      await mount('en', <LandOnPart />);
      const part = rules();
      await act(async () => void document.body.append(part));
      expect(part.scrollIntoView).toHaveBeenCalledTimes(1);
      expect(document.activeElement).toBe(part);
      await act(async () => void document.body.append(document.createElement('p')));
      expect(part.scrollIntoView).toHaveBeenCalledTimes(1);
    });
    it.each(['wheel', 'touchstart', 'pointerdown', 'keydown', 'left the page', 'no part named'])('moves nothing otherwise (%s)', async (what) => {
      window.history.replaceState(null, '', what === 'no part named' ? '/approval/' : '/approval/#oa-kind-approval');
      await mount('en', <LandOnPart />);
      if (what === 'left the page') act(() => root!.unmount());
      else window.dispatchEvent(new Event(what));
      const part = rules();
      await act(async () => void document.body.append(part));
      expect(part.scrollIntoView).not.toHaveBeenCalled();
    });
    it('a broken address does not break the page', async () => {
      window.history.replaceState(null, '', '/approval/#%');
      await mount('en', <><LandOnPart /><p>here</p></>);
      expect(host.textContent).toBe('here');
    });
    it('is on the approval page of a running host', async () => {
      const { default: ApprovalPage } = await import('../app/(app)/approval/page');
      vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://127.0.0.1:8766');
      vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', 't'.repeat(24));
      window.history.replaceState(null, '', '/approval/#oa-cost');
      const scrolled = vi.fn<() => void>();
      Element.prototype.scrollIntoView = scrolled;
      serve(approvedView, 200, waits);
      await mount('en', <ApprovalPage />);
      await vi.waitFor(() => expect(document.activeElement!.id).toBe('oa-cost'));
      expect(scrolled).toHaveBeenCalled();
    });
  });

  it.each(['en', 'ar'] as const)('two roles with one name are told apart by their id (%s)', async (locale) => {
    serve(approvedView, 200, { ...waits, steps: [{ role: { ...manager, id: 'general_manager' }, hours: 48, then: { ...manager, id: 'owner' } }] });
    await mount(locale);
    await ask('80,000');
    const id = messages[locale].ownerApproval.ui.itemId;
    const said = host.querySelector('ol li')!.textContent!.replace(/[\u2068\u2069]/g, '');
    expect(said).toContain(`${manager[locale]} (${id}: general_manager)`);
    expect(said).toContain(`${manager[locale]} (${id}: owner)`);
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
      expect(said.replace(/[\u2068\u2069]/g, '')).toContain(m.heldUses.replace('{value}', 'AED 100,000')); // both: what was said and what the plan uses
      expect(said).not.toContain(messages[l].planOrigins.line.q_po_threshold); // of another question
    });
    it('takes these lines from the answer, so that they are of the plan that answered', async () => {
      const f = serve(approvedView, 200, waits, { origins, canCorrect: true });
      await mount('en');
      await ask('80,000');
      expect(plain()).toContain(`${lines.q_sales_approver}: General manager`);
      f.mockImplementation(async () => new Response(JSON.stringify({ ...waits, origins: origins.map((r) => ({ ...r, status: 'said' })) }))); // changed and approved in another tab
      await ask('80,001');
      expect(plain()).toContain('AED\u00a080,000');
      expect(plain()).not.toContain('usual setting');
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
      expect(said).not.toContain('say so in the chat');
    });
  });

  it.each(['sales_order', 'discount', 'purchase_order'] as const)('a plan without such a rule gets its own answer (%s)', async (kind) => {
    serve(approvedView, 200, { ...waits, kind, amount: '99', limit: null, steps: [], rules: [] });
    for (const locale of ['en', 'ar'] as const) {
      await mount(locale);
      await choose(kind);
      await ask('99');
      const words = messages[locale].ownerApproval.try;
      expect(host.querySelector('[role="status"]')!.textContent).toBe(words.none[kind] + (kind === 'discount' ? words.discountOnly : ''));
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
  it('after an answer the focus is back on the button, and it is left where the visitor has put it', async () => {
    serve(approvedView, 200, waits);
    await mount('en');
    await ask('80,000');
    expect(document.activeElement).toBe(host.querySelector('form button'));
    const field = host.querySelector<HTMLInputElement>('form input')!;
    field.focus();
    await ask('80,000');
    expect(document.activeElement).toBe(field);
  });
});

describe('the planned price', () => {
  it.each(['en', 'ar'] as const)('the words of the approval page name the amount that the host seals with an approval (%s)', (locale) => {
    const amount = new Intl.NumberFormat('en').format(book.currencies.AED.base_platform_monthly / 100);
    expect(messages[locale].ownerApproval.cost.planned.match(/AED|\d[\d,.]*/g)).toEqual(['AED', amount]);
  });
});
