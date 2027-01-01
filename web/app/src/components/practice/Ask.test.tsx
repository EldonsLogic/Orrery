// @vitest-environment jsdom
// WEB-062: "Ask your practice company" of the online judge demo. The service is a fake; no request leaves the test. The fixture is
// real output of services/studio/practice/ask.py (its test test_the_fixture_of_the_web_tests_is_real_output keeps it so).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { dayText } from '../../reports/format';
import { AskPanel } from './AskPanel';
import { ANSWER_MS, MAX_QUESTION, pageLink, QUESTIONS, sendQuestion } from './AskPort';
import fixture from './Ask.fixture.json';

const pages = vi.hoisted(() => ({ group: 'practice' }));
// Home, Reports and Departments as the demo lists them once they show the judge's company; the test of the links switches it off.
vi.mock('../../lib/demoPages', async (original) => {
  const real = await original<typeof import('../../lib/demoPages')>();
  return { ...real, demoPageOf: (path: string) => (/^\/(home|reports|departments)\//.test(path) ? { path, group: pages.group, ready: true } : real.demoPageOf(path)) };
});

// A busy service is asked again after a wait (demo/patient.test.ts); here the last answer comes at once.
const patient = vi.hoisted(() => ({ calls: [] as string[] }));
vi.mock('../../demo/patient', async (original) => ({
  ...(await original<typeof import('../../demo/patient')>()),
  patientFetch: (path: string, init: RequestInit) => (patient.calls.push(path), fetch(path, init)),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement;
const replace = vi.fn();
type Fetch = (path: string, init: RequestInit) => Promise<Response>;
const serve = (status: number, body: unknown) => {
  const f = vi.fn<Fetch>(async () => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', f);
  return f;
};
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
async function mount(locale: Locale = 'en', heading: 'h1' | 'h2' = 'h1') {
  host = document.body.appendChild(document.createElement('main'));
  root = createRoot(host);
  await act(async () =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <AskPanel heading={heading} />
      </NextIntlClientProvider>,
    ),
  );
}
const button = (name: string) => [...host.querySelectorAll('button')].find((b) => b.textContent === name)!;
const press = async (name: string) => {
  await act(async () => button(name).click());
  await settle();
};
async function type(text: string) {
  const box = host.querySelector('input')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(box, text);
    box.dispatchEvent(new Event('input', { bubbles: true }));
  });
}
async function ask(text: string) {
  await type(text);
  await act(async () => host.querySelector('form')!.requestSubmit());
  await settle();
}
const sent = (f: ReturnType<typeof serve>, call = 0) => JSON.parse(String(f.mock.calls[call]![1].body)) as unknown;
const card = () => host.querySelector('article')!;
// The test's own link drops the slash the build keeps.
const links = () => [...card().querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/?(\?|$)/, '/$1'));
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } })).violations.map((v) => v.id);

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('location', { ...window.location, replace });
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  replace.mockReset();
  pages.group = 'practice';
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('what is sent', () => {
  it('sends typed words with the page language, same origin, and nothing else', async () => {
    const f = serve(200, fixture.sales);
    await mount();
    await ask('  sales\u202e this month\u0007 ');
    expect(f).toHaveBeenCalledTimes(1);
    expect(f.mock.calls[0]![0]).toBe('/v1/demo/ask');
    expect(f.mock.calls[0]![1]).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store' });
    expect(sent(f)).toEqual({ text: 'sales this month', lang: 'en' });
    expect(host.querySelector('input')!.value).toBe('');
    expect(host.querySelector('input')!.maxLength).toBe(MAX_QUESTION);
  });

  it('sends a button as an id of the list, so no word has to be understood', async () => {
    const f = serve(200, fixture.owes);
    await mount('ar');
    await press(messages.ar.practiceAsk.questions.receivables);
    expect(sent(f)).toEqual({ question: 'receivables', lang: 'ar' });
  });

  it('asks for words when there are none, and sends nothing', async () => {
    const f = serve(200, fixture.sales);
    await mount();
    await ask(' \u200b ');
    expect(f).not.toHaveBeenCalled();
    expect(host.querySelector('[role="alert"]')!.textContent).toBe('Type a question first.');
    expect(host.querySelector('input')!.getAttribute('aria-invalid')).toBe('true');
  });

  it('asks one question at a time', async () => {
    let open: (r: Response) => void = () => {};
    const f = vi.fn(() => new Promise<Response>((r) => (open = r)));
    vi.stubGlobal('fetch', f);
    await mount();
    await press(messages.en.practiceAsk.questions.sales_month);
    await press(messages.en.practiceAsk.questions.receivables);
    expect(f).toHaveBeenCalledTimes(1);
    expect(host.querySelector('[role="status"]')!.textContent).toContain('Working out the answer');
    await act(async () => open(new Response(JSON.stringify(fixture.sales))));
    await settle();
    expect(card().textContent).toContain('Sales this month');
  });

  it('says that the first question comes first when a second one is pressed, and keeps what was typed meanwhile', async () => {
    let open: (r: Response) => void = () => {};
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => (open = r))));
    await mount();
    await ask('sales this month');
    const status = host.querySelector('[role="status"]')!;
    expect(status.textContent).not.toContain(messages.en.practiceAsk.oneAtATime);
    await press(messages.en.practiceAsk.questions.receivables);
    expect(status.textContent).toContain(messages.en.practiceAsk.oneAtATime);
    await type('who owes us');
    await act(async () => open(new Response(JSON.stringify(fixture.sales))));
    await settle();
    expect(card().textContent).toContain('Sales this month');
    expect(host.querySelector('input')!.value).toBe('who owes us');
    expect(status.textContent).toBe('');
    await press(messages.en.practiceAsk.questions.receivables); // the next question starts without the remark
    expect(status.textContent).toContain(messages.en.practiceAsk.working);
    expect(status.textContent).not.toContain(messages.en.practiceAsk.oneAtATime);
  });

  it('starts every answer with its first rows, the same one asked again too', async () => {
    const all = messages.en.practiceAsk.allRows.split('{')[0]!;
    const more = () => [...card().querySelectorAll('button')].find((b) => b.textContent!.startsWith(all));
    serve(200, fixture.waiting);
    await mount();
    for (let turn = 0; turn < 2; turn++) {
      await ask('what is waiting');
      expect(more()).toBeDefined();
      await act(async () => more()!.click());
      expect(more()).toBeUndefined();
    }
  });

  it('keeps the button that was pressed in reach while the answer is on its way', async () => {
    let open: (r: Response) => void = () => {};
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => (open = r))));
    await mount();
    await type('sales');
    const send = button(messages.en.practiceAsk.send);
    send.focus();
    await act(async () => send.click());
    expect([send.disabled, send.getAttribute('aria-busy'), document.activeElement === send]).toEqual([false, 'true', true]);
    await act(async () => open(new Response('{}', { status: 500 })));
    await settle();
    expect([send.getAttribute('aria-busy'), document.activeElement === send]).toEqual([null, true]);
    const again = button(messages.en.practiceAsk.retry);
    again.focus();
    await act(async () => again.click());
    expect([again.disabled, again.getAttribute('aria-busy'), document.activeElement === again]).toEqual([false, 'true', true]);
  });

  it('gives the answer the reading place only when the visitor has not moved on', async () => {
    let open: (r: Response) => void = () => {};
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => (open = r))));
    await mount();
    const box = () => host.querySelector('input')!;
    const answered = async () => {
      await act(async () => open(new Response(JSON.stringify(fixture.sales))));
      await settle();
    };
    box().focus();
    await ask('sales this month'); // sent with Enter: the box still has the focus and nothing more is typed
    await answered();
    expect(document.activeElement).toBe(card().querySelector('h2'));
    expect(host.querySelector('[role="status"]')!.textContent).toBe(''); // the reading place says it already

    box().focus();
    await ask('sales this month');
    await type('who owes us'); // the next question is on its way
    await answered();
    expect([document.activeElement === box(), box().value]).toEqual([true, 'who owes us']);
    const said = () => host.querySelector('[role="status"]')!.textContent;
    expect(said()).toBe(card().querySelector('h2')!.textContent); // who types on is not moved, and still hears that it is here

    const send = button(messages.en.practiceAsk.send);
    send.focus();
    await act(async () => send.click());
    expect(said()).toContain(messages.en.practiceAsk.working);
    expect(said()).not.toContain(card().querySelector('h2')!.textContent); // gone with the next question
    box().focus(); // went to the box, no key yet
    await answered();
    expect([document.activeElement === box(), said()]).toEqual([true, card().querySelector('h2')!.textContent]);

    await ask('sales this month'); // and the title of this one is not read twice
    await answered();
    expect([document.activeElement === card().querySelector('h2'), said()]).toEqual([true, '']);
  });

  it.each([
    [429, { error: { code: 'daily_limit' } }, 'dailyLimit'],
    [409, { error: { code: 'not_approved' } }, 'notApproved'],
  ] as const)('keeps a reading place when "Try again" ends in an answer without that button (%s)', async (status, body, words) => {
    serve(500, {});
    await mount();
    await ask('sales');
    const again = button(messages.en.practiceAsk.retry);
    again.focus();
    serve(status, body);
    await act(async () => again.click());
    await settle();
    expect(host.textContent).toContain(messages.en.practiceAsk[words]);
    expect(again.isConnected).toBe(false);
    expect(document.activeElement).toBe(host.querySelector('h1'));

    host.querySelector('input')!.focus(); // somebody who went on typing keeps the box
    serve(200, fixture.sales);
    await type('sales');
    await press(messages.en.practiceAsk.send);
    expect(host.querySelector('[data-figure]')).not.toBeNull();
  });

  it('shows six questions first and all of them on request', async () => {
    serve(200, fixture.sales);
    await mount();
    const shown = () => host.querySelectorAll('ul li').length;
    expect(shown()).toBe(6);
    await press('Show all questions');
    expect(shown()).toBe(QUESTIONS.length);
    expect(Object.keys(messages.en.practiceAsk.questions)).toEqual([...QUESTIONS]);
  });
});

