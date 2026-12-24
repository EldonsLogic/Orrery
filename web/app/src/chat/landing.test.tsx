// @vitest-environment jsdom
// WEB-062: a reply that is longer than the screen lands at its first line; a short one sits above the message box as before.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { ChatScreen } from '../components/chat/ChatScreen';
import type { DemoConversation } from '../demo/api';
import { createFakePort } from './fake';
import { landing } from './follow';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const LOCALES = ['en', 'ar'] as const;
const WORDS = { en: 'Here is what I understood', ar: 'هذا ما فهمته' };

// jsdom lays nothing out: a page in numbers. The screen is 800 high and the reply begins at 700; `earlier` is where an older
// one begins, and `bar` the room a row leaves for the top bar.
const page = { height: 800, reply: 700, earlier: 100, bar: 0, y: 0 };
const style = window.getComputedStyle.bind(window);
const moves: ScrollToOptions[] = [];
let calm = false;
let root: Root;
let host: HTMLElement;
beforeEach(() => {
  Object.assign(page, { height: 800, reply: 700, earlier: 100, bar: 0, y: 0 });
  moves.length = 0;
  calm = false;
  vi.stubGlobal('innerHeight', 800);
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => page.y });
  Object.defineProperty(document.documentElement, 'scrollHeight', { configurable: true, get: () => page.height });
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: calm && q.includes('reduce'), addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('scrollTo', (to: ScrollToOptions) => {
    moves.push(to);
    scrolled(Math.max(0, Math.min(to.top!, page.height - 800)));
  });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    return { top: (this.dataset.role !== 'assistant' ? 0 : this.nextElementSibling ? page.earlier : page.reply) - page.y } as DOMRect;
  });
  vi.stubGlobal('getComputedStyle', (el: Element) => ((el as HTMLElement).dataset.role ? { scrollMarginTop: `${page.bar}px` } : style(el)));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const scrolled = (y: number) => {
  page.y = y;
  window.dispatchEvent(new Event('scroll'));
};
function open(l: 'ar' | 'en', demo?: DemoConversation) {
  const port = createFakePort(() => [], { manual: true });
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  act(() => root.render(
    <NextIntlClientProvider locale={l} messages={messages[l]} timeZone="UTC">
      <ChatScreen port={port} roles={['owner']} demo={demo} />
    </NextIntlClientProvider>,
  ));
  const send = () => act(() => host.querySelector<HTMLButtonElement>('li button')!.click());
  /** The next words of the reply, which make the page this high. */
  const words = (height: number) => act(() => {
    page.height = height;
    port.emit({ type: 'text_delta', messageId: 'm1', delta: `${WORDS[l]} ` });
  });
  return { port, send, words };
}

