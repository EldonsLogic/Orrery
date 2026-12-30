// @vitest-environment jsdom
// WEB-062, ADR-0141: the online judge demo's screens. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import DemoPage from '../app/demo/page';
import { messages } from '../i18n';
import { access, liveServices } from '../lib/live';
import { createAguiPort } from '../chat/aguiPort';
import { createFakePort } from '../chat/fake';
import { ChatScreen } from '../components/chat/ChatScreen';
import { ChatView } from '../components/chat/ChatView';
import css from '../components/chat/Chat.module.css';
import { fixtureBlueprint } from '../blueprint/fixture';
import { LiveBlueprint } from '../components/blueprint/LiveBlueprint';
import practiceFixture from '../components/practice/fixture.json';
import { SessionProvider } from '../components/shell/SessionProvider';
import { SideNav } from '../components/shell/SideNav';
import { demoConversation, demoLeave, demoNext, demoPhone, demoSession, demoSignIn, MAX_TURNS, WAIT_MS, type DemoConversation } from './api';
import { DemoGate, DemoNotice } from './DemoArea';
import { DemoSignIn } from './DemoSignIn';
import { isAnswer } from './NextSteps';
import { BUSY_GAPS } from './patient';
import { TestPhone } from './TestPhone';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
let host: HTMLElement;
const reply = (status: number, body: unknown) => vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
/** A service that takes the request and never answers; only the page itself can end it. */
const hung = () => vi.fn<typeof fetch>((_url, init) => new Promise((_ok, no) => init?.signal?.addEventListener('abort', () => no(init.signal!.reason))));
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

describe('the sign-in page', () => {
  it('exists only with the switch', () => {
    expect(() => DemoPage()).not.toThrow();
    for (const off of ['', '0', 'true']) {
      vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', off);
      expect(() => DemoPage()).toThrow('NEXT_HTTP_ERROR_FALLBACK;404');
    }
  });
});