describe('the answers', () => {
  it('shows the question as understood, the figure, how it was worked out and where it stands', async () => {
    serve(200, fixture.owes);
    await mount();
    await ask('who owes us');
    const text = card().textContent!;
    for (const part of ['You asked: who owes us', 'Understood as: Who owes us money', 'Customers owe you', fixture.owes.how]) expect(text).toContain(part);
    expect(card().querySelector('[data-figure] bdi')!.textContent!.replace(/[^\d.]/g, '')).toBe(fixture.owes.figure!.amount);
    expect(links()).toContain('/home/');
    expect(document.activeElement).toBe(card().querySelector('h2'));
    expect(text).not.toContain('An AI');
  });

  it('links each document to its record and shows the rest of a long list on request', async () => {
    serve(200, fixture.waiting);
    await mount();
    await ask('what is waiting?');
    const rows = fixture.waiting.rows;
    expect(card().querySelectorAll('ul li')).toHaveLength(4);
    expect(links()[0]).toBe(`/records/?type=${rows[0]!.type}&id=${rows[0]!.ref}`);
    await press(`Show all ${rows.length}`);
    expect(card().querySelectorAll('ul li')).toHaveLength(rows.length);
  });

  it('says when an AI chose the question, and offers others', async () => {
    const f = serve(200, fixture.chosen);
    await mount();
    await ask('how much money do we make');
    expect(card().textContent).toContain('An AI picked this question from a fixed list. Code worked out the answer.');
    const other = fixture.chosen.near![0]!.question as (typeof QUESTIONS)[number];
    await act(async () => [...card().querySelectorAll('button')].find((b) => b.textContent === messages.en.practiceAsk.questions[other])!.click());
    await settle();
    expect(sent(f, 1)).toEqual({ question: other, lang: 'en' });
  });

  it('says so only when an AI did, whatever else the answer carries', async () => {
    serve(200, { ...fixture.chosen, by: 'code' });
    await mount();
    await ask('how much money do we make');
    expect(card().textContent).toContain(messages.en.practiceAsk.other); // the other questions are there
    expect(card().textContent).not.toContain('An AI');
  });

  it.each(['en', 'ar'] as const)('says what is still open on a document, and never its total alone (%s)', async (locale) => {
    const said = messages[locale].practiceAsk;
    serve(200, fixture.still_open);
    await mount(locale);
    await ask('how much is left to pay on INV-0003');
    expect(card().textContent).toContain(`${said.understood}: ${said.openOn.replace('{name}', 'INV-0003')}`);
    expect(card().querySelector('[data-figure] bdi')!.textContent!.replace(/[^\d.]/g, '')).toBe('1070.68');
    const lines = [...card().querySelectorAll('li')].map((li) => li.textContent!);
    expect(lines).toHaveLength(2);
    expect(lines[0]).toContain('2,676.68');
    expect(lines[0]).toContain(fixture.still_open.rows![0]!.note);
    expect(await axeClean()).toEqual([]);
    serve(200, fixture.paid); // what was paid is the figure, and what is open stands below it
    await ask('how much was paid on INV-0003');
    expect(card().textContent).toContain(`${said.understood}: ${said.openOn.replace('{name}', 'INV-0003')}`);
    expect(said.openOn).toMatch(locale === 'en' ? /was paid and what is still open/ : /المدفوع وكم المتبقي/);
    expect(card().querySelector('[data-figure] bdi')!.textContent!.replace(/[^\d.]/g, '')).toBe('1606.00');
    expect(card().querySelectorAll('li')[1]!.textContent).toContain('1,070.68');
    serve(200, fixture.state_entered);
    await ask('INV-0003');
    expect(card().textContent).toContain(`${said.understood}: ${said.stateOf.replace('{name}', 'INV-0003')}`);
    expect(card().querySelectorAll('li')).toHaveLength(3);
    expect(card().querySelectorAll('li')[2]!.textContent).toContain('1,070.68');
  });

  it('offers the state of the document that was named, by its number', async () => {
    const f = serve(200, fixture.paper);
    await mount();
    await ask('how much is left to pay on INV-0003');
    await act(async () => [...card().querySelectorAll('button')].find((b) => b.textContent === 'What is the state of INV-0003?')!.click());
    await settle();
    expect(sent(f, 1)).toEqual({ question: 'record_state', about: 'INV-0003', lang: 'en' });
  });

  it.each(['en', 'ar'] as const)('says that an AI picked the question also when a document has to be chosen, and only then (%s)', async (locale) => {
    const words = messages[locale].practiceAsk.chosenWhich;
    serve(200, fixture.chosen_which);
    await mount(locale);
    await ask('how much money do we make');
    expect(host.textContent).toContain(words);
    expect([...card().querySelectorAll('button')].map((b) => b.textContent)).toEqual(expect.arrayContaining(fixture.chosen_which.options!.map((o) => o.label)));
    serve(200, fixture.which);
    await ask('orders');
    expect(host.textContent).not.toContain(words);
  });

  it('a link that stands alone is as high as a finger needs', async () => {
    serve(200, fixture.sales);
    await mount();
    await ask('sales');
    const sheet = readFileSync(join(__dirname, 'Ask.module.css'), 'utf8');
    expect(sheet).toMatch(/\.target \{[^}]*min-block-size: var\(--touch-target\)/);
    const alone = [...card().querySelectorAll('a')];
    expect(alone.length).toBeGreaterThan(0);
    for (const a of alone) expect(a.className).toContain('target');
  });

  it('lets a visitor choose the customer, and asks with the id the service gave', async () => {
    const f = serve(200, fixture.which);
    await mount();
    await ask('orders by customer');
    const option = fixture.which.options![0]!;
    await act(async () => [...card().querySelectorAll('button')].find((b) => b.textContent === option.label)!.click());
    await settle();
    expect(sent(f, 1)).toEqual({ question: 'customer_orders', about: option.about, lang: 'en' });
  });

  it('says honestly what the month cannot answer and what it can', async () => {
    serve(200, fixture.cannot);
    await mount();
    await ask('what is our profit');
    expect(card().querySelector('h2')!.textContent).toBe("The practice month can't answer this");
    expect(card().querySelectorAll('button')).toHaveLength(3);
    expect(card().querySelector('[data-figure]')).toBeNull();
  });

  it.each([['en', 'fixed set of questions'], ['ar', 'مجموعة ثابتة من الأسئلة']] as const)('says when unsure that it answers a fixed set of questions (%s)', async (locale, says) => {
    serve(200, fixture.unsure);
    await mount(locale);
    await ask('x');
    expect(card().textContent).toContain(messages[locale].practiceAsk.unsureText);
    expect(messages[locale].practiceAsk.unsureText).toContain(says);
  });

  it('offers three buttons when unsure, one with the name of the customer', async () => {
    serve(200, fixture.unsure_named);
    await mount();
    await ask('give me the phone of Al Khaima');
    const names = [...card().querySelectorAll('button')].map((b) => b.textContent!);
    expect(names).toHaveLength(3);
    expect(names.some((n) => n.startsWith('What did Al Khaima'))).toBe(true);
  });

  it.each(['en', 'ar'] as const)('says that a question about one customer or item is not answered here, and leads to where it stands (%s)', async (locale) => {
    const said = messages[locale].practiceAsk;
    for (const [one, href] of [[fixture.one_customer, '/reports/'], [fixture.one_item, '/records/?type=item&id=ITEM-001']] as const) {
      serve(200, one);
      await mount(locale);
      await ask('x');
      expect(card().querySelector('h2')!.textContent).toBe(one.title);
      expect(card().textContent).toContain(one.text);
      expect(card().textContent).not.toContain(said.cannot);
      expect(links()).toEqual([href]);
      expect(card().querySelectorAll('button')).toHaveLength(3);
      expect(card().querySelector('[data-figure]')).toBeNull();
      expect(await axeClean()).toEqual([]);
      act(() => root?.unmount());
      document.body.innerHTML = '';
    }
  });

  it.each(['en', 'ar'] as const)('says up to which day every answer counts (%s)', async (locale) => {
    const words = messages[locale].practiceAsk.asOf.replace('{day}', dayText('2026-10-31', locale));
    for (const one of [fixture.sales, fixture.owes, fixture.stock, fixture.state, fixture.chosen]) {
      serve(200, one);
      await mount(locale);
      await ask('x');
      expect(card().textContent).toContain(words);
      act(() => root?.unmount());
      document.body.innerHTML = '';
    }
  });

  it("says that the AI's share of the day is used up, and still offers the ready questions", async () => {
    serve(200, { ...fixture.unsure, aiLimit: true });
    await mount();
    await ask('hm');
    expect(card().textContent).toContain(messages.en.practiceAsk.aiLimit);
    expect(card().textContent).not.toContain(messages.en.practiceAsk.unsureText);
    expect(card().querySelectorAll('button')).toHaveLength(3);
    expect(await axeClean()).toEqual([]);
  });

  it.each(['h1', 'h2'] as const)('leaves no gap between the levels of its headings (%s)', async (heading) => {
    serve(200, fixture.sales);
    await mount('en', heading);
    await ask('sales');
    const levels = [...host.querySelectorAll('h1,h2,h3,h4')].map((h) => Number(h.tagName[1]));
    expect(levels[0]).toBe(Number(heading[1]));
    expect(new Set(levels.slice(1))).toEqual(new Set([levels[0]! + 1]));
  });

  it("draws a visitor's words as text, never as a page", async () => {
    serve(200, fixture.unsure);
    await mount();
    await ask('<img src=x onerror=alert(1)><b>hi</b>');
    expect(card().querySelector('img, b')).toBeNull();
    expect(card().textContent).toContain('<img src=x onerror=alert(1)><b>hi</b>');
  });

  it.each(['en', 'ar'] as const)('has no accessibility fault in %s, in any kind of answer', async (locale) => {
    for (const one of [fixture.waiting_ar, fixture.vat_ar, fixture.state, fixture.best, fixture.chosen, fixture.which, fixture.cannot, fixture.unsure]) {
      serve(200, one);
      await mount(locale);
      await ask('sales');
      expect(card(), `${one.kind} ${JSON.stringify(one).slice(-60)}`).not.toBeNull();
      expect(await axeClean()).toEqual([]);
      act(() => root?.unmount());
      document.body.innerHTML = '';
    }
  }, 30_000);
});

