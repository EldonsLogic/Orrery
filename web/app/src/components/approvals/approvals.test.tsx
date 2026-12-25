// @vitest-environment jsdom
// WEB-062: the judge's decisions in their practice company, on its own page and on the approvals page. The service is a fake
// that answers with real output of services/studio/practice; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import ApprovalsPage from '../../app/(app)/approvals/page';
import { BUSY_GAPS } from '../../demo/patient';
import { messages, type Locale } from '../../i18n';
import built from '../practice/fixture.json';
import released from '../practice/fixture-released.json';
import { PracticeScreen } from '../practice/PracticeScreen';
import { GroupNotice } from '../shell/GroupNotice';
import { ApprovalsScreen } from './ApprovalsScreen';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/approvals/',
  notFound: () => {
    throw new Error('not found');
  },
}));

const PRACTICE = '/v1/demo/practice';
const RELEASE = '/v1/demo/practice/release';
const PAID: Record<string, string> = { 'PAY-0001': 'INV-0003', 'PAY-0002': 'INV-0004' }; // the invoice of each payment, as in the sample month
const waits = built.held.map((h) => ({ ...h, against: PAID[h.id] ?? null }));
const first = { ...built, held: waits, vatRegistered: false, approved: [] as string[] };
const kept = built.held.filter((h) => h.approvers.length === 0).map((h) => h.id);
const ids = built.held.map((h) => h.id);
const m = messages.en.practice;
let root: Root | null = null;
let host: HTMLElement;
let company: unknown; // what the service holds
let onRelease: (asked: string[]) => Response | Promise<Response>;
let sent: Array<{ path: string; init: RequestInit }>;
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refusal = (code: string, status: number, en: string) => reply({ error: { code, message: { en, ar: 'لا' } } }, status);
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));

async function mount(node: ReactNode = <ApprovalsScreen />, locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{node}</NextIntlClientProvider>));
  await settle();
}
const button = (name: string) => [...host.querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') ?? b.textContent) === name)!;
const press = async (name: string) => {
  await act(async () => button(name).click());
  await settle();
};
const releases = () => sent.filter((s) => s.path === RELEASE);
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);

