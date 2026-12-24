// @vitest-environment jsdom
// WEB-062, ADR-0141: the online judge demo's screens. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { access, liveServices } from '../lib/live';
import { createAguiPort } from '../chat/aguiPort';
import { createFakePort } from '../chat/fake';
import { ChatScreen } from '../components/chat/ChatScreen';
import { ChatView } from '../components/chat/ChatView';
import { SessionProvider } from '../components/shell/SessionProvider';
import { demoConversation, demoLeave, demoPhone, demoSession, demoSignIn, MAX_TURNS } from './api';
import { DemoSignIn } from './DemoSignIn';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
let host: HTMLElement;
const reply = (status: number, body: unknown) => vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
const button = (name: string) => [...host.querySelectorAll('button')].find((b) => b.textContent === name)!;

async function mount(node: ReactNode, locale: 'ar' | 'en' = 'en') {
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}>{node}</NextIntlClientProvider>));
}
beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('scrollTo', () => undefined); // jsdom has none
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('who asks', () => {
  it('sends the cookie to its own origin and never a token', async () => {
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://127.0.0.1:8766');
    vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', 'left-over');
    const live = liveServices()!;
    expect(live).toEqual({ url: '', token: '', online: true });
    await expect(access(live)).resolves.toEqual({ headers: {}, credentials: 'same-origin' });
  });
  it('sends chat messages the same way', async () => {
    const f = reply(429, {});
    createAguiPort({ url: '/v1/agent/stream', fetch: f, maxRetries: 0 }).send({ text: 'hi', mode: 'ask' });
    await vi.waitFor(() => expect(f).toHaveBeenCalled());
    const init = f.mock.calls[0]![1]!;
    expect(init.credentials).toBe('same-origin');
    expect(Object.keys(init.headers as object)).not.toContain('authorization');
  });
});

describe('answers of the service', () => {
  it('reads a session, and null when it cannot', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: true }));
    await expect(demoSession()).resolves.toEqual({ signedIn: true });
    for (const f of [reply(500, {}), reply(200, []), vi.fn(async () => Promise.reject(new TypeError()))]) {
      vi.stubGlobal('fetch', f);
      await expect(demoSession()).resolves.toBeNull();
      await expect(demoPhone()).resolves.toBeNull();
      await expect(demoConversation()).resolves.toBeNull();
    }
    await expect(demoLeave('restart')).resolves.toBe(false);
  });
  it.each([
    ['sign-out', 200, true],
    ['sign-out', 401, true], // the session is already gone
    ['sign-out', 500, false],
    ['restart', 200, true],
    ['restart', 401, false],
  ] as const)('%s answered with %i: done is %s', async (how, status, done) => {
    vi.stubGlobal('fetch', reply(status, {}));
    await expect(demoLeave(how)).resolves.toBe(done);
  });
  it('keeps only messages it knows, and the latest ones of too many', async () => {
    const f = reply(200, { turns: [{ role: 'owner', text: 'Hi' }, { role: 'system', text: 'x' }, { role: 'seshna', text: 5 }, null, 'x', { role: 'seshna', text: 'Hello' }], older: 'yes' });
    vi.stubGlobal('fetch', f);
    await expect(demoConversation()).resolves.toEqual({ turns: [{ role: 'user', text: 'Hi' }, { role: 'assistant', text: 'Hello' }], older: false });
    expect(f.mock.calls[0]![0]).toBe('/v1/demo/conversation');
    vi.stubGlobal('fetch', reply(200, { turns: Array.from({ length: MAX_TURNS + 5 }, (_, i) => ({ role: 'owner', text: `${i}` })), older: false }));
    const many = (await demoConversation())!;
    expect([many.turns.length, many.turns[0]!.text, many.older]).toEqual([MAX_TURNS, '5', true]);
  });
  it('names why a sign-in failed', async () => {
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    await expect(demoSignIn('x')).resolves.toBe('wrong_passcode');
    vi.stubGlobal('fetch', reply(500, { error: { code: 'constructor' } }));
    await expect(demoSignIn('x')).resolves.toBe('generic');
  });
});