describe('stock, bank and until when', () => {
  it.each([['en', 'Due on '], ['ar', 'موعدها ']] as const)('says on which day an open invoice falls due, and never that it was (%s)', async (locale, words) => {
    serve(200, fixture.until);
    await mount(locale);
    await ask('x');
    await press(messages[locale].practiceAsk.allRows.replace('{count}', String(fixture.until.rows.length)));
    expect(card().textContent!.split(words)).toHaveLength(fixture.until.rows.length + 1);
    expect(card().textContent).not.toContain(messages[locale].practiceAsk.due.split('{')[0]);
    expect(await axeClean()).toEqual([]);
  });

  it('shows quantities as numbers without a currency, and leads to the page with the same figure', async () => {
    serve(200, fixture.stock);
    await mount();
    await ask('x');
    const first = fixture.stock.rows[0]!;
    expect([...card().querySelectorAll('li')].find((li) => li.textContent!.includes(first.label))!.textContent).toBe(`${first.label}${first.value.count}`);
    expect(card().textContent).toContain('made up');
    expect(links()).toEqual(['/departments/inventory/']);
  });

  it.each(['en', 'ar'] as const)('names each low item with what is left, which can be less than nothing, and its reorder level (%s)', async (locale) => {
    const short = { ...fixture.low, rows: [...fixture.low.rows, { ...fixture.low.rows[0]!, label: 'Promised twice', value: { count: -1200 }, level: 1500 }] };
    serve(200, short);
    await mount(locale);
    await ask('x');
    const lines = [...card().querySelectorAll('li')].map((li) => li.textContent!.replace(/[\u200e\u200f]/g, ''));
    for (const [i, r] of short.rows.entries()) expect(lines[i]).toBe(`${r.label}${r.value.count}${messages[locale].practiceAsk.level.replace('{count}', String(r.level))}`);
    expect(short.rows.length).toBe(4);
    expect(links()).toEqual(['/departments/inventory/']);
    expect(await axeClean()).toEqual([]);
  });

  it('shows the bank and the cash box apart, and what still waits', async () => {
    serve(200, fixture.bank);
    await mount();
    await ask('x');
    for (const r of fixture.bank.rows) expect(card().textContent).toContain(r.label);
    expect(card().textContent).toContain('Waiting for a person');
    expect(links()).toEqual(['/departments/accounting/']);
  });
});