describe('a reply lands', () => {
  it.each(LOCALES)('at its first line when it is longer than the screen (%s)', (l) => {
    const { send, words } = open(l);
    send();
    for (const height of [900, 1300, 1700, 2600]) words(height);
    expect(page.y).toBe(700);
  });

  it.each(LOCALES)('above the message box when it fits, as before (%s)', (l) => {
    const { send, words } = open(l);
    send();
    for (const height of [900, 1000, 1200]) words(height);
    expect(page.y).toBe(400); // the end of the page
  });

  it.each(LOCALES)('without moving a reader who has scrolled up, or who has read on (%s)', (l) => {
    const { port, send, words } = open(l);
    send();
    words(1400);
    expect(page.y).toBe(600);
    act(() => scrolled(0));
    words(1900);
    expect(page.y).toBe(0);
    act(() => scrolled(1100)); // now at the end of the page, below the first line
    act(() => port.emit({ type: 'text_end', messageId: 'm1' }));
    act(() => port.emit({ type: 'abstain', clarifyKey: 'generic' }));
    expect(page.y).toBe(1100); // a card below the reply does not take the reader back up to its first line
  });

  it('at once, and a sent message glides only for a reader who has not asked for less motion', () => {
    for (const less of [false, true]) {
      calm = less;
      moves.length = 0;
      Object.assign(page, { height: 800, y: 0 });
      const { send, words } = open('en');
      send();
      words(2600);
      expect(moves.map((m) => m.behavior)).toEqual([less ? 'auto' : 'smooth', 'auto']);
      if (!less) {
        act(() => root.unmount());
        host.remove();
      }
    }
  });

  it.each(LOCALES)('at its first line too when a conversation comes back (%s)', async (l) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ next: [] }))));
    page.height = 2600;
    open(l, { turns: [{ role: 'user', text: WORDS[l] }, { role: 'assistant', text: WORDS[l] }], older: false });
    await act(async () => {});
    expect(page.y).toBe(700);
  });

  it.each(LOCALES)('below the top bar, by the room its row leaves for it (%s)', (l) => {
    page.bar = 68;
    const { send, words } = open(l);
    send();
    words(2600);
    expect(page.y).toBe(700 - 68);
  });

  it.each(LOCALES)('at the newest reply, not at an older one (%s)', async (l) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ next: [] }))));
    page.height = 2600;
    open(l, { turns: [{ role: 'assistant', text: WORDS[l] }, { role: 'user', text: WORDS[l] }, { role: 'assistant', text: WORDS[l] }], older: false });
    await act(async () => {});
    expect(page.y).toBe(700);
  });

  it('clear of the top bar: the row says how much room that takes', () => {
    const sheet = readFileSync(join(__dirname, '../components/chat/Chat.module.css'), 'utf8');
    expect(sheet).toMatch(/\.row \{[^}]*scroll-margin-block-start: calc\(var\(--shell-bar-offset, 0rem\) \+ var\(--space-\d\)\)/);
    expect(landing({ innerHeight: 800, scrollY: 0, scrollHeight: 2600, replyTop: 700 })).toBe(700);
    expect(landing({ innerHeight: 800, scrollY: 0, scrollHeight: 2600 })).toBe(1800); // the reader's own message: the end
    expect(landing({ innerHeight: 800, scrollY: 900, scrollHeight: 2600, replyTop: 700 })).toBeNull(); // never up
  });
});

describe('an answer that waits for a yes', () => {
  const card = { type: 'confirm_required', confirmId: 'c1', tool: 'sales_order.submit', risk: 'R2', changes: [] } as const;

  it.each(LOCALES)('of the demo has its buttons in a strip of their own above the message box, so they show while the reply is read from its first line (%s)', async (l) => {
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ next: ['confirm'] }))));
    const m = messages[l].demo.chat;
    const { port, send, words } = open(l, { turns: [], older: false });
    send(); // the sample company's button, which goes away
    words(2600);
    await act(async () => port.emit({ type: 'run_finished', outcome: 'done' }));
    const group = document.activeElement as HTMLElement;
    expect(group.getAttribute('aria-label')).toBe(m.next.label);
    expect([...group.querySelectorAll('button')].map((b) => b.textContent)).toEqual([m.next.confirm]);
    const strip = group.parentElement!;
    expect(strip.parentElement).toBe(host.querySelector('section')); // it can stay in sight along the whole conversation
    expect(strip.querySelector('ol')).toBeNull();
    expect(strip.nextElementSibling!.querySelector('textarea')).not.toBeNull();
    expect(page.y).toBe(700);
    expect(focus.mock.calls).toEqual([[{ preventScroll: true }]]); // the focus moves nothing
  });

  it('the strip is held right above the message box, at the bottom of the screen where that is not held, and under it if the two ever meet', () => {
    const sheet = readFileSync(join(__dirname, '../components/chat/Chat.module.css'), 'utf8');
    const rule = (name: string) => sheet.slice(sheet.indexOf(`\n.${name} {`)).split('}')[0]!;
    expect(rule('hold')).toMatch(/position: sticky;\s+inset-block-end: var\(--dock-block, max\(var\(--space-1\), var\(--safe-block-end\)\)\);/);
    const layer = (name: string) => Number(/z-index: (\d)/.exec(rule(name))![1]);
    expect(layer('hold')).toBeLessThan(layer('dock'));
    expect(sheet.split('.hold {')).toHaveLength(2); // no screen lets go of it
  });

  it.each(LOCALES)('on a card is met at the buttons of the card, also by a reader who is still where the reply landed (%s)', (l) => {
    const { port, send, words } = open(l);
    send();
    words(2600);
    expect(page.y).toBe(700);
    act(() => port.emit(card));
    expect(page.y).toBe(1800); // the end of the page: the card is the last thing in it
  });

  it.each(LOCALES)('on a card does not move a reader who has scrolled up (%s)', (l) => {
    const { port, send, words } = open(l);
    send();
    words(2600);
    act(() => scrolled(300));
    act(() => port.emit(card));
    expect(page.y).toBe(300);
  });
});