describe('answers of the service', () => {
  it('gives up on a service that hangs, and stops asking when the page is left', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', hung());
    const asked = Promise.all([demoSession(), demoConversation(), demoSignIn('x'), demoLeave('restart')]);
    await vi.advanceTimersByTimeAsync(WAIT_MS);
    await expect(asked).resolves.toEqual([null, null, 'generic', 'unknown']);
    const left = new AbortController();
    const reading = demoConversation(left.signal);
    left.abort();
    await expect(reading).resolves.toBeNull(); // at once: no time passes here
    expect(vi.getTimerCount()).toBe(0);
  });
  it('reads a session, and null when it cannot', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: true }));
    await expect(demoSession()).resolves.toEqual({ signedIn: true });
    for (const f of [reply(500, {}), reply(200, []), vi.fn(async () => Promise.reject(new TypeError()))]) {
      vi.stubGlobal('fetch', f);
      await expect(demoSession()).resolves.toBeNull();
      await expect(demoPhone()).resolves.toBeNull();
      await expect(demoConversation()).resolves.toBeNull();
    }
    vi.stubGlobal('fetch', reply(401, { error: { code: 'ended' } }));
    await expect(demoSession()).resolves.toEqual({ signedIn: false, ended: true });
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => new Response('{"error":{"code":"busy"}}', { status: 429, headers: { 'Retry-After': '99' } })));
    await expect(demoSession()).resolves.toBe('busy');
    for (const body of [{ error: { code: 'signed_out' } }, {}, null]) { // whatever else a 401 says
      vi.stubGlobal('fetch', reply(401, body));
      await expect(demoSession()).resolves.toEqual({ signedIn: false });
    }
    await expect(demoLeave('restart')).resolves.toBe('signed_out');
  });
  it.each([
    ['sign-out', 200, 'done'],
    ['sign-out', 401, 'signed_out'], // the session is already gone
    ['sign-out', 500, 'unknown'],
    ['restart', 200, 'done'],
    ['restart', 401, 'signed_out'],
    ['restart', 429, 'unknown'],
  ] as const)('%s answered with %i: %s', async (how, status, done) => {
    vi.stubGlobal('fetch', reply(status, {}));
    await expect(demoLeave(how)).resolves.toBe(done);
  });
  it('knows that a busy service deleted nothing', async () => {
    vi.stubGlobal('fetch', reply(429, { error: { code: 'busy' } }));
    await expect(demoLeave('restart')).resolves.toBe('busy');
    await expect(demoLeave('sign-out')).resolves.toBe('busy');
  });
  it('is asked with the cookie of this origin alone, past every cache, and never followed to another address', async () => {
    const f = reply(200, {});
    vi.stubGlobal('fetch', f);
    await Promise.all([demoSession(), demoConversation(), demoNext(), demoPhone(), demoSignIn('x'), demoLeave('restart'), demoLeave('sign-out')]);
    expect(f.mock.calls.map((c) => c[0]).sort()).toEqual(['conversation', 'next', 'phone', 'restart', 'session', 'sign-in', 'sign-out'].map((p) => `/v1/demo/${p}`));
    for (const [path, init] of f.mock.calls) expect(init, String(path)).toMatchObject({ cache: 'no-store', credentials: 'same-origin', redirect: 'error' });
  });
  it('keeps only messages it knows, and the latest ones of too many', async () => {
    const f = reply(200, { turns: [{ role: 'owner', text: 'Hi' }, { role: 'system', text: 'x' }, { role: 'seshna', text: 5 }, null, 'x', { role: 'seshna', text: 'Hello' }], older: 'yes' });
    vi.stubGlobal('fetch', f);
    await expect(demoConversation()).resolves.toEqual({ turns: [{ role: 'user', text: 'Hi' }, { role: 'assistant', text: 'Hello' }], older: false });
    expect(f.mock.calls[0]![0]).toBe('/v1/demo/conversation');
    vi.stubGlobal('fetch', reply(200, { turns: [], older: false, thread: 'm-1' }));
    await expect(demoConversation()).resolves.toEqual({ turns: [], older: false, thread: 'm-1' });
    vi.stubGlobal('fetch', reply(200, { turns: [], older: false, thread: null }));
    await expect(demoConversation()).resolves.toEqual({ turns: [], older: false });
    vi.stubGlobal('fetch', reply(401, { error: { code: 'signed_out' } }));
    await expect(demoConversation()).resolves.toBe('signed_out');
    vi.stubGlobal('fetch', reply(200, { turns: Array.from({ length: MAX_TURNS + 5 }, (_, i) => ({ role: 'owner', text: `${i}` })), older: false }));
    const many = (await demoConversation()) as DemoConversation;
    expect([many.turns.length, many.turns[0]!.text, many.older]).toEqual([MAX_TURNS, '5', true]);
  });
  it('names why a sign-in failed', async () => {
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    await expect(demoSignIn('x')).resolves.toBe('wrong_passcode');
    vi.stubGlobal('fetch', reply(401, { error: { code: 'ended' } }));
    await expect(demoSignIn('x')).resolves.toBe('ended');
    vi.stubGlobal('fetch', reply(500, { error: { code: 'constructor' } }));
    await expect(demoSignIn('x')).resolves.toBe('generic');
  });
  it.each([[429, 'busy', 'busy'], [502, 'generic', 'unknown']] as const)('reads the page of the front door, which is no JSON (%i)', async (status, signIn, leave) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<!doctype html><title>Seshna</title>', { status })));
    await expect(demoSignIn('x')).resolves.toBe(signIn);
    await expect(demoLeave('restart')).resolves.toBe(leave);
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
    sessionStorage.setItem('seshna.demo.records.v1', '{}'); // typed in this tab by whoever was signed in before and whose session ran out
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    host.querySelector('input')!.value = 'wrong';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(sessionStorage.length).toBe(1);
    vi.stubGlobal('fetch', reply(200, { signedIn: true }));
    host.querySelector('input')!.value = 'right';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(replace.mock.calls).toEqual([['/chat/']]);
    expect(sessionStorage.length).toBe(0); // the next person starts without them
    expect(assign).not.toHaveBeenCalled();
  });

  it('says that the demo has ended, whom to write to, and offers no sign-in: on opening the page and on a late passcode', async () => {
    const over = reply(401, { error: { code: 'ended' } });
    const ended = async () => {
      expect(host.querySelector('h1')!.textContent).toBe({ en: 'This demo has ended.', ar: 'انتهى هذا العرض التجريبي.' }[locale]);
      expect(document.activeElement).toBe(host.querySelector('h1')); // read out, though the page changed without loading
      expect(host.querySelector('a[href="mailto:hello@seshna.com"]')!.textContent).toBe('hello@seshna.com');
      expect(host.querySelector('form, input, button, [role=alert]')).toBeNull();
      expect(sessionStorage.length).toBe(0); // nothing typed in this tab waits for the next person
      const found = await axe.run(host, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false } } });
      expect(found.violations.map((v) => v.id)).toEqual([]);
    };
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    vi.stubGlobal('fetch', over);
    await mount(<DemoSignIn brand={null} />, locale);
    await ended();
    act(() => root?.unmount());
    host.remove();
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    vi.stubGlobal('fetch', over);
    host.querySelector('input')!.value = 'right';
    await act(async () => host.querySelector('form')!.requestSubmit());
    await ended();
  });

  it('leads from its first lines to the passcode, which stands under the notice', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    const field = host.querySelector<HTMLInputElement>('input[name=passcode]')!;
    const link = [...host.querySelectorAll('a')].find((a) => a.textContent === d.signIn.toPasscode)!;
    expect(link.getAttribute('href')).toBe(`#${field.id}`);
    const notice = host.querySelector('dl')!;
    expect(link.compareDocumentPosition(notice) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(notice.compareDocumentPosition(field) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const seen = vi.fn();
    field.scrollIntoView = seen; // jsdom has none; it moves the page also while the field still waits for the service
    act(() => link.click());
    expect(seen).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(field);
  });

  it('says before the passcode in four labelled points what is typed, kept and copied, and what opening means', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    const said =
      locale === 'ar'
        ? [
            ['ما تكتبه', 'بيانات وهمية فقط. خدمة ذكاء اصطناعي تقرأ رسائلك.'],
            [
              'ما نحفظه',
              'كلامك وخطتك وشركتك التجريبية، في فرانكفورت، مع إخفاء ما نتعرّف عليه من أرقام الهاتف وعناوين البريد. نحذفها بعد 30 يومًا من آخر زيارة لك، أو فورًا بزرّ «ابدأ من جديد» أو «تسجيل الخروج». وتبقى في النسخ الاحتياطية 7 أيام أخرى. وللحد من الاستخدام نحتفظ أيضًا بصيغة مرمّزة من عنوانك على الإنترنت حتى مرور 30 يومًا على آخر زيارة لك، ولا يحذفها «ابدأ من جديد» ولا «تسجيل الخروج». وقد تسجّل الشركة التي تستضيف العرض العنوان نفسه.',
            ],
            [
              'نسخة المزوّد',
              'قد يحتفظ مزوّد خدمة الذكاء الاصطناعي بنسخة مما يصله، في الخارج، في الولايات المتحدة، مدة تصل إلى 30 يومًا. وأطول من ذلك في بعض الحالات، مثل مدة تصل إلى سنتين إذا رصدتها أنظمة السلامة لديه. ولا يحذفها «ابدأ من جديد» ولا «تسجيل الخروج».',
            ],
            ['موافقتك', 'إذا فتحت العرض التجريبي فأنت توافق على ذلك.'],
          ]
        : [
            ['You type', 'Made-up details only. An AI service reads your messages.'],
            [
              'We keep',
              'Your words, plan and practice company, in Frankfurt, with the phone numbers and emails we recognise hidden. Deleted 30 days after your last visit, or at once with Start again or Sign out. Backups keep them for 7 more days. To limit use we also keep a scrambled form of your internet address until 30 days after your last visit, even after Start again or Sign out. The company that hosts the demo may log the address itself.',
            ],
            [
              'AI copy',
              'The AI provider may keep a copy of what it receives, abroad, in the United States, for up to 30 days. Longer in some cases, such as up to 2 years if its safety checks flag it. Start again and Sign out do not delete it.',
            ],
            ['Your yes', 'If you open the demo, you agree to this.'],
          ];
    const list = host.querySelector('form dl')!;
    const shown = [...list.querySelectorAll('dt')].map((dt) => [dt.textContent, dt.nextElementSibling?.tagName === 'DD' ? dt.nextElementSibling.textContent : null]);
    expect(shown).toEqual(said);
    const follows = (node: Element) => Boolean(list.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING);
    const mail = host.querySelector('a[href="mailto:hello@seshna.com"]')!;
    expect(mail.textContent).toBe('hello@seshna.com');
    expect([follows(mail), follows(host.querySelector('input')!)]).toEqual([true, true]);
    expect(mail.parentElement!.textContent).toMatch(locale === 'ar' ? /سؤال عن بياناتك/ : /question about your data/);
  });

  it('names in its notice only buttons that every page of the demo has', async () => {
    const d = messages[locale].demo;
    await mount(<DemoNotice />, locale);
    const buttons = [...host.querySelectorAll('button')].map((b) => b.textContent);
    for (const name of [d.restart.open, d.signOut.open]) {
      expect(buttons).toContain(name);
      for (const point of ['keep', 'ai'] as const) expect(d.notice[point].text).toContain(name);
    }
  });

  it('takes the last refusal away while the next try runs', async () => {
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    await mount(<DemoSignIn brand={null} />, locale);
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    host.querySelector('input')!.value = 'nope';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(host.querySelector('[role=alert]')).not.toBeNull();
    vi.stubGlobal('fetch', hung());
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(button(d.signIn.submitting)).toBeDefined();
    expect(host.querySelector('[role=alert]')).toBeNull();
  });

  it('says that a service that hangs was not reached, and lets the visitor try', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', hung());
    await mount(<DemoSignIn brand={null} />, locale);
    expect(host.querySelector('input')!.disabled).toBe(true);
    await act(async () => vi.advanceTimersByTimeAsync(WAIT_MS));
    expect(host.querySelector('[role=alert]')?.textContent).toContain(d.signIn.error.generic);
    expect(host.querySelector('input')!.disabled).toBe(false);
    host.querySelector('input')!.value = 'right';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(button(d.signIn.submitting)).toBeDefined();
    await act(async () => vi.advanceTimersByTimeAsync(WAIT_MS));
    expect(host.querySelector('[role=alert]')?.textContent).toContain(d.signIn.error.generic);
    expect(button(d.signIn.submit).disabled).toBe(false);
  });

  it('says that the service is busy while the sign-in page waits for it, and after that, and after a passcode it had no time for', async () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(0);
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"error":{"code":"busy"}}', { status: 429 })));
    await mount(<DemoSignIn brand={null} />, locale);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(host.querySelector('[role=status]')!.textContent).toContain(d.busy);
    expect(host.querySelector('input')!.disabled).toBe(true);
    for (const gap of BUSY_GAPS) await act(async () => vi.advanceTimersByTimeAsync(gap));
    expect(host.querySelector('[role=status]')!.textContent).toBe('');
    expect(host.querySelector('[role=alert]')!.textContent).toContain(d.signIn.error.busy);
    expect(host.querySelector('input')!.disabled).toBe(false);
    vi.stubGlobal('fetch', reply(403, { error: { code: 'wrong_passcode' } }));
    host.querySelector('input')!.value = 'x';
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(host.textContent).not.toContain(d.signIn.error.busy);
    vi.stubGlobal('fetch', reply(429, { error: { code: 'busy' } }));
    await act(async () => host.querySelector('form')!.requestSubmit());
    expect(host.querySelector('[role=alert]')!.textContent).toContain(d.signIn.error.busy);
    expect(host.textContent).not.toContain(d.signIn.error.generic);
    vi.restoreAllMocks();
  });

  it('puts the keyboard into the field once it is on, when the visitor asked for it before', async () => {
    let tell!: (r: Response) => void;
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((done) => { tell = done; })));
    await mount(<DemoSignIn brand={null} />, locale);
    host.querySelector('input')!.scrollIntoView = vi.fn();
    await act(async () => host.querySelector<HTMLAnchorElement>('a[href="#demo-passcode"]')!.click());
    expect(document.activeElement).toBe(document.body);
    await act(async () => tell(new Response('{"signedIn":false}')));
    await act(async () => undefined);
    expect(document.activeElement).toBe(host.querySelector('input'));
  });

  it('renders nothing on the sign-in page of any other build', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(<DemoSignIn brand={null} />, locale);
    expect(host.innerHTML).toBe('');
  });

  it('lists the plan screens first', async () => {
    await mount(<SideNav claims={{ personId: 'p', tenantId: 't', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 }} onNavigate={() => undefined} />, locale);
    expect([...host.querySelector('section')!.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/$/, ''))).toEqual(['/chat', '/blueprint', '/approval', '/accountant']);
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
    vi.stubGlobal('fetch', reply(200, { turns: [{ role: 'owner', text: story }, { role: 'seshna', text: asked }, { role: 'owner', text: '<img src=x onerror=alert(1)>\u202E [pd:phone]' }], older: false }));
    await mount(chatPage(), locale);
    const rows = [...host.querySelectorAll('ol > li')];
    expect(rows.map((x) => x.getAttribute('data-role'))).toEqual(['user', 'assistant', 'user']);
    expect(rows[0]!.textContent).toContain(story);
    expect(rows[1]!.querySelector('p')!.getAttribute('dir')).toBe('auto');
    expect(rows[1]!.querySelector('p')!.lang).toBe(locale);
    expect(rows[2]!.textContent).toContain(`<img src=x onerror=alert(1)> ${d.chat.hidden}`); // text, never a tag, and no mark that turns the words around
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

  it('says so too when the service hangs', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', hung());
    await mount(chatPage(), locale);
    await act(async () => vi.advanceTimersByTimeAsync(WAIT_MS));
    expect(host.querySelector('[role=alert]')?.textContent).toContain(d.error);
  });

  it('leads a signed-out visitor to the sign-in page', async () => {
    vi.stubGlobal('fetch', reply(401, { error: { code: 'signed_out' } }));
    await mount(chatPage(), locale);
    expect(host.querySelector('[role=alert] a')!.getAttribute('href')!.replace(/\/$/, '')).toBe('/demo');
    expect(host.textContent).not.toContain(d.error);
  });

  it('names in every message the latest reply it shows, so an old step in one tab never answers the question of another', async () => {
    const named: string[] = [];
    let latest = 'm-1';
    // the rule of the service: only a message that names the latest reply is an answer; any other gets the question again
    const service = vi.fn<typeof fetch>(async (url, init) => {
      if (url === '/v1/demo/conversation') return new Response(JSON.stringify({ turns: [{ role: 'seshna', text: asked }], older: false, thread: latest }));
      if (url === '/v1/demo/next') return new Response(JSON.stringify({ next: ['confirm'] }));
      const { threadId, runId } = JSON.parse(String(init!.body)) as { threadId: string; runId: string };
      named.push(`${threadId} ${threadId === latest ? 'answers' : 'gets the question again'}`);
      latest = `m-${named.length + 1}`;
      const events = [{ type: 'RUN_STARTED', threadId, runId }, { type: 'TEXT_MESSAGE_START', messageId: latest }, { type: 'TEXT_MESSAGE_CONTENT', messageId: latest, delta: story }, { type: 'TEXT_MESSAGE_END', messageId: latest }, { type: 'RUN_FINISHED', threadId, runId }];
      return new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(''), { headers: { 'content-type': 'text/event-stream' } });
    });
    vi.stubGlobal('fetch', service);
    const yes = async (tab: HTMLElement) => {
      const sent = named.length;
      await act(async () => [...tab.querySelectorAll('button')].find((b) => b.textContent === d.chat.next.confirm)!.click());
      await vi.waitFor(() => expect(named).toHaveLength(sent + 1));
      await act(async () => vi.waitFor(() => expect([...tab.querySelectorAll('button')].some((b) => b.textContent === d.chat.next.confirm)).toBe(true)));
    };
    await mount(chatPage(), locale);
    const [first, firstRoot] = [host, root!];
    await mount(chatPage(), locale);
    await yes(host);
    await yes(host);
    await yes(first); // its step still stands under the first question
    await yes(first);
    act(() => firstRoot.unmount());
    expect(named).toEqual(['m-1 answers', 'm-2 answers', 'm-1 gets the question again', 'm-4 answers']);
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
    Object.defineProperty(dock.previousElementSibling, 'offsetHeight', { value: 52 }); // the strip with the next steps
    act(() => fits.forEach((f) => f()));
    expect(dock.closest('section')!.style.getPropertyValue('--dock-block')).toBe(height); // Chat.module.css reads it
    expect(dock.closest('section')!.style.getPropertyValue('--hold-block')).toBe('52px');
    expect(document.documentElement.style.scrollPaddingBlockEnd).toBeFalsy(); // on the whole page it moves the page with every typed letter
  });

  it('leads from the first yes to the decision with buttons and links alone', async () => {
    const n = d.chat.next;
    const offers = [['confirm'], ['usual'], ['plan', 'approval', 'a-step-this-page-does-not-know', 'constructor']];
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

  it('shows each choice of the question as a button that sends its own words, and lets none of them stand out', async () => {
    const n = d.chat.next;
    const choices = ['Yes', 'Something else, in your own words', 'محل أو متجر'];
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => new Response(JSON.stringify({ next: choices.map((x) => `say:${x}`) }))));
    const chat = createFakePort(() => [], { manual: true });
    await mount(<ChatScreen port={chat} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: false }} />, locale);
    const group = host.querySelector<HTMLElement>(`[role=group][aria-label="${n.label}"]`)!;
    const buttons = [...group.querySelectorAll('button')];
    expect(buttons.map((b) => [b.textContent, b.dir])).toEqual(choices.map((x) => [x, 'auto']));
    expect(buttons.every((b) => b.classList.contains(css.choice!))).toBe(true);
    await act(async () => buttons[2]!.click());
    expect(chat.sent.map((r) => r.text)).toEqual([choices[2]]);
    expect(document.activeElement).toBe(group);
    expect(isAnswer('say:Yes')).toBe(true); // so it is read below its question, like every answer
  });

  it('offers nothing of an older message while the steps of the newest are still asked for', async () => {
    const n = d.chat.next;
    const asks: ((r: Response) => void)[] = [];
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(() => new Promise((ok) => asks.push(ok))));
    const answer = (next: string[]) => act(async () => asks.pop()!(new Response(JSON.stringify({ next }))));
    const chat = createFakePort(() => [], { manual: true });
    await mount(<ChatScreen port={chat} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: false }} />, locale);
    await answer(['confirm']);
    await act(async () => button(n.confirm).click());
    await act(async () => chat.emit({ type: 'text_delta', messageId: 'm1', delta: asked }));
    await act(async () => chat.emit({ type: 'run_finished', outcome: 'done' }));
    expect(button(n.confirm)).toBeUndefined(); // that yes was for the message before
    await answer(['usual']);
    expect(button(n.usual)).toBeDefined();
  });

  it('offers nothing when the next steps could not be read', async () => {
    vi.stubGlobal('fetch', reply(500, {}));
    await mount(<ChatScreen port={port()} roles={['owner']} demo={{ turns: [{ role: 'assistant', text: asked }], older: false }} />, locale);
    expect(host.querySelector(`[aria-label="${d.chat.next.label}"]`)!.childElementCount).toBe(0);
    expect(host.textContent).toContain(asked);
  });

  it.each([
    ['to the decision while it is open', ['plan', 'approval'], 'approval'],
    ['to the practice company once approved', ['practice', 'try', 'plan'], 'practice'],
    ['nowhere while that page is closed', ['try', 'plan'], null],
    ['nowhere once rejected or sent back', ['plan'], null],
    ['nowhere when the service cannot say', [], null],
  ] as const)('ends the plan page with the way on: %s', async (_, next, on) => {
    const f = vi.fn<typeof fetch>(async (url) => new Response(JSON.stringify(String(url).endsWith('/next') ? { next } : { status: 'draft', blueprint: fixtureBlueprint })));
    vi.stubGlobal('fetch', f);
    await mount(<LiveBlueprint services={{ url: '', token: '', online: true }} roles={['owner']} locale={locale} />, locale);
    await vi.waitFor(() => expect(f.mock.calls.map((c) => c[0])).toContain('/v1/demo/next'));
    await act(async () => undefined);
    const found = [...host.querySelectorAll('a')].filter((a) => /^\/(approval|practice)/.test(a.getAttribute('href')!));
    expect(found.map((a) => [a.textContent, a.getAttribute('href')!.replaceAll('/', '')])).toEqual(on ? [[d.chat.next[on], on]] : []);
    if (on) expect(found[0]!.compareDocumentPosition([...host.querySelectorAll('section')].at(-1)!) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });

  it('says on the plan page whose the bar is, and what the practice company says of itself', async () => {
    const bar = messages[locale].blueprint.bar;
    const open = async (approved: boolean, practice: unknown) => {
      vi.stubGlobal('fetch', vi.fn<typeof fetch>(async (url) => new Response(JSON.stringify(String(url).endsWith('/v1/demo/practice') ? practice : String(url).endsWith('/next') ? { next: [] } : { status: 'draft', blueprint: fixtureBlueprint, ...(approved ? { buildState: 'owner_approved' } : {}) }))));
      await mount(<LiveBlueprint services={{ url: '', token: '', online: true }} roles={['owner']} locale={locale} />, locale);
      await act(async () => new Promise((r) => setTimeout(r, 20)));
      return host.textContent!;
    };
    const company = { ...practiceFixture, vatRegistered: true, approved: [], held: [] };
    let out = await open(false, company);
    expect(out).toContain(bar.real);
    expect(out).toContain(bar.practiceLater);
    out = await open(true, company);
    expect(out).toContain(bar.real);
    expect(out).toContain(bar.practice);
    expect(host.querySelector('a[href^="/practice"]')!.textContent).toBe(bar.open);
    // It says built and tested only when the practice company's own answer does.
    for (const [part, broken] of [['build', { ...company, build: { ...company.build, checks: { total: 110, passed: 109 } } }], ['month', { ...company, month: { ...company.month, verdict: 'fail' } }], ['answer', null]] as const) {
      expect(await open(true, broken), part).not.toContain(bar.practice);
      expect(host.textContent, part).toContain(bar.real);
    }
  });

  it('says in one short line what this is; the facts and the help open under it, and Start again stays in view', async () => {
    await mount(<DemoNotice />, locale);
    const more = host.querySelector('details')!;
    expect(more.open).toBe(false);
    expect(more.querySelector('summary')!.textContent).toBe(`${d.short} ${d.more}`);
    expect(d.short.length).toBeLessThan(32); // one row beside the button on a 375 px phone
    for (const p of ['type', 'keep', 'ai'] as const) expect(more.textContent).toContain(d.notice[p].text);
    expect(more.querySelector('a')!.getAttribute('href')).toBe('mailto:hello@seshna.com');
    expect(more.contains(button(d.restart.open))).toBe(false);
  });

  it('shows the word More on a phone too, not an arrow alone', () => {
    const css = readFileSync(join(__dirname, 'Demo.module.css'), 'utf8');
    expect(css).not.toMatch(/clip-path|\.moreWord[^}]*display: none/);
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
  it.each([
    ['a busy service', reply(429, { error: { code: 'busy' } }), d.restart.busy],
    ['an answer that says nothing', reply(500, {}), d.restart.error],
    ['a lost answer', vi.fn<typeof fetch>(async () => Promise.reject(new TypeError())), d.restart.error],
  ] as const)('says after %s what is known of the deletion, as a new message, and keeps the keyboard on the button', async (_name, f, words) => {
    vi.stubGlobal('fetch', f);
    await mount(<DemoNotice />, locale);
    await act(async () => button(d.signOut.open).click());
    const question = host.querySelector('#demo-restart')!;
    for (let press = 0; press < 2; press++) {
      await act(async () => button(d.signOut.yes).click());
      const said = host.querySelector('#demo-restart')!;
      expect(said).not.toBe(question);
      expect(said.getAttribute('role')).toBe('alert');
      expect(said.textContent).toBe(words);
      expect(document.activeElement).toBe(button(d.signOut.yes));
    }
  });
  it('does not say "nothing was deleted" to a press that follows a lost answer', async () => {
    let asked = 0;
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => {
      if (asked++ === 0) throw new TypeError();
      return new Response(JSON.stringify({ error: { code: 'busy' } }), { status: 429 });
    }));
    await mount(<DemoNotice />, locale);
    await act(async () => button(d.restart.open).click());
    await act(async () => button(d.restart.yes).click());
    for (let press = 0; press < 2; press++) {
      await act(async () => button(d.restart.yes).click());
      expect(host.querySelector('[role=alert]')?.textContent).toBe(d.restart.busyAfterLost);
    }
    await act(async () => button(d.restart.no).click()); // asked again from the start, the loss is still not forgotten
    await act(async () => button(d.signOut.open).click());
    await act(async () => button(d.signOut.yes).click());
    expect(host.querySelector('[role=alert]')?.textContent).toBe(d.restart.busyAfterLost);
  });
  it('says in the question itself that some things are deleted later, and where they stand', async () => {
    await mount(<DemoNotice />, locale);
    for (const what of ['restart', 'signOut'] as const) {
      await act(async () => button(d[what].open).click());
      expect(host.querySelector('#demo-restart')!.textContent).toContain({ en: 'Some things are deleted later: see “More”.', ar: 'بعض الأشياء تُحذف لاحقًا: انظر «المزيد».' }[locale]);
      expect(host.querySelector('summary')!.textContent).toContain(d.more);
      await act(async () => button(d.restart.no).click());
    }
  });
  it.each(['restart', 'signOut'] as const)('gives the focus back to the button that asked, when nothing is deleted (%s)', async (what) => {
    await mount(<DemoNotice />, locale);
    expect(document.activeElement).toBe(document.body); // a page that opens keeps its own focus
    await act(async () => button(d[what].open).click());
    expect(document.activeElement).toBe(button(d.restart.no));
    await act(async () => button(d.restart.no).click());
    expect(document.activeElement).toBe(button(d[what].open));
  });
  it.each(['restart', 'signOut'] as const)('leads to the sign-in page when the session is already gone, and leaves nothing in the tab (%s)', async (what) => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    vi.stubGlobal('fetch', reply(401, { error: { code: 'signed_out' } }));
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    await mount(<DemoNotice />, locale);
    await act(async () => button(d[what].open).click());
    await act(async () => button(d[what].yes).click());
    expect(assign).toHaveBeenCalledWith('/demo/');
    expect(sessionStorage.length).toBe(0);
  });

  it('signs out beside Start again, in view on every page, after asking once more, and leads to the sign-in page', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    const f = reply(200, { signedIn: false });
    vi.stubGlobal('fetch', f);
    await mount(<DemoNotice />, locale);
    expect(host.querySelector('details')!.contains(button(d.signOut.open))).toBe(false);
    expect(button(d.signOut.open).parentElement).toBe(button(d.restart.open).parentElement);
    await act(async () => button(d.signOut.open).click());
    expect(host.textContent).toContain(d.signOut.ask);
    expect(f).not.toHaveBeenCalled();
    await act(async () => button(d.signOut.yes).click());
    expect(f.mock.calls.map((c) => c[0])).toEqual(['/v1/demo/sign-out']);
    expect(assign).toHaveBeenCalledWith('/demo/');
  });

  it.each(['restart', 'signOut'] as const)('forgets what was added to the records once the service has deleted the rest (%s)', async (what) => {
    vi.stubGlobal('location', { ...window.location, assign: vi.fn() });
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    vi.stubGlobal('fetch', reply(500, {}));
    await mount(<DemoNotice />, locale);
    await act(async () => button(d[what].open).click());
    await act(async () => button(d[what].yes).click());
    expect(sessionStorage.length).toBe(1);
    localStorage.setItem('seshna.practice.seen', 'digest'); // which plan's building steps were played
    vi.stubGlobal('fetch', reply(200, {}));
    await act(async () => button(d[what].yes).click());
    expect(sessionStorage.length).toBe(0);
    expect(localStorage.length).toBe(0);
  });

  describe('a page that was drawn before', () => {
    const go = { reload: vi.fn(), replace: vi.fn(), assign: vi.fn() };
    beforeEach(async () => {
      Object.values(go).forEach((f) => f.mockReset());
      vi.stubGlobal('location', { ...window.location, ...go });
      vi.stubGlobal('fetch', reply(200, { signedIn: true }));
      sessionStorage.setItem('seshna.demo.records.v1', '{}');
      await mount(<DemoGate><p>Al Noor Trading</p></DemoGate>, locale);
      expect(host.textContent).toContain('Al Noor Trading');
    });
    const looks = (state: 'visible' | 'hidden') => {
      vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state);
      return act(async () => void document.dispatchEvent(new Event('visibilitychange')));
    };

    it('is gone at once and read again when the Back button brings it back', async () => {
      await act(async () => void window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false })));
      expect(host.textContent).toContain('Al Noor Trading'); // a page that was just opened
      await act(async () => void window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
      expect(host.textContent).not.toContain('Al Noor Trading');
      expect(go.reload).toHaveBeenCalledTimes(1);
    });
    it('is gone in another tab, with the records typed there, once this visit ended', async () => {
      await act(async () => void window.dispatchEvent(new StorageEvent('storage', { key: 'another', newValue: '1' })));
      expect(host.textContent).toContain('Al Noor Trading');
      await act(async () => void window.dispatchEvent(new StorageEvent('storage', { key: 'seshna.demo.left', newValue: '1' })));
      expect(host.textContent).not.toContain('Al Noor Trading');
      expect(sessionStorage.length).toBe(0);
      expect(go.reload).toHaveBeenCalledTimes(1);
    });
    it('asks for the session again when it is looked at, and leaves without one', async () => {
      await looks('visible');
      expect(host.textContent).toContain('Al Noor Trading');
      vi.stubGlobal('fetch', reply(500, {}));
      await looks('visible');
      expect(host.textContent).toContain('Al Noor Trading'); // no answer is no reason to throw a visitor out
      vi.stubGlobal('fetch', reply(200, { signedIn: false }));
      await looks('hidden');
      expect(go.replace).not.toHaveBeenCalled();
      await looks('visible');
      expect(host.textContent).not.toContain('Al Noor Trading');
      expect(go.replace).toHaveBeenCalledWith('/demo/');
      expect(sessionStorage.length).toBe(0);
    });
    it('leaves on a 401 whatever it says, and asks one question at a time', async () => {
      let tell!: (r: Response) => void;
      const f = vi.fn(() => new Promise<Response>((done) => { tell = done; }));
      vi.stubGlobal('fetch', f);
      for (let i = 0; i < 3; i++) await looks('visible');
      expect(f).toHaveBeenCalledTimes(1);
      await act(async () => tell(new Response('{"signedIn":true}')));
      await looks('visible');
      expect(f).toHaveBeenCalledTimes(2); // the first one has its answer
      await act(async () => tell(new Response('{}', { status: 401 })));
      expect(host.textContent).not.toContain('Al Noor Trading');
      expect(go.replace).toHaveBeenCalledWith('/demo/');
      expect(sessionStorage.length).toBe(0);
    });
    it.each([
      ['signs in', reply(200, { signedIn: true }), true],
      ['signs in and the answer is lost', vi.fn<typeof fetch>(async () => Promise.reject(new TypeError())), true],
      ['types a wrong passcode', reply(403, { error: { code: 'wrong_passcode' } }), false],
    ] as const)('and the records typed there: the next person %s in another tab', async (_name, answer, gone) => {
      // The first person's session ran out while this tab was open. The browser tells every other tab of a change in localStorage.
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, newValue) {
        if (this === localStorage) window.dispatchEvent(new StorageEvent('storage', { key, newValue }));
      });
      vi.stubGlobal('fetch', reply(200, { signedIn: false }));
      const other = document.body.appendChild(document.createElement('div'));
      const tab = createRoot(other);
      await act(async () => tab.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}><DemoSignIn brand={null} /></NextIntlClientProvider>));
      vi.stubGlobal('fetch', answer);
      other.querySelector('input')!.value = 'passcode';
      await act(async () => other.querySelector('form')!.requestSubmit());
      expect(host.textContent!.includes('Al Noor Trading')).toBe(!gone);
      expect(sessionStorage.length).toBe(gone ? 0 : 1);
      expect(go.reload).toHaveBeenCalledTimes(gone ? 1 : 0); // what comes back is read with the session of now
      act(() => tab.unmount());
      vi.restoreAllMocks();
      sessionStorage.clear();
    });
  });
  it('draws nothing while the service is busy, says so, and asks again when the visitor presses', async () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(0);
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"error":{"code":"busy"}}', { status: 429 })));
    await mount(<DemoGate><p>Al Noor Trading</p></DemoGate>, locale);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect([...host.querySelectorAll('[role=status]')].map((e) => e.textContent!.trim())).toEqual([d.loading, d.busy]);
    for (const gap of BUSY_GAPS) await act(async () => vi.advanceTimersByTimeAsync(gap));
    expect(host.textContent).toContain(d.signIn.error.busy);
    expect(host.textContent).not.toContain(d.error);
    expect(host.textContent).not.toContain('Al Noor Trading');
    vi.stubGlobal('fetch', reply(200, { signedIn: true }));
    await act(async () => button(d.retry).click());
    expect(host.textContent).toBe('Al Noor Trading');
    vi.restoreAllMocks();
  });
  it('forgets what was typed in this tab when it opens without a session', async () => {
    const replace = vi.fn();
    vi.stubGlobal('location', { ...window.location, replace });
    vi.stubGlobal('fetch', reply(200, { signedIn: false }));
    sessionStorage.setItem('seshna.demo.records.v1', '{}');
    await mount(<DemoGate><p>Al Noor Trading</p></DemoGate>, locale);
    expect(replace).toHaveBeenCalledWith('/demo/');
    expect(sessionStorage.length).toBe(0);
  });

  it.each(['restart', 'signOut'] as const)('tells the other tabs that the visit ended, and leaves no trace of that (%s)', async (what) => {
    vi.stubGlobal('location', { ...window.location, assign: vi.fn() });
    vi.stubGlobal('fetch', reply(200, {}));
    const told = vi.spyOn(Storage.prototype, 'setItem');
    await mount(<DemoNotice />, locale);
    await act(async () => button(d[what].open).click());
    expect(told).not.toHaveBeenCalled();
    await act(async () => button(d[what].yes).click());
    expect(told).toHaveBeenCalledWith('seshna.demo.left', '1');
    expect(localStorage.getItem('seshna.demo.left')).toBeNull();
    told.mockRestore();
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