describe('what it does not draw', () => {
  const edit = (change: (d: Record<string, unknown>) => void) => {
    const d = structuredClone(fixture.owes) as Record<string, unknown>;
    change(d);
    return d;
  };
  it.each([
    ['an answer that does not say it is made up', edit((d) => delete d.standIn)],
    ['an answer that claims a real system', edit((d) => (d.realSystemBuilt = true))],
    ['a question outside the list', edit((d) => (d.question = 'delete_all'))],
    ['a page outside the list', edit((d) => (d.page = { id: 'https://example.com' }))],
    ['a record page without its kind', edit((d) => (d.page = { id: 'records' }))],
    ['an amount that is no number', edit((d) => (d.figure = { amount: '1e9', currency: 'AED' }))],
    ['a figure without a kind', edit((d) => (d.figure = {}))],
    ['a record address with a path in it', edit((d) => (d.rows = [{ what: '', label: 'x', value: null, note: '', ref: '//evil', type: 'sales_invoice' }]))],
    ['an answer without its period', edit((d) => delete d.period)],
    ['a period that is no two days', edit((d) => (d.period = ['2026-10-01', 'today']))],
    ['rows that are no list', edit((d) => (d.rows = 'x'))],
    ['a link outside the list where nothing is answered', { ...structuredClone(fixture.one_customer), page: { id: 'https://example.com' } }],
    ['a text', 'hello'],
    ['nothing', 'null'],
  ])('%s', async (_name, body) => {
    serve(200, body);
    expect(await sendQuestion({ text: 'x' }, 'en')).toEqual({ kind: 'error' });
  });
});

