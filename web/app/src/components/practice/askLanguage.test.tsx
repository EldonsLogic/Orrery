// @vitest-environment jsdom
// WEB-062: another language while an answer of "Ask your practice company" is on the page (W25). A change of language changes
// neither the question nor its figure, and no AI reads a visitor's words a second time. The answers are recorded from the service.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { AskPanel } from './AskPanel';
import fixture from './Ask.fixture.json';

vi.mock('../../demo/patient', async (original) => ({
  ...(await original<typeof import('../../demo/patient')>()),
  patientFetch: (path: string, init: RequestInit) => fetch(path, init),
}));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Body = { lang: Locale; text?: string; question?: string; about?: string };
let root: Root | null = null;
let host: HTMLElement;
let bodies: Body[];
/** The service: the same answer to every request, marked with the language that was asked for. */
const serve = (data: Record<string, unknown>) => {
  bodies = [];
  vi.stubGlobal('fetch', vi.fn(async (_path: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body)) as Body;
    bodies.push(body);
    const mark = data.kind === 'cannot' || data.kind === 'which' ? 'text' : 'title';
    return new Response(JSON.stringify({ ...data, ...(data.kind === 'unsure' ? {} : { [mark]: `[${body.lang}] ${String(data[mark])}` }) }));
  }));
};
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
const show = async (l: Locale) => {
  root ??= createRoot((host = document.body.appendChild(document.createElement('main'))));
  await act(async () => root!.render(<NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC"><AskPanel /></NextIntlClientProvider>));
  await settle();
};
const box = () => host.querySelector('input')!;
const type = (words: string) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(box(), words);
  box().dispatchEvent(new Event('input', { bubbles: true }));
});
const ask = async (words: string) => {
  await type(words);
  await act(async () => host.querySelector('form')!.requestSubmit());
  await settle();
};
const press = async (words: string) => {
  await act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent === words)!.click());
  await settle();
};
const card = () => host.querySelector('article');

beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined })));
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
});