beforeEach(() => {
  company = first;
  sent = [];
  onRelease = (asked) => {
    const approved = [...(company as typeof first).approved, ...asked];
    const held = waits.filter((h) => !approved.includes(h.id));
    company = { ...first, approved, held, month: held.length > 3 ? first.month : released.month };
    return reply({ approved: approved.length, waiting: held.length });
  };
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('fetch', vi.fn(async (path: string, init: RequestInit) => {
    sent.push({ path, init });
    return path === RELEASE ? onRelease((JSON.parse(String(init.body)) as { ids: string[] }).ids) : reply(company);
  }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe.each([['the approvals page', () => <ApprovalsScreen />], ['the practice page', () => <PracticeScreen />]] as const)('%s', (_name, page) => {
  it('approves one item: only its number is sent, the company is read again, and the answer is said next to the focus', async () => {
    await mount(page());
    await press('Approve Supplier invoice BILL-0001');
    expect(sent.map((s) => s.path)).toEqual([PRACTICE, RELEASE, PRACTICE]);
    const { init } = releases()[0]!;
    expect(init).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', headers: { 'content-type': 'application/json' } });
    expect(JSON.parse(String(init.body))).toEqual({ ids: ['BILL-0001'], planDigest: first.planDigest });
    expect(button('Approve Supplier invoice BILL-0001')).toBeUndefined();
    const status = host.querySelector('[role="status"]')!;
    expect(status.textContent).toBe('Supplier invoice BILL\u20110001 is approved.14 items still wait.');
    expect(document.activeElement!.textContent).toBe(m.waiting.title);
    expect(document.activeElement!.closest('section')!.contains(status)).toBe(true);
    expect(host.textContent).toContain('You have approved 1 item so far.');
    expect(await axeClean()).toEqual([]);
  });
  it('approves all of them with one button, and then leads to what changed', async () => {
    await mount(page());
    await press(m.waiting.approveAll);
    expect(JSON.parse(String(releases()[0]!.init.body))).toEqual({ ids, planDigest: first.planDigest });
    expect(host.textContent).toContain('15 items are approved.');
    expect(host.textContent).toContain('Nothing waits for a person now.');
    expect(host.textContent).not.toContain(m.waiting.empty); // said once
    expect(button(m.waiting.approveAll)).toBeUndefined();
    const section = document.activeElement!.closest('section')!;
    expect([...section.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/'))).toEqual(['/home/', '/reports/', '/departments/sales/', '/records/']);
    expect(await axeClean()).toEqual([]);
  });
});

describe('documents that belong together', () => {
  it('holds a payment until its invoice is approved, and says why', async () => {
    await mount();
    const pay = () => button('Approve Payment received PAY-0001');
    const why = () => document.getElementById(pay().getAttribute('aria-describedby') ?? '')?.textContent;
    expect([pay().disabled, why()]).toEqual([true, 'Approve Sales invoice INV\u20110003 first: this payment is for it.']);
    expect(await axeClean()).toEqual([]);
    await press('Approve Sales invoice INV-0003');
    expect([pay().disabled, why()]).toEqual([false, undefined]);
    expect(button('Approve Payment received PAY-0002').disabled).toBe(true);
    await press(m.waiting.approveAll); // all of them together is one decision
    expect(host.textContent).toContain('Nothing waits for a person now.');
  });
  it.each(['en', 'ar'] as const)('names an order and its invoice beside each other while both wait (%s)', async (locale) => {
    company = { ...first, held: waits.map((h) => (h.id === 'INV-0001' ? { ...h, against: 'SO-0012' } : h)) };
    await mount(<ApprovalsScreen />, locale);
    const [order, invoice] = locale === 'en' ? ['Sales order SO-0012', 'Sales invoice INV-0001'] : ['أمر بيع SO-0012', 'فاتورة مبيعات INV-0001'];
    const w = messages[locale].practice.waiting;
    expect(host.querySelector('#beside-SO-0012')!.textContent).toBe(w.invoiceToo.replace('{item}', invoice!.replace('-', '\u2011')));
    expect(host.querySelector('#beside-INV-0001')!.textContent).toBe(w.orderToo.replace('{item}', order!.replace('-', '\u2011')));
    expect(button(w.approveItem.replace('{item}', invoice!)).disabled).toBe(false);
  });
});

describe('the way on to the reminders', () => {
  it('is a link in our own link colour, so it can be read in the dark theme too', async () => {
    await mount(<ApprovalsScreen />);
    const link = host.querySelector<HTMLAnchorElement>('a[href^="/reminders"]')!;
    expect(link.textContent).toBe(messages.en.practiceReminders.title);
    expect(link.className).toContain('inlineLink');
  });
});

describe('the decision', () => {
  it.each(['en', 'ar'] as const)('says beside the button whom the judge stands in for, and that nothing leaves the practice company (%s)', async (locale) => {
    await mount(<ApprovalsScreen />, locale);
    const w = messages[locale].practice.waiting;
    const beside = [...host.querySelectorAll('button')].find((b) => b.textContent === w.approveAll)!.parentElement!.textContent!;
    expect(beside).toContain(w.only);
    for (const who of locale === 'en' ? ['General manager', 'Owner'] : ['المدير العام', 'المالك']) expect(beside).toContain(who);
    expect(host.querySelector('h1')!.textContent).toBe(messages[locale].approvals.title);
    expect(await axeClean()).toEqual([]);
    company = { ...first, held: first.held.filter((h) => kept.includes(h.id)) }; // no approval rule of the plan is in it
    await mount(<ApprovalsScreen />, locale);
    expect(host.textContent).toContain(w.decideAny);
  });
  it('takes two presses in one moment as one decision, and no other while it is on its way', async () => {
    let done!: () => void;
    const usual = onRelease;
    onRelease = (asked) => new Promise((r) => (done = () => r(usual(asked) as Response)));
    await mount();
    const one = button('Approve Supplier invoice BILL-0001');
    await act(async () => {
      one.click();
      one.click();
      button(m.waiting.approveAll).click();
    });
    expect(releases()).toHaveLength(1);
    expect([...host.querySelectorAll('button')].every((b) => b.disabled)).toBe(true);
    expect(host.querySelectorAll('tbody tr')).toHaveLength(12); // the list stays in view meanwhile
    await act(async () => done());
    await settle();
    expect(host.querySelectorAll('tbody tr')).toHaveLength(11);
  });
  it('shows the words of a refusal and the list as the service holds it now', async () => {
    onRelease = () => {
      company = { ...first, held: first.held.slice(1), approved: ['BILL-0001'] };
      return refusal('not_waiting', 409, 'This list has changed.');
    };
    await mount();
    await press('Approve Supplier invoice BILL-0001');
    expect(host.querySelector('[role="status"]')!.textContent).toBe(`${m.waiting.said.not}This list has changed.`);
    expect(host.textContent).not.toContain('is approved.'); // a refusal is looked at first, also when the list holds the item
    expect(host.querySelectorAll('tbody tr')).toHaveLength(11);
  });
  it('says why a payment was refused, and names its invoice in the list as the service holds it now', async () => {
    const why = "A payment can't be approved before its invoice. Choose the invoice too and try again. Nothing was entered in the books.";
    company = { ...first, held: waits.filter((h) => h.id !== 'INV-0003'), approved: ['INV-0003'] }; // read before another tab started again
    onRelease = () => {
      company = first;
      return refusal('PRACTICE-PAYMENT', 409, why);
    };
    await mount();
    await press('Approve Payment received PAY-0001');
    expect(host.querySelector('[role="status"]')!.textContent).toContain(why);
    expect(host.querySelector('#beside-PAY-0001')!.textContent).toContain('INV\u20110003');
    expect(button('Approve Payment received PAY-0001').disabled).toBe(true);
  });
  it.each(['en', 'ar'] as const)('says it is approved when the service did it and its answer was lost (%s)', async (locale) => {
    const usual = onRelease;
    onRelease = async (asked) => {
      await usual(asked);
      throw new TypeError('the connection dropped');
    };
    await mount(<ApprovalsScreen />, locale);
    const w = messages[locale].practice.waiting;
    await press(w.approveAll);
    const status = host.querySelector('[role="status"]')!.textContent!;
    expect(status).toContain(w.said.many.replace(/^.*other \{(# items are approved\.)\}\}$/, '$1').replace('#', '15').replace('{count}', '15'));
    for (const no of [w.said.not, w.said.unconfirmed, w.said.unknown]) expect(status).not.toContain(no);
    expect(button(w.said.refresh)).toBeUndefined();
  });
  it.each([
    ['no answer comes', () => { throw new TypeError('offline'); }],
    ['the answer makes no sense', () => reply({ ok: true })],
    ['the service says yes and its list does not', () => reply({ approved: 15, waiting: 0 })],
    ['the list is of another plan', () => { company = { ...first, planDigest: 'another', approved: ids }; return reply({ approved: 15, waiting: 0 }); }],
    ['the list holds only some of them', () => { company = { ...first, approved: ids.slice(1) }; return reply({ approved: 14, waiting: 1 }); }],
  ] as const)('claims nothing when %s and the list does not show the approval', async (_name, lost) => {
    onRelease = lost;
    await mount();
    await press(m.waiting.approveAll);
    const status = host.querySelector('[role="status"]')!;
    expect(status.textContent).toBe(`${m.waiting.said.unconfirmed}${m.waiting.said.failed}${m.waiting.said.refresh}`);
    expect(status.textContent).not.toContain(m.waiting.said.not);
    expect(host.textContent).not.toContain('are approved.');
    expect(host.querySelectorAll('tbody tr')).toHaveLength(12);
    expect(await axeClean()).toEqual([]);
    const before = sent.length;
    await press(m.waiting.said.refresh);
    expect(sent.slice(before).map((s) => s.path)).toEqual([PRACTICE]);
    expect(host.querySelector('[role="status"]')!.textContent).toBe('');
  });
  it.each(['en', 'ar'] as const)('says that it does not know yet when the list cannot be read either (%s)', async (locale) => {
    await mount(<ApprovalsScreen />, locale);
    const w = messages[locale].practice.waiting;
    const usual = onRelease;
    let asked: string[] = [];
    onRelease = (ids) => {
      asked = ids;
      vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); }));
      throw new TypeError('offline');
    };
    await press(w.approveAll);
    const status = host.querySelector('[role="status"]')!;
    expect(status.textContent).toBe(`${w.said.unknown}${w.said.unknownText}${w.said.refresh}`);
    expect(host.querySelectorAll('tbody tr')).toHaveLength(12); // the list from before stays
    expect(document.activeElement!.closest('section')!.contains(status)).toBe(true);
    expect(await axeClean()).toEqual([]);
    await usual(asked); // it had gone through after all
    vi.stubGlobal('fetch', vi.fn(async () => reply(company)));
    await press(w.said.refresh);
    expect(host.querySelectorAll('tbody tr')).toHaveLength(0);
    expect(host.textContent).toContain(w.empty);
  });
  const enter = (on: HTMLElement, repeat: boolean) => on.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true }));
  it('takes a held Enter as one press: a repeat does nothing, on an item that stays listed too', async () => {
    onRelease = () => reply({ approved: 15, waiting: 0 }); // the list does not show it, so the button stays
    await mount();
    await press('Approve Supplier invoice BILL-0001');
    for (const name of ['Approve Supplier invoice BILL-0001', m.waiting.approveAll, m.waiting.said.refresh]) {
      expect(enter(button(name), true)).toBe(false); // the browser makes no click of it
      expect(enter(button(name), false)).toBe(true);
    }
  });
  it('keeps Refresh off while an approval is on its way', async () => {
    onRelease = () => reply({ approved: 15, waiting: 0 });
    await mount();
    await press('Approve Supplier invoice BILL-0001');
    expect(button(m.waiting.said.refresh).disabled).toBe(false);
    let done!: () => void;
    onRelease = () => new Promise((r) => (done = () => r(reply({ approved: 15, waiting: 0 }))));
    await press('Approve Supplier invoice BILL-0001');
    expect(button(m.waiting.said.refresh).disabled).toBe(true);
    await act(async () => done());
    await settle();
    expect(button(m.waiting.said.refresh).disabled).toBe(false);
  });
  it('leads to the sign-in page when the session has ended', async () => {
    const replace = vi.fn();
    vi.stubGlobal('location', { ...window.location, replace });
    await mount();
    onRelease = () => refusal('signed_out', 401, 'x');
    await press(m.waiting.approveAll);
    expect(replace).toHaveBeenCalledWith('/demo/');
  });
});

describe('a service that is busy', () => {
  it.each(['en', 'ar'] as const)('gets an approval once; the person reads that it is busy and may press again (%s)', async (locale) => {
    await mount(<ApprovalsScreen />, locale);
    let sent = 0;
    const words = { en: 'Many people are here now.', ar: 'العرض مشغول الآن.' };
    onRelease = () => (sent++, reply({ error: { code: 'busy', message: words } }, 429));
    const all = messages[locale].practice.waiting.approveAll;
    await press(all);
    expect(sent).toBe(1);
    expect(host.textContent).toContain(messages[locale].practice.waiting.approveAll);
    expect(host.textContent).toContain(words[locale]);
    expect(button(all).disabled).toBe(false);
  });
  it('is asked again by itself, then the page offers to try again', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    vi.spyOn(Math, 'random').mockReturnValue(0); // the longest wait
    const busy = vi.fn(async () => refusal('busy', 429, 'Many people are here now.'));
    vi.stubGlobal('fetch', busy);
    const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    host = document.body.appendChild(document.createElement('main'));
    root = createRoot(host);
    await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC"><ApprovalsScreen /></NextIntlClientProvider>));
    await pass(1900);
    expect(busy).toHaveBeenCalledTimes(1);
    expect(host.textContent).not.toContain('Many people');
    await pass(200);
    expect(busy).toHaveBeenCalledTimes(2);
    expect(host.textContent).not.toContain('Many people');
    for (const gap of BUSY_GAPS.slice(1)) await pass(gap);
    expect(busy).toHaveBeenCalledTimes(BUSY_GAPS.length + 1);
    expect(host.textContent).toContain('Many people are here now.');
    expect(host.querySelector('a[href^="/chat"]')).toBeNull();
    vi.stubGlobal('fetch', vi.fn(async () => reply(first)));
    await act(async () => button(m.error.retry).click());
    await pass(10);
    expect(button(m.waiting.approveAll)).toBeTruthy();
  });
});

describe('whose records these are', () => {
  it.each(['en', 'ar'] as const)('says once that they are made up, with items waiting and with none, and also in words the frame does not know (%s)', async (locale) => {
    const other = { en: 'Another sentence.', ar: 'جملة أخرى.' };
    for (const [held, words] of [[waits, built.notices.company], [[], built.notices.company], [waits, other]] as const) {
      const said = words[locale];
      company = { ...first, held, notices: { ...first.notices, company: words } };
      await mount(<><GroupNotice /><ApprovalsScreen /></>, locale);
      expect(host.textContent!.split(said)).toHaveLength(2); // once
      expect(host.textContent!.indexOf(said)).toBeLessThan(host.textContent!.indexOf(messages[locale].practice.waiting.title));
    }
  });
});

describe('names that come from the plan', () => {
  const hostile = (t: { en: string; ar: string }) => ({ en: `\u202e${t.en}\u2066`, ar: `\u202b${t.ar}\u2069` });
  const controls = /[\u202a-\u202e\u2066-\u2069]/;

  it.each(['en', 'ar'] as const)('lose their direction signs and stand apart in a sentence (%s)', async (locale) => {
    company = {
      ...first,
      held: waits.map((h) => ({ ...h, label: hostile(h.label), partyName: hostile(h.partyName), reason: hostile(h.reason), approvers: h.approvers.map(hostile), against: h.id === 'INV-0001' ? 'SO-0012' : h.against })),
    };
    await mount(<ApprovalsScreen />, locale);
    const said = () => [host.textContent!, ...[...host.querySelectorAll('[aria-label]')].map((e) => e.getAttribute('aria-label')!)];
    expect(said().filter((s) => controls.test(s))).toEqual([]);
    for (const id of ['beside-SO-0012', 'beside-INV-0001', 'beside-PAY-0001']) expect(host.querySelector(`#${id} bdi`)!.textContent).toMatch(/\d/);
    expect(host.querySelector(`[data-group="rules"]`)!.closest('section')!.textContent).toContain(messages[locale].practice.waiting.only);
    const w = messages[locale].practice.waiting;
    const decide = [...host.querySelectorAll('button')].find((b) => b.textContent === w.approveAll)!.parentElement!;
    expect(decide.querySelector('p bdi')).not.toBeNull();
    const invoice = locale === 'en' ? 'Approve Sales invoice INV-0003' : w.approveItem.replace('{item}', 'فاتورة مبيعات INV-0003');
    await press(invoice);
    expect(host.querySelector('[role="status"] bdi')!.textContent).toContain('INV\u20110003');
  });
  it.each([
    ['an amount with more decimals than money has', { amount: `1.${'0'.repeat(101)}` }],
    ['an amount of 19 digits', { amount: '1'.repeat(19) }],
    ['a number of 65 signs', { id: 'X'.repeat(65) }],
    ['a name of 601 signs', { partyName: { en: 'n'.repeat(601), ar: 'n' } }],
  ])('draws nothing of a list with %s', async (_name, bad) => {
    company = { ...first, held: [{ ...waits[0]!, ...bad }] };
    await mount();
    expect(button(m.waiting.approveAll)).toBeUndefined();
    expect(button(m.error.retry)).toBeTruthy();
  });
});

describe('the switch', () => {
  it('has the page in the judge demo only', () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => ApprovalsPage()).toThrow('not found');
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    expect(ApprovalsPage()).toBeTruthy();
  });
});
