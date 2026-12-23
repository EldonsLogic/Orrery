// @vitest-environment jsdom
// WEB-062, ADR-0140: the online judge demo's screens. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { access, liveServices } from '../lib/live';
import { createAguiPort } from '../chat/aguiPort';
import { ChatScreen } from '../components/chat/ChatScreen';
import { SideNav } from '../components/shell/SideNav';
import { demoPhone, demoRestart, demoSession, demoSignIn } from './api';
import { DemoNotice } from './DemoArea';
import { DemoSignIn } from './DemoSignIn';
import { TestPhone } from './TestPhone';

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
    vi.stubGlobal('fetch', reply(200, { signedIn: true, last: 'Hello' }));
    await expect(demoSession()).resolves.toEqual({ signedIn: true, last: 'Hello' });
    for (const f of [reply(500, {}), reply(200, []), vi.fn(async () => Promise.reject(new TypeError()))]) {
      vi.stubGlobal('fetch', f);
      await expect(demoSession()).resolves.toBeNull();
      await expect(demoPhone()).resolves.toBeNull();
    }
    await expect(demoRestart()).resolves.toBe(false);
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

  it('renders nothing on the sign-in page of any other build', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(<DemoSignIn brand={null} />, locale);
    expect(host.innerHTML).toBe('');
  });

  it('lists only the three working screens', async () => {
    await mount(<SideNav claims={{ personId: 'p', tenantId: 't', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 }} onNavigate={() => undefined} />, locale);
    expect([...host.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/$/, ''))).toEqual(['/chat', '/blueprint', '/approval']);
  });

  it('opens the chat on the latest reply, or on the example', async () => {
    const sent: string[] = [];
    const port = { send: (r: { text: string }) => void sent.push(r.text), cancel: () => undefined, respond: () => undefined, subscribe: () => () => undefined };
    await mount(<ChatScreen port={port} roles={['owner']} demo={{ opening: '3/34. Which languages?' }} />, locale);
    expect(host.textContent).toContain('3/34. Which languages?');
    expect(host.querySelector('[role=radiogroup]')).toBeNull();
    act(() => root!.unmount());
    await mount(<ChatScreen port={port} roles={['owner']} demo={{ opening: '' }} />, locale);
    await act(async () => button(d.chat.example).click());
    expect(sent).toEqual([d.chat.exampleText]);
  });

  it('asks once more before Start again deletes anything', async () => {
    const f = reply(429, {});
    vi.stubGlobal('fetch', f);
    await mount(<DemoNotice />, locale);
    await act(async () => button(d.restart.open).click());
    expect(f).not.toHaveBeenCalled();
    await act(async () => button(d.restart.yes).click());
    expect(f.mock.calls[0]![0]).toBe('/v1/demo/restart');
    expect(host.querySelector('[role=alert]')?.textContent).toBe(d.restart.error);
    await act(async () => button(d.restart.no).click());
    expect(button(d.restart.open)).toBeTruthy();
  });

  it('shows the code, says it proves nothing, and fetches the next one in time', async () => {
    vi.useFakeTimers();
    let n = 0;
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ code: ['111111', null, '333333'][n++], seconds: 3 }))));
    await mount(<TestPhone decided={0} />, locale);
    expect(host.textContent).toContain('111111');
    expect(host.textContent).toContain(d.phone.body);
    await act(async () => vi.advanceTimersByTimeAsync(3000));
    expect(host.textContent).toContain(d.phone.used);
    await act(async () => vi.advanceTimersByTimeAsync(3000));
    expect(host.textContent).toContain('333333');
  });
});