describe('when there is no answer', () => {
  it('waits no longer than its limit for the service, says so, and then every question works again', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      const hang = vi.fn<Fetch>((_path, init) => new Promise((_ok, no) => init.signal!.addEventListener('abort', () => no(init.signal!.reason as Error))));
      vi.stubGlobal('fetch', hang);
      await mount();
      await type('sales this month');
      await act(async () => host.querySelector('form')!.requestSubmit());
      await act(async () => vi.advanceTimersByTimeAsync(ANSWER_MS - 1));
      expect(host.textContent).toContain(messages.en.practiceAsk.working);
      await act(async () => vi.advanceTimersByTimeAsync(1));
      expect(host.textContent).toContain(messages.en.practiceAsk.error);
      expect(host.textContent).not.toContain(messages.en.practiceAsk.working);
      expect(ANSWER_MS).toBe(45_000);
      const f = serve(200, fixture.owes);
      await act(async () => button(messages.en.practiceAsk.questions.receivables).click());
      await act(async () => vi.advanceTimersByTimeAsync(0));
      expect(f).toHaveBeenCalledTimes(1);
      expect(card().textContent).toContain('Customers owe you');
    } finally {
      vi.useRealTimers();
    }
  });

  it('leaves no clock and no listener behind after an answer', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      serve(200, fixture.sales);
      const { signal } = new AbortController();
      const off = vi.spyOn(signal, 'removeEventListener');
      expect((await sendQuestion({ text: 'x' }, 'en', signal)).kind).toBe('ready');
      expect(vi.getTimerCount()).toBe(0);
      expect(off).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('stops asking when the visitor leaves the page', async () => {
    const f = vi.fn<Fetch>(() => new Promise(() => {}));
    vi.stubGlobal('fetch', f);
    await mount();
    await ask('sales');
    expect(f.mock.calls[0]![1].signal!.aborted).toBe(false);
    act(() => root?.unmount());
    expect(f.mock.calls[0]![1].signal!.aborted).toBe(true);
  });

  it.each([
    [429, { error: { code: 'busy' } }, 'The demo is busy. Wait a few seconds, then try again.', true],
    [429, { error: { code: 'daily_limit' } }, "You have reached today's limit in this demo. Try again tomorrow.", false],
    [409, { error: { code: 'not_approved' } }, 'Approve your plan first, or finish the open question in the chat. Then your practice company appears here.', false],
    [409, { error: { code: 'PRACTICE-PLAN', message: { en: 'The plan has <b>no</b> currency.', ar: 'لا توجد عملة.' } } }, 'The plan has <b>no</b> currency.', false],
    [500, 'oops', 'The answer did not arrive', true],
    [400, { error: { code: 'invalid_request' } }, 'The answer did not arrive', true],
  ])('%i %j', async (status, body, words, retry) => {
    const f = serve(status, body);
    await mount();
    await ask('sales this month');
    expect(host.textContent).toContain(words);
    expect(host.querySelector('article')).toBeNull();
    expect(host.querySelector('input')!.value).toBe('sales this month'); // the words stay, to send again
    expect(Boolean(button('Try again'))).toBe(retry);
    expect(await axeClean()).toEqual([]);
    if (!retry) return;
    f.mockImplementation(async () => new Response(JSON.stringify(fixture.sales)));
    await press('Try again');
    expect(sent(f, 1)).toEqual({ text: 'sales this month', lang: 'en' });
    expect(card().textContent).toContain('Sales this month');
  });

  it('waits for a busy service by itself, as the other pages do', async () => {
    patient.calls.length = 0;
    serve(200, fixture.sales);
    await sendQuestion({ text: 'x' }, 'en');
    expect(patient.calls).toEqual(['/v1/demo/ask']);
  });

  it('goes to the sign-in of the demo when the session has ended', async () => {
    serve(401, {});
    await mount();
    await ask('sales');
    expect(replace).toHaveBeenCalledWith('/demo/');
  });

  it('says so when the network fails', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('down'))));
    await mount('ar');
    await ask('كم بعنا');
    expect(host.textContent).toContain(messages.ar.practiceAsk.error);
  });
});

