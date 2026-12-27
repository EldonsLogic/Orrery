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
// one begins, and `bar` the room a row leaves for the top bar. `box` is the height of the message box and `strip` that of the
// next steps above it; both are the last things in the page.
const page = { height: 800, reply: 700, earlier: 100, bar: 0, y: 0, box: 0, strip: 0, words: 0 }; // `words`: how far below its beginning the first line of the reply stands
const strip = () => document.querySelector<HTMLElement>('section > div:nth-last-child(2)')!;
const full = () => page.height + (document.querySelector('[role=group] > *') ? page.strip : 0);
const style = window.getComputedStyle.bind(window);
const moves: ScrollToOptions[] = [];
let calm = false;
let root: Root;
let host: HTMLElement;
beforeEach(() => {
  Object.assign(page, { height: 800, reply: 700, earlier: 100, bar: 0, y: 0, box: 0, strip: 0, words: 0 });
  moves.length = 0;
  calm = false;
  vi.stubGlobal('innerHeight', 800);
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => page.y });
  Object.defineProperty(document.documentElement, 'scrollHeight', { configurable: true, get: full });
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: calm && q.includes('reduce'), addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('scrollTo', (to: ScrollToOptions) => {
    moves.push(to);
    scrolled(Math.max(0, Math.min(to.top!, full() - 800)));
  });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.querySelector('textarea') && this.matches('section > div')) return { top: Math.min(800, full() - page.y) - page.box } as DOMRect; // held at the bottom
    if (this === strip()) return { top: page.height - page.box - page.y, bottom: full() - page.box - page.y, height: full() - page.height } as DOMRect;
    if (this.matches('li:last-child[data-role=assistant] p')) return { top: page.reply + page.words - page.y } as DOMRect;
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
    expect([27, 52].map((give) => landing({ innerHeight: 800, scrollY: 0, scrollHeight: 1552, replyTop: 700, give }))).toEqual([700, 752]); // all of it or nothing
    expect(landing({ innerHeight: 800, scrollY: 0, scrollHeight: 2600 })).toBe(1800); // the reader's own message: the end
    expect(landing({ innerHeight: 800, scrollY: 900, scrollHeight: 2600, replyTop: 700 })).toBeNull(); // never up
  });
});