describe.each(['en', 'ar'] as const)('screens (%s)', (locale) => {
  const d = messages[locale].demo;

  it('signs in with the passcode and says why it was refused', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    host.querySelector('input')!.value = 'nope';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(host.querySelector('[role=alert]')?.textContent).toContain(d.signIn.error.wrong_passcode);
    vi.stubGlobal('fetch', reply(503, { error: { code: 'unavailable' } }));
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(host.querySelector('[role=alert]')?.textContent).toContain(d.signIn.error.unavailable);
  });

  it('opens the chat in place of the sign-in page, so Back never shows the passcode again', async () => {
    const [assign, replace] = [vi.fn(), vi.fn()];
    vi.stubGlobal('location', { ...window.location, assign, replace });
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    vi.stubGlobal('fetch', reply(200, { signedIn: true }));
    host.querySelector('input')!.value = 'right';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(replace.mock.calls).toEqual([['/chat/']]);
    expect(assign).not.toHaveBeenCalled();
  });

  it('says on the sign-in page how long backups last, and that the AI provider keeps a copy which no button deletes', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    const said =
      locale === 'ar'
        ? ['وتُحذف النسخ الاحتياطية بعد 7 أيام.', 'قد يحتفظ مزوّد خدمة الذكاء الاصطناعي بما يصله مدة تصل إلى 30 يومًا', 'وهذان الزرّان لا يحذفان تلك النسخة.']
        : ['Backups are gone after 7 days.', 'The AI provider may keep what it receives for up to 30 days', 'Start again and Sign out do not delete that copy.'];
    for (const words of said) expect(host.textContent).toContain(words);
  });

  it('renders nothing on the sign-in page of any other build', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(<DemoSignIn brand={null} />, locale);
    expect(host.innerHTML).toBe('');
  });

  const port = (sent: string[] = []) => ({ send: (r: { text: string }) => void sent.push(r.text), cancel: () => undefined, respond: () => undefined, subscribe: () => () => undefined });
  const chatPage = () => (
    <SessionProvider initial={{ status: 'ready', displayName: '', claims: { personId: 'p', tenantId: 't', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 }, memberships: [] }}>
      <ChatView />
    </SessionProvider>
  );
  const story = locale === 'ar' ? 'نحن شركة تجارية في دبي' : 'We are a trading company in Dubai';
  const asked = locale === 'ar' ? 'ما اسم الشركة؟' : 'What is the company called?';

  it('opens the chat on the whole conversation, at its latest message', async () => {
    const scroll = vi.fn();
    vi.stubGlobal('scrollTo', scroll);
    vi.stubGlobal('fetch', reply(200, { turns: [{ role: 'owner', text: story }, { role: 'seshna', text: asked }, { role: 'owner', text: '<img src=x onerror=alert(1)> [pd:phone]' }], older: false }));
    await mount(chatPage(), locale);
    const rows = [...host.querySelectorAll('ol > li')];
    expect(rows.map((x) => x.getAttribute('data-role'))).toEqual(['user', 'assistant', 'user']);
    expect(rows[0]!.textContent).toContain(story);
    expect(rows[1]!.querySelector('p')!.getAttribute('dir')).toBe('auto');
    expect(rows[2]!.textContent).toContain(`<img src=x onerror=alert(1)> ${d.chat.hidden}`); // text, never a tag
    expect(host.querySelector('img')).toBeNull();
    expect(scroll).toHaveBeenCalled();
    expect(host.textContent).not.toContain(d.chat.older);
  });

  it('says so when the conversation could not be read, instead of looking empty', async () => {
    vi.stubGlobal('fetch', reply(500, {}));
    await mount(chatPage(), locale);
    expect(host.textContent).toContain(d.error);
    expect(host.textContent).not.toContain(d.chat.title);
  });

  it.each([
    [401, 'signed_out', { en: 'You are signed out. Open the sign-in page to start again.', ar: 'انتهت جلستك. افتح صفحة الدخول لتبدأ من جديد.' }, ['/demo']],
    [429, 'daily_limit', { en: "You have reached today's limit in this demo. Try again tomorrow.", ar: 'بلغت الحد اليومي في هذا العرض التجريبي. حاول مرة أخرى غدًا.' }, []],
  ] as const)('says why a message was refused and the way out, and holds nothing back: %i %s', async (status, code, words, ways) => {
    const answers: Record<string, () => Response> = {
      '/v1/demo/conversation': () => new Response(JSON.stringify({ turns: [{ role: 'seshna', text: asked }], older: false })),
      '/v1/demo/next': () => new Response(JSON.stringify({ next: ['confirm'] })),
      '/v1/agent/stream': () => new Response(JSON.stringify({ error: { code } }), { status, headers: { 'retry-after': '300' } }),
    };
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async (url) => answers[String(url)]!()));
    await mount(chatPage(), locale);
    await act(async () => button(d.chat.next.confirm).click());
    await vi.waitFor(() => expect(host.querySelector('[role=alert]')).not.toBeNull());
    const alert = host.querySelector('[role=alert]')!;
    expect(alert.textContent).toContain(words[locale]);
    expect([...alert.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/$/, ''))).toEqual(ways);
    expect(host.querySelector('#chat-send-status')!.textContent).toBe(''); // no wait is named, so the next message can go out
  });

  it('puts new messages after the earlier ones and says when the oldest are gone', async () => {
    const sent: string[] = [];
    await mount(<ChatScreen port={port(sent)} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: true }} />, locale);
    expect(host.querySelector('[role=radiogroup]')).toBeNull();
    expect(host.textContent).toContain(d.chat.older);
    const box = host.querySelector('textarea')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(box, story);
      box.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => void box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
    expect(sent).toEqual([story]);
    expect([...host.querySelectorAll('ol > li')].map((x) => x.getAttribute('data-role'))).toEqual(['assistant', 'user']);
  });

  it('opens a new chat on the example', async () => {
    const sent: string[] = [];
    await mount(<ChatScreen port={port(sent)} roles={['owner']} demo={{ turns: [], older: false }} />, locale);
    button(d.chat.example).focus();
    await act(async () => button(d.chat.example).click());
    expect(sent).toEqual([d.chat.exampleText]);
    expect(document.activeElement!.getAttribute('aria-label')).toBe(d.chat.next.label); // its button is gone: the next steps are one Tab away
  });

  it.each([[' ', null], ['75,000 ', null], ['10 فروع', 'auto'], ['10 branches', 'auto']])('lets only a letter decide the direction of the message box: %j', async (typed, dir) => {
    await mount(<ChatScreen port={port()} roles={['owner']} demo={{ turns: [], older: false }} />, locale);
    const box = host.querySelector('textarea')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(box, typed);
      box.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(box.getAttribute('dir')).toBe(dir);
  });

  it.each([['sticky', '148px'], ['relative', '']])('keeps what takes the focus clear of the message box by its real height (%s)', async (position, height) => {
    const fits: (() => void)[] = [];
    vi.stubGlobal('ResizeObserver', class { constructor(f: () => void) { fits.push(f); } observe() {} disconnect() {} });
    await mount(<ChatScreen port={port()} roles={['owner']} demo={{ turns: [], older: false }} />, locale);
    const dock = host.querySelector('textarea')!.closest<HTMLElement>('section > div')!;
    dock.style.position = position;
    Object.defineProperty(dock, 'offsetHeight', { value: 148 });
    act(() => fits.forEach((f) => f()));
    expect(dock.closest('section')!.style.getPropertyValue('--dock-block')).toBe(height); // Chat.module.css reads it
    expect(document.documentElement.style.scrollPaddingBlockEnd).toBeFalsy(); // on the whole page it moves the page with every typed letter
  });

  it('leads from the first yes to the decision with buttons and links alone', async () => {
    const n = d.chat.next;
    const offers = [['confirm'], ['usual'], ['plan', 'approval', 'a-step-this-page-does-not-know']];
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => new Response(JSON.stringify({ next: offers.shift() ?? [] }))));
    const chat = createFakePort(() => [], { manual: true });
    const answer = async () => {
      await act(async () => chat.emit({ type: 'run_started', runId: 'r' }));
      expect(group().childElementCount).toBe(0); // nothing is offered while the reply is on its way
      await act(async () => chat.emit({ type: 'run_finished', outcome: 'done' }));
    };
    const group = () => host.querySelector<HTMLElement>(`[role=group][aria-label="${n.label}"]`)!;
    await mount(<ChatScreen port={chat} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: false }} />, locale);
    await act(async () => button(n.confirm).click());
    expect(document.activeElement).toBe(group()); // the pressed button is gone; the focus stays with the steps
    expect(button(n.confirm)).toBeUndefined();
    await answer();
    await act(async () => button(n.usual).click());
    await answer();
    expect(chat.sent.map((r) => r.text)).toEqual([n.confirm, n.usualReply]);
    expect([...group().querySelectorAll('a')].map((a) => [a.textContent, a.getAttribute('href')!.replaceAll('/', '')])).toEqual([[n.plan, 'blueprint'], [n.approval, 'approval']]);
    expect(group().childElementCount).toBe(2);
  });

  it('offers nothing when the next steps could not be read', async () => {
    vi.stubGlobal('fetch', reply(500, {}));
    await mount(<ChatScreen port={port()} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: false }} />, locale);
    expect(host.querySelector(`[aria-label="${d.chat.next.label}"]`)!.childElementCount).toBe(0);
    expect(host.textContent).toContain(asked);
  });
});