describe.each([['en', 'ar'], ['ar', 'en']] as const)('from %s to %s', (first, then) => {
  it.each([
    ['a figure', 'How much did we sell this month?', fixture.sales],
    ['a document, its open amount', 'What is still open on INV-0003?', fixture.still_open],
    ['a document, what was paid', 'How much was paid on INV-0003?', fixture.paid],
    ['a document, its state', 'What is the state of INV-0003?', fixture.state],
    ['a choice of customers', 'What did the customer order?', fixture.which],
  ])('%s that code read in typed words: the same words go out again and the same answer comes back', async (_name, words, answer) => {
    serve(answer);
    await show(first);
    await ask(words);
    expect(card()!.textContent).toContain(`[${first}]`);
    await show(then);
    expect(bodies).toEqual([{ text: words, lang: first }, { text: words, lang: then }]);
    expect(card()!.textContent).toContain(`[${then}]`);
    expect(card()!.textContent).toContain(words);
    expect(host.textContent).not.toContain(messages[then].practiceAsk.otherLanguage);
    // and back again
    await show(first);
    expect(bodies[2]).toEqual({ text: words, lang: first });
    expect(card()!.textContent).toContain(`[${first}]`);
    expect(bodies).toHaveLength(3);
  });

  it('a button about one customer keeps the customer', async () => {
    serve(fixture.which);
    await show(first);
    await ask('What did the customer order?');
    const { about, label } = fixture.which.options[1]!;
    await press(label);
    await show(then);
    expect(bodies.slice(1)).toEqual([first, then].map((lang) => ({ question: 'customer_orders', about, lang })));
  });
  it('a button that has no figure is asked again too: no AI reads a button', async () => {
    serve(fixture.cannot);
    await show(first);
    await press(messages[first].practiceAsk.questions.sales_month);
    await show(then);
    expect(bodies).toEqual([first, then].map((lang) => ({ question: 'sales_month', lang })));
    expect(card()!.textContent).toContain(`[${then}]`);
  });

  it.each([
    ['picked by the AI', fixture.chosen],
    ['a choice that the AI led to', { ...fixture.which, by: 'ai' }],
    ['"cannot"', fixture.cannot],
    ['"which question do you mean"', fixture.unsure],
  ])('%s, from typed words: the answer goes, nothing is sent and the words are in the box', async (_name, answer) => {
    serve(answer);
    await show(first);
    await ask('How did we do?');
    expect(card()).not.toBeNull();
    expect(box().value).toBe('');
    await show(then);
    expect(bodies).toHaveLength(1);
    expect(card()).toBeNull();
    expect(box().value).toBe('How did we do?');
    expect(host.querySelector('[role="status"]')!.textContent).toBe(messages[then].practiceAsk.otherLanguage);
    await act(async () => host.querySelector('form')!.requestSubmit());
    await settle();
    expect(bodies[1]).toEqual({ text: 'How did we do?', lang: then });
    expect(host.textContent).not.toContain(messages[then].practiceAsk.otherLanguage);
  });
  it('the line that an answer went goes with the next change of language, and the words stay', async () => {
    serve(fixture.chosen);
    await show(first);
    await ask('How did we do?');
    await show(then);
    const line = () => host.querySelector('[role="status"]')!.textContent;
    expect(line()).toBe(messages[then].practiceAsk.otherLanguage);
    await show(first);
    expect(line()).toBe('');
    expect(box().value).toBe('How did we do?');
    expect(bodies).toHaveLength(1);
  });
  it('what the visitor is typing stays when an answer goes', async () => {
    serve(fixture.chosen);
    await show(first);
    await ask('How did we do?');
    await type('Something else');
    await show(then);
    expect(card()).toBeNull();
    expect(box().value).toBe('Something else');
  });

  it.each([
    ['by code', fixture.still_open, 2],
    ['by the AI', fixture.chosen, 1],
  ])('an answer on its way when the language changes, %s, meets the same rule', async (_name, answer, calls) => {
    serve(answer);
    const real = globalThis.fetch;
    let go!: () => void;
    const held = new Promise<void>((r) => (go = r));
    vi.stubGlobal('fetch', async (path: string, init: RequestInit) => { const res = await real(path, init); await held; return res; });
    await show(first);
    await ask('What is still open on INV-0003?');
    await show(then);
    expect(bodies).toHaveLength(1);
    await act(async () => go());
    await settle();
    await settle();
    expect(bodies.map((b) => b.lang)).toEqual([first, then].slice(0, calls));
    if (calls === 2) expect(card()!.textContent).toContain(`[${then}]`);
    else expect([card(), box().value]).toEqual([null, 'What is still open on INV-0003?']);
  });
  it.each(['on its way', 'on the page'])('an answer %s that goes with its language leaves no title for a screen reader', async (when) => {
    serve(fixture.chosen);
    const real = globalThis.fetch;
    let go!: () => void;
    const held = new Promise<void>((r) => (go = r));
    vi.stubGlobal('fetch', async (path: string, init: RequestInit) => { const res = await real(path, init); await held; return res; });
    const line = () => host.querySelector('[role="status"]')!.textContent;
    const elsewhere = document.body.appendChild(document.createElement('button'));
    await show(first);
    await ask('How did we do?');
    elsewhere.focus();
    if (when === 'on its way') await show(then);
    await act(async () => go());
    await settle();
    if (when === 'on the page') {
      expect(line()).toContain(`[${first}]`);
      await show(then);
    }
    expect(card()).toBeNull();
    expect(line()).toBe(messages[then].practiceAsk.otherLanguage);
    await show(first);
    expect(line()).toBe('');
  });
});

it('leaves the reading place at the language switch', async () => {
  serve(fixture.sales);
  const elsewhere = document.body.appendChild(document.createElement('button'));
  await show('en');
  await press(messages.en.practiceAsk.questions.sales_month);
  elsewhere.focus();
  await show('ar');
  expect(card()!.textContent).toContain('[ar]');
  expect(document.activeElement).toBe(elsewhere);
});