describe('an answer that waits for a yes', () => {
  const card = { type: 'confirm_required', confirmId: 'c1', tool: 'sales_order.submit', risk: 'R2', changes: [] } as const;

  it.each(LOCALES)('of the demo has its button in a strip of its own between the reply and the message box, and the focus is one step before it (%s)', async (l) => {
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
    expect(strip.parentElement).toBe(host.querySelector('section')); // so it can be held in sight along the whole conversation
    expect(strip.querySelector('ol')).toBeNull();
    expect(strip.nextElementSibling!.querySelector('textarea')).not.toBeNull();
    expect(page.y).toBe(700);
    expect(focus.mock.calls).toEqual([[{ preventScroll: true }]]); // the focus moves nothing
  });

  /** The demo with a long reply, all of it there and what it offers next below it. */
  const offered = async (l: 'ar' | 'en', next: string[], height = 2600, during?: () => void) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ next }))));
    Object.assign(page, { box: 100, strip: 52 });
    const at = open(l, { turns: [], older: false });
    at.send();
    at.words(height);
    during?.();
    await act(async () => at.port.emit({ type: 'run_finished', outcome: 'done' }));
    return at;
  };
  const held = () => strip().className.includes('held');
  const yes = (l: 'ar' | 'en', key: 'confirm' | 'usual' = 'confirm') => [...strip().querySelectorAll('button')].find((b) => b.textContent === messages[l].demo.chat.next[key])!;

  it.each([['en', 'confirm'], ['ar', 'confirm'], ['en', 'usual'], ['ar', 'usual']] as const)('waits below the last line of its reply, and is held in sight only after that has been on screen once (%s, %s)', async (l, key) => {
    const { port } = await offered(l, [key]);
    expect([page.y, held()]).toEqual([700, false]); // the reader is at the first line
    act(() => scrolled(1830)); // the last line is above the message box, the button still partly behind it
    expect(held()).toBe(false);
    act(() => scrolled(1852));
    expect(held()).toBe(true);
    act(() => scrolled(300));
    expect(held()).toBe(true); // once is enough: it stays with a reader who looks something up
    expect(yes(l, key).disabled).toBe(false);
    act(() => yes(l, key).click());
    expect(port.sent).toHaveLength(2);
  });

  it.each(LOCALES)('starts again below the next reply (%s)', async (l) => {
    const { port } = await offered(l, ['confirm']);
    act(() => scrolled(1852));
    expect(held()).toBe(true);
    act(() => yes(l).click());
    expect(held()).toBe(false);
    page.reply = 2700;
    page.height = 5000;
    act(() => port.emit({ type: 'text_delta', messageId: 'm2', delta: WORDS[l] }));
    await act(async () => port.emit({ type: 'run_finished', outcome: 'done' }));
    expect(yes(l)).toBeDefined();
    expect([page.y, held()]).toEqual([2700, false]);
  });

  it.each(LOCALES)('is there at once below a reply that fits the screen (%s)', async (l) => {
    await offered(l, ['confirm'], 1100);
    expect([page.y, held()]).toEqual([352, true]); // the end of the page, with the button in it
  });

  it.each(LOCALES)('leaves a reply that just fills the screen at its first line (%s)', async (l) => {
    await offered(l, ['confirm'], 1500); // its last line is on the screen too, the button is not
    expect([page.y, held()]).toEqual([700, false]);
    act(() => scrolled(752));
    expect(held()).toBe(true);
  });

  it.each(LOCALES)('comes into sight at once where the page has to move by less than the name above the reply (%s)', async (l) => {
    page.words = 60;
    await offered(l, ['confirm'], 1500);
    expect([page.y, held()]).toEqual([752, true]); // the first line is 8 below the top bar, and the button is whole
  });

  it.each(LOCALES)('waits where the page would have to move over the first line (%s)', async (l) => {
    page.words = 40;
    await offered(l, ['confirm'], 1500);
    expect([page.y, held()]).toEqual([700, false]);
  });

  it.each(LOCALES)('comes into sight for a reader who is at the end of the reply already, and moves nobody else (%s)', async (l) => {
    await offered(l, ['confirm'], 2600, () => act(() => scrolled(1800)));
    expect([page.y, held()]).toEqual([1852, true]); // by its own height, no more
    act(() => root.unmount());
    host.remove();
    Object.assign(page, { height: 800, y: 0 });
    await offered(l, ['confirm'], 2600, () => act(() => scrolled(1500))); // in the middle of the reply
    expect([page.y, held()]).toEqual([1500, false]);
  });

  it.each(LOCALES)('waits below the latest message of a conversation that comes back, too, and is measured again when the screen changes (%s)', async (l) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ next: ['confirm'] }))));
    Object.assign(page, { height: 2600, box: 100, strip: 52 });
    open(l, { turns: [{ role: 'user', text: WORDS[l] }, { role: 'assistant', text: WORDS[l] }], older: false });
    await act(async () => {});
    expect([page.y, held()]).toEqual([700, false]);
    page.height = 1400;
    act(() => void window.dispatchEvent(new Event('resize')));
    expect(held()).toBe(true);
  });

  it.each(LOCALES)('and pages to open are held in sight from the first line on (%s)', async (l) => {
    await offered(l, ['plan', 'approval']);
    expect([page.y, held(), strip().querySelectorAll('a').length]).toEqual([700, true, 2]);
  });

  it.each([['confirm'], ['plan']])('stays below the reply, in reach, in a browser that cannot measure the message box (%s)', async (key) => {
    vi.stubGlobal('ResizeObserver', undefined);
    await offered('en', [key]);
    act(() => scrolled(1852));
    expect([held(), strip().querySelectorAll('button:enabled, a[href]').length]).toEqual([false, 1]);
  });

  it('the strip is held right above the message box, at the bottom of the screen where that is not held, and under it if the two ever meet', () => {
    const sheet = readFileSync(join(__dirname, '../components/chat/Chat.module.css'), 'utf8');
    const rule = (name: string) => sheet.slice(sheet.indexOf(`\n.${name} {`)).split('}')[0]!;
    expect(rule('hold')).not.toMatch(/position|display|visibility|opacity|pointer-events/); // its own place, in reach of a finger, a key and a screen reader
    expect(sheet).toMatch(/\.hold:not\(\.held\) :is\(a, button\) \{\s*scroll-margin-block-end: var\(--dock-block, 0rem\);/); // the Tab key brings it out from behind the box
    expect(sheet).toMatch(/\.held::after \{[^}]*z-index: -1;[^}]*background: var\(--color-background\)/); // behind the focus ring of a step
    expect(sheet).not.toContain('.hold:has('); // not every browser knows it
    expect(rule('held')).toMatch(/position: sticky;\s+inset-block-end: var\(--dock-block, max\(var\(--space-1\), var\(--safe-block-end\)\)\);/);
    const layer = (name: string) => Number(/z-index: (\d)/.exec(rule(name))![1]);
    expect(layer('held')).toBeLessThan(layer('dock'));
    expect(sheet.split('.held {')).toHaveLength(2); // no screen lets go of it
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