describe('what the page says of itself', () => {
  it.each(['en', 'ar'] as const)('says when words go to an AI service, and what is hidden first (%s)', async (locale) => {
    serve(200, fixture.sales);
    await mount(locale);
    const intro = host.querySelector('header p')!.textContent!;
    for (const part of locale === 'en' ? ["If code can't place your question, an AI service may read your words", 'customers, suppliers and items are hidden first', 'other or misspelt names are not'] : ['فقد تقرأ خدمة ذكاء اصطناعي كلماتك', 'العملاء والموردين والأصناف المعروفة', 'أما الأسماء الأخرى أو المكتوبة خطأً فلا تُخفى'])
      expect(intro).toContain(part);
  });

  // jsdom draws nothing, so the two rules of the sheet are read here; both were seen in a browser too.
  const sheet = readFileSync(join(__dirname, 'Ask.module.css'), 'utf8');
  it('keeps a status line without words to see where a screen reader listens, on this page and on the reminders', () => {
    const rule = sheet.match(/\.status:empty,\s*\.heard \{[^}]*\}/)?.[0]; // ReminderCard.tsx has the first of the two
    expect(rule).toMatch(/position: absolute;[^}]*clip-path/);
    expect(rule).not.toMatch(/display:\s*none|visibility/);
  });
  it('draws no frame around a title that only gets the reading place', () => {
    expect(sheet).toMatch(/\.panel \[tabindex='-1'\]:focus-visible \{\s*outline: none;/);
    expect(sheet.match(/outline: none/g)).toHaveLength(1);
  });
});

describe('the page of an answer', () => {
  it('is a page the demo serves with the own plan or practice company, or no link', () => {
    expect(pageLink({ id: 'home' })).toEqual({ href: '/home/', name: 'home' });
    expect(pageLink({ id: 'records', type: 'sales_invoice', record: 'INV-0001' })).toEqual({ href: '/records/?type=sales_invoice&id=INV-0001', name: 'records' });
    for (const id of ['home', 'reports', 'purchasing', 'approvals', 'blueprint', 'reminders', 'inventory', 'accounting'] as const) {
      const link = pageLink({ id });
      expect(link, id).not.toBeNull();
      expect(link!.href).toMatch(/^\/[a-z/]+\/$/);
    }
  });

  it('is never a page that shows a sample company', async () => {
    pages.group = 'more';
    expect(pageLink({ id: 'home' })).toBeNull();
    serve(200, fixture.owes);
    await mount();
    await ask('who owes us');
    expect(links()).toEqual([]);
    expect(card().textContent).toContain(fixture.owes.how);
  });
});
