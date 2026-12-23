// @vitest-environment jsdom
// SEC-009: the chat honours a rate-limit wait. A refusal with Retry-After holds the send button for that many seconds.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider, createTranslator } from 'next-intl';
import { messages } from '../i18n';
import { ChatScreen } from '../components/chat/ChatScreen';
import { createFakePort } from './fake';
import { parseChatEvent } from './events';
import { chatReducer, initialChatState } from './reducer';
import { useChat } from './useChat';
import type { ChatEvent } from './types';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  vi.useRealTimers();
  act(() => root?.unmount());
  host?.remove();
  root = null;
  vi.unstubAllGlobals();
});
const media = () => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const type = (area: HTMLTextAreaElement, text: string) => {
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(area, text);
  area.dispatchEvent(new Event('input', { bubbles: true }));
};

describe('rate-limit wait (SEC-009)', () => {
  it('keeps the wait from a run_error and clears it on the next send', () => {
    const limited = chatReducer(initialChatState(), { kind: 'event', event: { type: 'run_error', code: 'rate_limited', retryAfter: 30 } });
    expect(limited).toMatchObject({ errorCode: 'rate_limited', retryAfter: 30 });
    const next = chatReducer(limited, { kind: 'user_send', id: 'u1', text: 'hi' });
    expect(next.retryAfter).toBeUndefined();
    expect(chatReducer(initialChatState(), { kind: 'event', event: { type: 'run_error', code: 'forbidden' } }).retryAfter).toBeUndefined();
  });

  it('accepts only a whole wait of 1 to 300 seconds on a run_error event', () => {
    expect(parseChatEvent({ type: 'run_error', code: 'rate_limited', retryAfter: 30 })).toEqual({ type: 'run_error', code: 'rate_limited', retryAfter: 30 });
    for (const bad of [0, -1, 1.5, 301, '30', null]) {
      expect(parseChatEvent({ type: 'run_error', code: 'rate_limited', retryAfter: bad })).toEqual({ type: 'run_error', code: 'rate_limited' });
    }
  });

  it('holds the send button for the wait, then lets the person send again', () => {
    vi.useFakeTimers();
    media();
    const replies: ChatEvent[][] = [[{ type: 'run_error', code: 'rate_limited', retryAfter: 2 }], [{ type: 'run_finished', outcome: 'done' }]];
    const port = createFakePort(() => replies.shift() ?? []);
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root!.render(
        <NextIntlClientProvider locale="en" messages={messages.en}>
          <ChatScreen port={port} roles={[]} />
        </NextIntlClientProvider>,
      ),
    );
    const area = host.querySelector('textarea')!;
    const sendButton = () => host!.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    act(() => type(area, 'first'));
    act(() => sendButton().click());
    expect(port.sent).toHaveLength(1);
    expect(host.textContent).toContain(messages.en.chat.errors.rate_limited);

    act(() => type(area, 'second'));
    expect(sendButton().disabled).toBe(true);
    act(() => area.form!.requestSubmit());
    expect(port.sent).toHaveLength(1);

    act(() => vi.advanceTimersByTime(2_250));
    expect(sendButton().disabled).toBe(false);
    act(() => sendButton().click());
    expect(port.sent).toHaveLength(2);
  });

  it('refuses a send of any kind while the wait runs, so a suggestion chip cannot skip it', () => {
    vi.useFakeTimers();
    const replies: ChatEvent[][] = [[{ type: 'run_error', code: 'rate_limited', retryAfter: 2 }], []];
    const port = createFakePort(() => replies.shift() ?? []);
    let api: ReturnType<typeof useChat> | null = null;
    const Probe = () => {
      api = useChat(port);
      return null;
    };
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() => root!.render(<Probe />));
    act(() => {
      expect(api!.send('first')).toBe(true);
    });
    act(() => {
      expect(api!.send('chip')).toBe(false);
    });
    expect(port.sent).toHaveLength(1);
    act(() => vi.advanceTimersByTime(2_250));
    act(() => {
      expect(api!.send('after')).toBe(true);
    });
    expect(port.sent).toHaveLength(2);
  });

  it('says the wait in a polite status line tied to the send button, then says it can send again', () => {
    vi.useFakeTimers();
    media();
    const port = createFakePort(() => [{ type: 'run_error', code: 'rate_limited', retryAfter: 2 }]);
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root!.render(
        <NextIntlClientProvider locale="en" messages={messages.en}>
          <ChatScreen port={port} roles={[]} />
        </NextIntlClientProvider>,
      ),
    );
    const area = host.querySelector('textarea')!;
    const status = () => host!.querySelector('#chat-send-status')!;
    expect(status().getAttribute('role')).toBe('status');
    expect(status().textContent).toBe('');
    act(() => type(area, 'first'));
    act(() => host!.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
    act(() => type(area, 'second'));
    expect(host.querySelector('button[type="submit"]')!.getAttribute('aria-describedby')).toBe('chat-send-status');
    expect(status().textContent).toBe('Too many requests. You can send again in 2 seconds.');
    act(() => vi.advanceTimersByTime(2_250));
    expect(status().textContent).toBe(messages.en.chat.composer.ready);
  });
});

describe('SEC-009: wait text uses the plural form of the count', () => {
  const wait = (locale: 'en' | 'ar', seconds: number) =>
    (createTranslator({ locale, messages: messages[locale] as never, namespace: 'chat.composer' as never }) as unknown as (k: string, v: object) => string)('wait', { seconds });
  it('en: singular for 1, plural otherwise', () => {
    expect(wait('en', 1)).toBe('Too many requests. You can send again in 1 second.');
    expect(wait('en', 2)).toBe('Too many requests. You can send again in 2 seconds.');
    expect(wait('en', 3)).toBe('Too many requests. You can send again in 3 seconds.');
    expect(wait('en', 11)).toBe('Too many requests. You can send again in 11 seconds.');
  });
  it('ar: noun changes with the count', () => {
    const pre = 'طلبات كثيرة. يمكنك الإرسال مجدداً بعد ';
    expect(wait('ar', 1)).toBe(pre + 'ثانية واحدة.');
    expect(wait('ar', 2)).toBe(pre + 'ثانيتين.');
    expect(wait('ar', 3)).toBe(pre + '3 ثوانٍ.');
    expect(wait('ar', 11)).toBe(pre + '11 ثانية.');
  });
});

describe('direction of the message box (WEB-062)', () => {
  it('takes the direction of what is typed, and the page direction again once it is empty', () => {
    media();
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root!.render(
        <NextIntlClientProvider locale="ar" messages={messages.ar}>
          <ChatScreen port={createFakePort(() => [])} roles={[]} />
        </NextIntlClientProvider>,
      ),
    );
    const area = host.querySelector('textarea')!;
    expect(area.hasAttribute('dir')).toBe(false);
    act(() => type(area, 'Dubai'));
    expect(area.getAttribute('dir')).toBe('auto');
    act(() => type(area, ''));
    expect(area.hasAttribute('dir')).toBe(false);
  });
});
